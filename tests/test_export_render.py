"""1.2 / 1.4 导出（PDF/DOCX）、.part 原子写、照片失效降级与 SSRF 防护。"""
from __future__ import annotations

import base64
import copy
import io

import pytest
from PIL import Image

from app import config
from app.render import pdf as pdf_render
from app.render import photo as photo_mod
from app.seed import BACKEND_RESUME
from app.services import exporting


def _photo_data_url() -> str:
    buf = io.BytesIO()
    img = Image.new("RGB", (413, 531), (222, 232, 243))
    img.save(buf, format="JPEG", quality=88)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def test_export_pdf_success():
    result = exporting.export_pdf(BACKEND_RESUME, template="cn_pro", lang="zh")
    assert result["filename"].endswith(".pdf")
    assert not result["filename"].endswith(".part")
    path = config.EXPORT_DIR / result["filename"]
    assert path.exists()
    assert path.stat().st_size > 2000
    assert result["pages"] >= 1


def test_export_docx_success():
    result = exporting.export_docx(BACKEND_RESUME, template="cn_pro", lang="zh")
    assert result["filename"].endswith(".docx")
    path = config.EXPORT_DIR / result["filename"]
    assert path.exists() and path.stat().st_size > 3000


def test_build_pdf_resolves_cn_font():
    result = pdf_render.build_pdf(BACKEND_RESUME, config.EXPORT_DIR / "pytest-font-probe.pdf", template="cn_pro", lang="zh")
    assert bool(result["font"]["regular"])
    assert result["pages"] >= 1


def test_export_pdf_atomic_on_render_failure(monkeypatch):
    before = {p.name for p in config.EXPORT_DIR.glob("*")}

    def _boom(*_args, **_kwargs):
        raise RuntimeError("pytest 模拟渲染失败")

    monkeypatch.setattr(exporting.pdf_render, "build_pdf", _boom)
    with pytest.raises(RuntimeError):
        exporting.export_pdf(BACKEND_RESUME, template="cn_pro", lang="zh")
    new_files = {p.name for p in config.EXPORT_DIR.glob("*")} - before
    assert not new_files  # 无 .part 残留、无半截文件


def test_export_pdf_atomic_on_empty_render(monkeypatch):
    before = {p.name for p in config.EXPORT_DIR.glob("*")}
    monkeypatch.setattr(
        exporting.pdf_render, "build_pdf", lambda *_a, **_k: {"path": "", "size": 0, "pages": 0, "font": {}}
    )
    with pytest.raises(RuntimeError, match="渲染未产出有效文件"):
        exporting.export_pdf(BACKEND_RESUME, template="cn_pro", lang="zh")
    assert {p.name for p in config.EXPORT_DIR.glob("*")} - before == set()


def test_part_files_hidden_from_list_and_download():
    part = config.EXPORT_DIR / "pytest-orphan.pdf.part"
    part.write_bytes(b"half")
    try:
        assert all(not f["filename"].endswith(".part") for f in exporting.list_exports(limit=500))
        assert exporting.resolve_export("pytest-orphan.pdf.part") is None
        assert exporting.resolve_export("../app.db") is None  # 目录穿越被拒
    finally:
        part.unlink(missing_ok=True)


def test_export_with_photo_bigger_than_without():
    photo_profile = copy.deepcopy(BACKEND_RESUME)
    photo_profile["basics"]["photo"] = _photo_data_url()
    no_photo = exporting.export_pdf(BACKEND_RESUME, template="cn_pro", lang="zh")
    with_photo = exporting.export_pdf(photo_profile, template="cn_pro", lang="zh")
    assert (config.EXPORT_DIR / with_photo["filename"]).exists()
    assert with_photo["size"] > no_photo["size"] + 3000  # 照片确实嵌入


def test_docx_with_photo_exports():
    photo_profile = copy.deepcopy(BACKEND_RESUME)
    photo_profile["basics"]["photo"] = _photo_data_url()
    result = exporting.export_docx(photo_profile, template="cn_pro", lang="zh")
    assert (config.EXPORT_DIR / result["filename"]).exists()


@pytest.mark.parametrize(
    "bad_value",
    ["/no/such/photo.png", "data:image/png;base64,!!!!bad!!!!", "http://127.0.0.1:9/nope.png", "hello"],
)
def test_broken_photo_does_not_block_export(bad_value):
    probe = copy.deepcopy(BACKEND_RESUME)
    probe["basics"]["photo"] = bad_value
    result = exporting.export_pdf(probe, template="cn_pro", lang="zh")
    assert (config.EXPORT_DIR / result["filename"]).exists()
    assert result["pages"] >= 1


def test_photo_helpers_scale_and_degrade():
    frame_w, frame_h = 25 * 2.8346, 30 * 2.8346
    w, h = photo_mod.scaled_size(413, 531, frame_w, frame_h)
    assert abs((w / h) - (413 / 531)) < 0.02  # 等比缩放不变形
    assert w <= frame_w + 0.1 and h <= frame_h + 0.1
    sw, sh = photo_mod.scaled_size(0, 0, frame_w, frame_h)
    assert abs(sw - sh) < 0.01  # 尺寸未知退化为正方形

    buf = io.BytesIO()
    Image.new("RGB", (413, 531)).save(buf, format="JPEG")
    assert photo_mod.image_dimensions(buf.getvalue()) == (413.0, 531.0)
    assert photo_mod.make_flowable("http://127.0.0.1:9/x.png", 70, 85) is None  # 失效照片降级为 None
    assert photo_mod.make_flowable("", 70, 85) is None


def test_photo_ssrf_guard():
    assert photo_mod._is_public_host("localhost") is False
    assert photo_mod._is_public_host("192.168.1.1") is False
    assert photo_mod._is_public_host("127.0.0.1") is False
    assert photo_mod._is_public_host("example.com") is True
    assert photo_mod._is_public_host("8.8.8.8") is True
