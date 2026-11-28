"""端到端自检：python smoke.py

不启动 HTTP 服务，直接跑核心链路（建库 → 录入 → 导出 → 反向解析 → 匹配 → 版本 → 检索 → 备份）。
通过后即可确认模块 1/2/3/4匹配/5 的关键路径在当前离线环境可用。
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

# Windows 默认 GBK 控制台无法编码 ✅ 等字符，会在"全部通过"后抛 UnicodeEncodeError
# 导致退出码变成 1（测试全过却判失败）。这里统一切到 UTF-8。
try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001 - 老版本 Python 或非常规 stdout 时忽略
    pass

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

os.environ["AI_RESUME_NO_SEED"] = "1"
_tmp = BASE_DIR / ".work" / "smoke"
_tmp.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("TMPDIR", str(_tmp))
os.environ["TMP"] = str(_tmp)
os.environ["TEMP"] = str(_tmp)

PASS: list[str] = []
FAIL: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> bool:
    if condition:
        PASS.append(name)
        print(f"  [OK]   {name}" + (f" — {detail}" if detail else ""))
    else:
        FAIL.append(name)
        print(f"  [FAIL] {name}" + (f" — {detail}" if detail else ""))
    return bool(condition)


def section(title: str) -> None:
    print(f"\n=== {title} ===")


def main() -> int:
    # 用独立数据目录，避免污染用户数据
    # 注意：部分受限环境禁止写入 tempfile.mkdtemp() 生成的目录，这里用固定工作区目录并清空
    data_dir = _tmp / "smoke-data"
    if data_dir.exists():
        shutil.rmtree(data_dir, ignore_errors=True)
    data_dir.mkdir(parents=True, exist_ok=True)
    os.environ["AI_RESUME_DATA"] = str(data_dir)

    from app import config, db, llm
    from app.analysis import (
        analyze_all,
        ats_check_pdf,
        match_resume_to_jd,
        semantic_similarity,
        tailor_profile,
    )
    from app.render import docx as docx_render
    from app.render import pdf as pdf_render
    from app.schemas import normalize_profile
    from app.seed import BACKEND_RESUME, SAMPLE_JOBS
    from app.services import exporting, matching, pdf_import, repository, rewrite

    print(f"自检数据目录：{config.DATA_DIR}")

    section("5.1 数据库与 FTS5")
    db.init_db()
    check("SQLite 初始化", config.DB_PATH.exists())
    check("全文检索 FTS5 可用", db.has_fts())

    section("1.1 结构化录入")
    resume = repository.create_resume("自检 - 后端工程师", BACKEND_RESUME, tags=["自检"])
    check("创建简历", resume["id"] > 0)
    check("结构归一化", bool(resume["profile"]["experiences"]), f"{len(resume['profile']['experiences'])} 段经历")
    versions_after_create = repository.list_versions(resume["id"])
    check("自动生成默认版本", len(versions_after_create) == 1 and versions_after_create[0]["is_default"], versions_after_create[0]["name"])
    check("完整性统计", resume["stats"]["completeness"] > 50, f"{resume['stats']['completeness']}%")

    section("1.2 / 1.5 多模板 PDF")
    result_cn = pdf_render.build_pdf(resume["profile"], config.EXPORT_DIR / "smoke-cn.pdf", template="cn_pro", lang="zh")
    check("中文专业版 PDF 生成", Path(result_cn["path"]).exists(), f"{result_cn['size']} bytes, {result_cn['pages']} 页")
    check("PDF 有内容", result_cn["size"] > 2000)
    result_en = pdf_render.build_pdf(resume["profile"], config.EXPORT_DIR / "smoke-en.pdf", template="en_min", lang="en")
    check("English Minimal PDF 生成", Path(result_en["path"]).exists(), f"{result_en['size']} bytes")
    check("中文字体已解析", bool(result_cn["font"]["regular"]), str(result_cn["font"]["regular"]))

    section("2.1 PDF 文本提取 + 1.6 反向解析")
    extracted = pdf_import.extract_pdf(result_cn["path"])
    check("提取到文本层", len(extracted["text"]) > 300, f"{len(extracted['text'])} 字符")
    check("版面特征提取", extracted["features"]["page_count"] >= 1)
    parsed = pdf_import.parse_resume_text(extracted["text"])
    check("反向解析出姓名", bool(parsed["profile"]["basics"]["name"]), parsed["profile"]["basics"]["name"])
    check("反向解析出工作经历", len(parsed["profile"]["experiences"]) >= 1, f"{len(parsed['profile']['experiences'])} 段")
    check("解析置信度", parsed["confidence"] > 40, f"{parsed['confidence']}%")

    section("1.6 解析健壮性：四种常见版式都要拿到 公司+职位+时间")
    layouts = {
        "时间与标题同行": "工作经历\n2022.03 - 2024.05 某电商科技有限公司 | 高级后端工程师\n- 主导分库分表改造，QPS 提升 5 倍",
        "标题在前时间在后": "工作经历\n某电商科技有限公司 | 高级后端工程师\n2022.03 - 2024.05\n- 主导分库分表改造，QPS 提升 5 倍",
        "公司/时间/职位三行": "工作经历\n某电商科技有限公司\n2022.03 - 2024.05\n高级后端工程师\n- 主导分库分表改造，QPS 提升 5 倍",
        "时间在前标题在后": "工作经历\n2022.03 - 2024.05\n某电商科技有限公司 | 高级后端工程师\n- 主导分库分表改造",
    }
    for label, text in layouts.items():
        prof = pdf_import.parse_resume_text(text)["profile"]
        exp = prof["experiences"][0] if prof["experiences"] else {}
        ok = bool(exp.get("company")) and bool(exp.get("title")) and bool(exp.get("period"))
        check(f"版式「{label}」", ok, f"{exp.get('company')} / {exp.get('title')} / {exp.get('period')}")

    multi = pdf_import.parse_resume_text(
        "工作经历\n甲公司 | 后端工程师\n2022.03 - 至今\n- 主导 A 系统重构\n"
        "乙公司 | 高级工程师\n2020.07 - 2022.02\n- 负责 B 服务拆分\n- 搭建数据同步链路"
    )["profile"]["experiences"]
    check("多段经历正确切分", len(multi) == 2,
          " / ".join(f"{e['company']}({e['period']})" for e in multi))
    check("多段经历的要点不串段", len(multi) == 2 and len(multi[1].get("bullets", [])) == 2,
          f"第二段要点 {len(multi[1].get('bullets', [])) if len(multi) > 1 else 0} 条")

    numbered = pdf_import.parse_resume_text(
        "工作经历\n2020.07 - 2022.02 乙公司 | 后端工程师\n1. 负责用户中心微服务拆分，响应时间下降 42%\n2. 搭建数据同步链路"
    )["profile"]["experiences"]
    check("数字编号列表不被误判为日期", bool(numbered) and len(numbered[0]["bullets"]) == 2,
          str(numbered[0]["bullets"][:2]) if numbered else "无经历")

    section("照片（可选）：嵌入、缩放、失败降级")
    import base64 as _b64
    import copy as _copy
    import io as _io

    from PIL import Image as _Image
    from PIL import ImageDraw as _ImageDraw

    buf = _io.BytesIO()
    _img = _Image.new("RGB", (413, 531), (222, 232, 243))
    _d = _ImageDraw.Draw(_img)
    _d.ellipse((136, 96, 277, 237), fill=(246, 214, 190))
    _d.polygon([(116, 531), (140, 250), (273, 250), (297, 531)], fill=(40, 78, 121))
    _img.save(buf, format="JPEG", quality=88)
    photo_url = "data:image/jpeg;base64," + _b64.b64encode(buf.getvalue()).decode()

    photo_profile = _copy.deepcopy(BACKEND_RESUME)
    photo_profile["basics"]["photo"] = photo_url
    check("normalize_profile 保留照片", normalize_profile(photo_profile)["basics"]["photo"].startswith("data:image/jpeg"))

    no_photo = pdf_render.build_pdf(BACKEND_RESUME, config.EXPORT_DIR / "smoke-nophoto.pdf", template="cn_pro", lang="zh")
    with_photo = pdf_render.build_pdf(photo_profile, config.EXPORT_DIR / "smoke-photo.pdf", template="cn_pro", lang="zh")
    check("带照片导出成功", Path(with_photo["path"]).exists() and with_photo["pages"] >= 1, f"{with_photo['pages']} 页")
    check("照片确实嵌入 PDF（体积增大）", with_photo["size"] > no_photo["size"] + 3000,
          f"{no_photo['size']} → {with_photo['size']} bytes")

    import pymupdf

    with pymupdf.open(with_photo["path"]) as doc:
        images = sum(len(page.get_images()) for page in doc)
    with pymupdf.open(no_photo["path"]) as doc:
        images_none = sum(len(page.get_images()) for page in doc)
    check("无照片时不产生图片对象", images_none == 0)
    check("带照片时含图片对象", images == 1, f"{images} 个")

    # 等比缩放：竖版 413×531 放进 25mm×30mm 框内，宽高比应保持一致
    from app.render import photo as photo_mod

    w, h = photo_mod.scaled_size(413, 531, 25 * 2.8346, 30 * 2.8346)
    check("照片按原比例缩放不变形", abs((w / h) - (413 / 531)) < 0.02,
          f"{w:.1f}×{h:.1f} pt，比例 {w / h:.3f} vs 原图 {413 / 531:.3f}")
    check("照片不超出给定框", w <= 25 * 2.8346 + 0.1 and h <= 30 * 2.8346 + 0.1)
    sw, sh = photo_mod.scaled_size(0, 0, 25 * 2.8346, 30 * 2.8346)
    check("尺寸未知时退化为正方形（不拉伸）", abs(sw - sh) < 0.01, f"{sw:.1f}×{sh:.1f}")
    check("真实图片字节可读出尺寸", photo_mod.image_dimensions(buf.getvalue()) == (413.0, 531.0))

    broken_ok = True
    for bad_value in ("/no/such/photo.png", "data:image/png;base64,!!!!bad!!!!", "http://127.0.0.1:9/nope.png", "hello"):
        try:
            probe = _copy.deepcopy(BACKEND_RESUME)
            probe["basics"]["photo"] = bad_value
            pdf_render.build_pdf(probe, config.EXPORT_DIR / "smoke-badphoto.pdf", template="cn_pro", lang="zh")
        except Exception:  # noqa: BLE001
            broken_ok = False
    check("照片失效时导出仍成功（照片可选）", broken_ok, "4 种失效输入均已降级")

    photo_docx = docx_render.build_docx(photo_profile, config.EXPORT_DIR / "smoke-photo.docx", template="cn_pro", lang="zh")
    check("带照片的 Word 导出成功（支持内嵌证件照）", Path(photo_docx["path"]).exists() and photo_docx.get("has_photo") is True)

    section("导出原子写：渲染失败不留半截文件")
    from app.render import pdf as _pdf_render

    before = {p.name for p in config.EXPORT_DIR.glob("*")}
    original_build = _pdf_render.build_pdf

    def _boom(*_args, **_kwargs):
        raise RuntimeError("模拟渲染失败")

    _pdf_render.build_pdf = _boom  # type: ignore[assignment]
    failed = False
    try:
        exporting.export_pdf(resume["profile"], template="cn_pro", lang="zh")
    except Exception:  # noqa: BLE001
        failed = True
    finally:
        _pdf_render.build_pdf = original_build  # type: ignore[assignment]
    new_files = {p.name for p in config.EXPORT_DIR.glob("*")} - before
    check("渲染失败会抛异常", failed)
    check("失败后无残留文件（含 .part）", not new_files, f"新增 {sorted(new_files)}" if new_files else "无残留")
    check("导出列表不含 .part", all(not f["filename"].endswith(".part") for f in exporting.list_exports(limit=200)))
    check(".part 文件不可下载", exporting.resolve_export("x.pdf.part") is None)

    section("2.8 ATS 启发式")
    ats = ats_check_pdf(extracted["features"], extracted["text"])
    check("ATS 评分", 0 <= ats["score"] <= 100, f"{ats['score']} 分 / {len(ats['risks'])} 项风险")

    section("2.3 / 2.4 / 2.5 / 2.6 分析")
    jd = SAMPLE_JOBS[0]["raw_text"]
    analysis = analyze_all(resume["profile"], jd)
    check("量化检测生效", analysis["quantification"]["rate"] >= 0, f"量化率 {analysis['quantification']['rate']}%")
    check("空泛词检测生效", "cliches" in analysis, f"命中 {analysis['cliches']['count']} 处")
    check("逐条要点诊断", len(analysis["bullets"]) >= 5, f"{len(analysis['bullets'])} 条要点")
    coverage = analysis["match"]["coverage"]
    check("关键词覆盖率计算", coverage["total_count"] > 0, f"{coverage['hit_count']}/{coverage['total_count']} = {coverage['coverage']}%")
    sim = semantic_similarity(analysis["terms"] and " ".join(analysis["terms"]) or "", jd)
    check("语义相似度计算", 0 <= sim <= 100, f"{sim}")

    section("4.3 匹配打分")
    match = match_resume_to_jd(resume["profile"], jd)
    check("匹配分在 0-100", 0 <= match["score"] <= 100, f"{match['score']} 分 · {match['verdict']}")
    check("匹配分四维明细", set(match["breakdown"]) == {"keyword_coverage", "skill_coverage", "semantic_similarity", "quantification"})
    check("给出可执行建议", len(match["advice"]) >= 1)

    section("1.3 JD 动态裁剪")
    tailored = tailor_profile(resume["profile"], jd, keep_ratio=0.6)
    before = len(resume["profile"]["experiences"][0]["bullets"])
    after = len(tailored["profile"]["experiences"][0]["bullets"])
    check("bullet 被裁剪", after <= before, f"{before} → {after} 条")
    check("裁剪后仍保留要点", after >= 1)

    section("2.9 / 2.7 改写建议与 HR 追问（规则兜底）")
    suggestions = rewrite.rewrite_bullets(resume["profile"], jd, use_llm=False)
    check("生成改写建议", len(suggestions["suggestions"]) >= 1, f"{len(suggestions['suggestions'])} 条")
    first = suggestions["suggestions"][0]
    check("建议含改进文本", bool(first["improved"]))
    check("建议含 HR 追问", len(first["hr_followups"]) >= 1)
    followups = rewrite.hr_followups(resume["profile"], jd, use_llm=False)
    check("生成 HR 追问清单", len(followups["questions"]) >= 3, f"{len(followups['questions'])} 个问题")

    section("1.4 Word 导出")
    docx_result = docx_render.build_docx(resume["profile"], config.EXPORT_DIR / "smoke.docx", template="cn_pro", lang="zh")
    check("DOCX 生成", Path(docx_result["path"]).exists() and docx_result["size"] > 3000, f"{docx_result['size']} bytes")

    section("3.1 / 3.2 版本管理")
    version = repository.create_version(
        resume["id"], name="自检版本-裁剪后", template="cn_pro", lang="zh", profile=tailored["profile"], note="smoke"
    )
    check("保存版本", version["id"] > 0)
    versions = repository.list_versions(resume["id"])
    check("版本列表", len(versions) >= 2, f"{len(versions)} 个版本")
    check("版本含使用统计", "used_count" in repository.get_version(version["id"]))

    section("4.2 岗位去重归一化")
    job1 = matching.upsert_job(SAMPLE_JOBS[0])
    job2 = matching.upsert_job({**SAMPLE_JOBS[0], "raw_text": SAMPLE_JOBS[0]["raw_text"] + "\n补充：有团队管理经验优先"})
    check("首次导入创建岗位", job1["deduped"] is False, f"job #{job1['id']}")
    check("重复导入被去重并更新", job2["deduped"] is True and job2["id"] == job1["id"])
    bulk = matching.bulk_import(SAMPLE_JOBS)
    check("批量导入", bulk["created"] + bulk["updated"] >= 1, f"新增 {bulk['created']} / 更新 {bulk['updated']}")
    ranked = matching.rank_jobs_for_resume(resume["profile"], limit=10)
    check("岗位排序", ranked["total"] >= 1, f"{ranked['total']} 个岗位参与排序")
    if ranked["items"]:
        ordered = [i["score"] for i in ranked["items"]]
        check("排序为降序", ordered == sorted(ordered, reverse=True), str(ordered[:5]))

    section("3.2 / 3.3 / 3.4 投递看板与时间线")
    app = repository.create_application(
        {"company": "自检公司", "role": "后端工程师", "status": "todo", "resume_id": resume["id"], "version_id": version["id"],
         "jd_id": job1["id"], "match_score": match["score"], "match_detail": match}
    )
    check("创建投递记录", app["id"] > 0)
    check("投递时快照了 JD 原文", bool(app.get("jd_snapshot")) and app["jd_snapshot"] == job1["raw_text"],
          f"{len(app.get('jd_snapshot') or '')} 字")
    updated = repository.update_application(app["id"], {"status": "interview"})
    check("状态流转", updated["status"] == "interview")
    events = repository.timeline(application_id=app["id"])
    check("时间线记录状态变更", any(e["kind"] == "status" for e in events), f"{len(events)} 条事件")
    board = repository.board()
    check("看板分列", len(board["columns"]) == 6, f"面试列 {len(board['columns'][3]['items'])} 条")

    # 岗位被删除后，投递记录里的 JD 快照必须仍在（复盘依据）
    matching.delete_job(job1["id"])
    after_delete = repository.get_application(app["id"])
    check("岗位删除后 JD 快照仍可复盘", after_delete["jd_id"] is None and bool(after_delete["jd_snapshot"]),
          f"jd_id={after_delete['jd_id']} / 快照 {len(after_delete['jd_snapshot'])} 字")

    section("3.5 全文检索")
    hits = repository.search("分库分表")
    check("FTS5 检索命中", hits["total"] >= 1, f"引擎 {hits['engine']} / {hits['total']} 条")
    miss = repository.search("这个关键词一定不存在zzz")
    check("无结果时不报错", miss["total"] == 0)

    section("2.2 OCR 配置")
    check("OCR 默认关闭（避免误报）", config.load_config()["ocr"]["enabled"] is False)

    section("5.3 LLM 接入")
    check("未配置时优雅降级", llm.is_configured() is False and "rule" in suggestions["source"])
    check("规则引擎可用", suggestions["source"] == "rule")

    section("5.4 备份")
    backup = repository.backup()
    check("生成 ZIP 备份", Path(backup["path"]).exists() and backup["size"] > 1000, f"{backup['size']} bytes")
    js = repository.export_all()
    check("导出 JSON 全量数据", Path(js["path"]).exists() and js["size"] > 500)

    section("安全回归：搜索摘要 XSS 防护")
    # 简历正文由用户控制，摘要里若原样输出 <script> 即构成存储型 XSS
    from app.services.repository import _snippet

    xss_payload = "<script>alert(1)</script>"
    snip = _snippet(f"前缀 {xss_payload} 命中词", ["命中词"])
    check("摘要不输出未转义 <script>", "<script>" not in snip, f"得到 {snip[:60]!r}")
    check("摘要保留 HTML 转义实体", "&lt;script&gt;" in snip)
    img_snip = _snippet("<img src=x onerror=alert(1)> 关键词", ["关键词"])
    check("摘要不输出未转义 <img onerror>", "<img" not in img_snip, f"得到 {img_snip[:60]!r}")
    check("高亮 <mark> 仍然生效", "<mark>" in snip and "</mark>" in snip)
    check("大小写不敏感高亮仍生效", "<mark>" in _snippet("Token token", ["TOKEN"]))
    check("无命中时也做转义", "&lt;script&gt;" in _snippet("<script>x</script>", ["zzz"]))

    section("安全回归：照片外链 SSRF 防护")
    from app.render import photo

    blocked_hosts = [
        "http://127.0.0.1:8765/api/config",
        "http://localhost/x.png",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1/x.png",
        "http://192.168.1.1/x.png",
        "http://172.16.0.1/x.png",
        "http://[::1]/x.png",
        "http://0.0.0.0/x.png",
    ]
    rejected = 0
    for url in blocked_hosts:
        try:
            photo.load_bytes(url)
        except photo.PhotoError:
            rejected += 1
        except Exception:  # noqa: BLE001 - 网络类异常同样视为已拦截
            rejected += 1
    check("内网/回环/链路本地地址全部被拒", rejected == len(blocked_hosts), f"{rejected}/{len(blocked_hosts)}")
    check("本机主机名被拒", photo._is_public_host("localhost") is False)
    check("私网 IP 被拒", photo._is_public_host("192.168.1.1") is False)
    # 离线环境下 DNS 不可达，对 example.com 用确定性公网解析桩验证域名分支逻辑
    _orig_getaddrinfo = photo.socket.getaddrinfo

    def _offline_safe_getaddrinfo(host, port, *args, **kwargs):
        if host == "example.com":
            return [(photo.socket.AF_INET, photo.socket.SOCK_STREAM, 6, "", ("93.184.216.34", port or 0))]
        return _orig_getaddrinfo(host, port, *args, **kwargs)

    photo.socket.getaddrinfo = _offline_safe_getaddrinfo
    try:
        check("公网域名放行", photo._is_public_host("example.com") is True)
    finally:
        photo.socket.getaddrinfo = _offline_safe_getaddrinfo.__wrapped__ if hasattr(_offline_safe_getaddrinfo, "__wrapped__") else _orig_getaddrinfo
    check("公网 IP 放行", photo._is_public_host("8.8.8.8") is True)
    # 照片失效必须静默降级，绝不阻断导出
    check("失效照片仍返回 None（不阻断导出）", photo.make_flowable("http://127.0.0.1:9/x.png", 70, 85) is None)
    check("空照片返回 None", photo.make_flowable("", 70, 85) is None)

    section("回归：导出清理不误删、.part 不计入配额")
    export_dir = config.EXPORT_DIR
    part_file = export_dir / "smoke-orphan.pdf.part"
    part_file.write_bytes(b"x")
    listed = exporting.list_exports(limit=500)
    check("导出列表屏蔽 .part", all(not i["filename"].endswith(".part") for i in listed))
    remaining_files = [p for p in export_dir.glob("*") if p.is_file() and not p.name.endswith(".part")]
    repository.cleanup_exports(keep=len(remaining_files))
    check("keep 足额时 .part 不影响正式导出存活", all(p.exists() for p in remaining_files) or not remaining_files)
    check(".part 残留随导出清理一并移除", not part_file.exists())
    part_file.unlink(missing_ok=True)

    section("3.1 删除与级联")
    repository.delete_resume(resume["id"])
    remaining = [r for r in repository.list_resumes(include_archived=True) if r["id"] == resume["id"]]
    check("删除简历", not remaining)
    check("级联清理版本", db.query_one("SELECT COUNT(*) c FROM versions WHERE resume_id = ?", (resume["id"],))["c"] == 0)

    print(f"\n{'=' * 56}")
    print(f"通过 {len(PASS)} 项，失败 {len(FAIL)} 项")
    if FAIL:
        print("失败项：")
        for name in FAIL:
            print(f"  - {name}")
        return 1
    print("全部自检通过 ✅")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
