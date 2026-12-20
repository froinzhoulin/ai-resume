"""语义相似度：本地 TF-IDF 与可选 OpenAI 兼容 Embedding。

网络、缓存和故障边界集中在 SemanticSession：一次请求/批量排序共用简历向量，
远端失败后整批回退，避免对每个 JD 重试同一个故障。
"""
from __future__ import annotations

import json
import math
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from .. import config, db, llm
from ..analysis import _CANONICAL_VARIANTS, _term_in_text, _tfidf_vectors, canonical_of, extract_terms
from ..utils import clamp, fullwidth_to_half, now_iso
from .resume_text import redact_model_text

MAX_CHUNK_CHARS = 1800
MAX_CHUNKS = 6
DEFAULT_BUDGET_SECONDS = 90.0
_CACHE_LOCK = threading.Lock()
_CACHE_LIMIT = 5000


@dataclass
class SemanticSession:
    """一次分析或排序的 Embedding 生命周期与故障快速回退边界。"""

    cfg: dict[str, Any] | None = None
    budget_seconds: float | None = None
    started: float = field(default_factory=time.monotonic)
    remote_enabled: bool = field(init=False)
    remote_failed: bool = False
    fallback_reason: str = ""
    model: str = ""
    base_url: str = ""
    api_key: str = ""
    remote_calls: int = 0
    cache_hits: int = 0
    _vectors: dict[str, list[float]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.cfg is None:
            self.cfg = config.load_config()
        emb = self.cfg.get("embedding") or {}
        mode = str(emb.get("mode") or "off").strip().lower()
        self.remote_enabled = mode in ("api", "openai", "on")
        self.model = str(emb.get("model") or "text-embedding-3-small").strip()
        llm_cfg = self.cfg.get("llm") or {}
        self.base_url = str(emb.get("base_url") or llm_cfg.get("base_url") or "").strip()
        self.api_key = llm.embedding_api_key(self.base_url, str(emb.get("api_key") or ""), llm_cfg)
        raw_budget = emb.get("budget_seconds", DEFAULT_BUDGET_SECONDS) if self.budget_seconds is None else self.budget_seconds
        try:
            self.budget_seconds = clamp(float(raw_budget), 5.0, 600.0)
        except (TypeError, ValueError):
            self.budget_seconds = DEFAULT_BUDGET_SECONDS

    def similarity(
        self, resume_text: str, jd_text: str, *, profile: dict[str, Any] | None = None
    ) -> tuple[float, dict[str, Any]]:
        cos_sim: float | None = None
        used_remote = False
        if self.remote_enabled and not self.remote_failed and resume_text.strip() and jd_text.strip():
            try:
                left = self._vector(redact_model_text(resume_text, profile))
                right = self._vector(redact_model_text(jd_text, profile))
                cos_sim = llm.cosine_embedding(left, right)
                used_remote = True
            except Exception as exc:  # noqa: BLE001 - 可选增强失败统一降级
                self.remote_failed = True
                self.fallback_reason = str(exc)[:240]
        if cos_sim is None:
            vec_a, vec_b = _tfidf_vectors(resume_text, jd_text)
            from ..analysis import cosine

            cos_sim = cosine(vec_a, vec_b)
        jd_terms = {canonical_of(term) for term in extract_terms(jd_text)}
        resume_low = fullwidth_to_half(resume_text).lower()
        hit = {
            term
            for term in jd_terms
            if any(_term_in_text(variant, resume_low) for variant in _CANONICAL_VARIANTS.get(term, [term]))
        }
        skill_ratio = len(hit) / len(jd_terms) if jd_terms else 0.0
        score = round(clamp((0.55 * cos_sim + 0.45 * skill_ratio) * 100 * 1.35, 0, 100), 1)
        details = {
            "semantic_mode": "embedding" if used_remote else "tfidf",
            "embedding_model": self.model if used_remote else "",
            "fallback": self.remote_failed,
            "fallback_reason": self.fallback_reason if self.remote_failed else "",
            "resume_chunks": len(split_text(resume_text)),
            "jd_chunks": len(split_text(jd_text)),
            "remote_calls": self.remote_calls,
            "cache_hits": self.cache_hits,
            "time_budget_seconds": self.budget_seconds,
        }
        return score, details

    def _vector(self, text: str) -> list[float]:
        if time.monotonic() - self.started >= self.budget_seconds:
            raise llm.LLMError(f"Embedding 总时间预算 {self.budget_seconds:g} 秒已耗尽")
        parts = split_text(text)
        vectors = [self._cached_vector(part) for part in parts]
        dimensions = {len(vector) for vector in vectors}
        if len(dimensions) != 1:
            raise llm.LLMError("Embedding 分块返回了不同维度")
        weights = [max(len(part), 1) for part in parts]
        # 按分块长度加权，完整文本长块不会被短尾块等权放大。
        return [
            math.fsum(vector[index] * weight for vector, weight in zip(vectors, weights)) / sum(weights)
            for index in range(len(vectors[0]))
        ]

    def _cached_vector(self, text: str) -> list[float]:
        import hashlib

        text_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if text_hash in self._vectors:
            return self._vectors[text_hash]
        remaining = self.budget_seconds - (time.monotonic() - self.started)
        if remaining <= 0:
            raise llm.LLMError(f"Embedding 总时间预算 {self.budget_seconds:g} 秒已耗尽")
        key = llm.embedding_cache_key(text, model=self.model, base_url=self.base_url, api_key=self.api_key)
        cache_key = "\0".join(key)
        vector = _load_persistent(cache_key, text_hash)
        if vector is not None:
            self.cache_hits += 1
        else:
            vector = llm.cached_embedding(
                text,
                model=self.model,
                base_url=self.base_url,
                api_key=self.api_key,
                timeout=min(15.0, remaining),
            )
            _save_persistent(cache_key, key[0], self.model, text_hash, vector)
            self.remote_calls += 1
        self._vectors[text_hash] = vector
        return vector


def split_text(text: str) -> list[str]:
    """按段落/句子分块；避免 2000 字硬截断丢失 JD 后半段任职要求。"""
    from ..utils import SENT_SPLIT_RE, norm_space

    clean = str(text or "").strip()
    if not clean:
        return [""]
    units = [norm_space(part) for part in SENT_SPLIT_RE.split(clean) if norm_space(part)]
    if not units:
        units = [clean]
    chunks: list[str] = []
    current = ""
    for unit in units:
        pieces = [unit[i : i + MAX_CHUNK_CHARS] for i in range(0, len(unit), MAX_CHUNK_CHARS)]
        for piece in pieces:
            if current and len(current) + len(piece) + 1 > MAX_CHUNK_CHARS:
                chunks.append(current)
                current = ""
            current = f"{current}\n{piece}" if current else piece
    if current:
        chunks.append(current)
    if len(chunks) > MAX_CHUNKS:
        # 极端长文本均匀抽样，而非只保留开头。
        selected = [chunks[round(i * (len(chunks) - 1) / (MAX_CHUNKS - 1))] for i in range(MAX_CHUNKS)]
        return list(dict.fromkeys(selected))
    return chunks


def semantic_similarity_details(
    resume_text: str, jd_text: str, *, profile: dict[str, Any] | None = None
) -> tuple[float, dict[str, Any]]:
    return SemanticSession().similarity(resume_text, jd_text, profile=profile)


def _load_persistent(cache_key: str, text_hash: str) -> list[float] | None:
    with _CACHE_LOCK:
        row = db.query_one("SELECT vector, text_hash FROM embedding_cache WHERE cache_key = ?", (cache_key,))
        if row is None:
            return None
        db.execute("UPDATE embedding_cache SET accessed_at = ? WHERE cache_key = ?", (now_iso(), cache_key))
    if row["text_hash"] != text_hash:
        return None
    try:
        return llm.validate_embedding_vector(json.loads(row["vector"]))
    except (json.JSONDecodeError, llm.LLMError, TypeError):
        return None


def _save_persistent(cache_key: str, provider: str, model: str, text_hash: str, vector: list[float]) -> None:
    ts = now_iso()
    with _CACHE_LOCK:
        db.execute(
            "INSERT INTO embedding_cache (cache_key, provider, model, text_hash, vector, created_at, accessed_at)"
            " VALUES (?,?,?,?,?,?,?) ON CONFLICT(cache_key) DO UPDATE SET"
            " vector=excluded.vector, text_hash=excluded.text_hash, accessed_at=excluded.accessed_at",
            (cache_key, provider, model, text_hash, json.dumps(vector), ts, ts),
        )
        count = db.query_one("SELECT COUNT(*) AS c FROM embedding_cache")["c"]
        if count > _CACHE_LIMIT:
            db.execute(
                "DELETE FROM embedding_cache WHERE cache_key IN ("
                "SELECT cache_key FROM embedding_cache ORDER BY accessed_at ASC LIMIT ?)",
                (count - _CACHE_LIMIT,),
            )
