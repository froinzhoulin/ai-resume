"""1.2 / 1.4 导出（PDF/DOCX）、.part 原子写、照片失效降级与 SSRF 防护。"""
from __future__ import annotations

import base64
import copy
import io

import pymupdf
import pytest
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import RGBColor
from PIL import Image

from app import config
from app.render import pdf as pdf_render
from app.render import photo as photo_mod
from app.render.custom import normalize_custom_style
from app.routers import api as api_router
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


def test_export_uses_resume_title_for_filename_and_document_metadata():
    from app.services import repository

    resume_title = "pytest-后端工程师定制简历"
    resume = repository.create_resume(resume_title, BACKEND_RESUME)
    result = api_router._do_export({"resume_id": resume["id"], "template": "cn_pro", "lang": "zh"}, "both")
    for kind, label in (("pdf", "PDF"), ("docx", "Word")):
        display_name = result[kind]["display_name"]
        assert resume_title in display_name, label
        assert BACKEND_RESUME["basics"]["name"] not in display_name, label
    with pymupdf.open(config.EXPORT_DIR / result["pdf"]["filename"]) as pdf:
        assert pdf.metadata["title"] == resume_title
    word = Document(config.EXPORT_DIR / result["docx"]["filename"])
    assert word.core_properties.title == resume_title

    version_result = api_router._do_export(
        {"version_id": repository.list_versions(resume["id"])[0]["id"], "template": "cn_pro", "lang": "zh"},
        "pdf",
    )
    assert resume_title in version_result["display_name"]
    with pymupdf.open(config.EXPORT_DIR / version_result["filename"]) as pdf:
        assert pdf.metadata["title"] == resume_title


def test_exported_pdf_preview_is_png():
    result = exporting.export_pdf(BACKEND_RESUME, template="cn_pro", lang="zh")
    response = api_router.preview_export(result["filename"], page=1)
    assert response.status_code == 200
    assert response.media_type == "image/png"
    assert response.body.startswith(b"\x89PNG\r\n\x1a\n")
    assert response.headers["cache-control"] == "private, no-store"
    assert api_router.preview_export(result["filename"], page=result["pages"] + 1).status_code == 404
    assert api_router.preview_export("missing.pdf", page=1).status_code == 404


def test_export_docx_success():
    result = exporting.export_docx(BACKEND_RESUME, template="cn_pro", lang="zh")
    assert result["filename"].endswith(".docx")
    path = config.EXPORT_DIR / result["filename"]
    assert path.exists() and path.stat().st_size > 3000


@pytest.mark.parametrize("template", ["cn_modern", "cn_compact", "cn_warm"])
def test_additional_templates_render_pdf_and_word(template):
    assert template in [item["id"] for item in api_router.templates()["data"]["templates"]]
    pdf_result = exporting.export_pdf(BACKEND_RESUME, template=template, lang="zh")
    word_result = exporting.export_docx(BACKEND_RESUME, template=template, lang="zh")
    assert pdf_result["template"] == template
    assert pdf_result["pages"] >= 1
    assert pdf_result["size"] > 2000
    assert word_result["template"] == template
    document = Document(config.EXPORT_DIR / word_result["filename"])
    assert document.paragraphs[0].text == BACKEND_RESUME["basics"]["name"]
    assert document.paragraphs[0].runs[0].font.color.rgb is not None


def test_custom_template_settings_reach_pdf_and_word():
    style = {"accent": "#b44b4b", "density": "spacious", "align": "center", "margin_mm": 20}
    assert "custom" in [item["id"] for item in api_router.templates()["data"]["templates"]]
    result = api_router._do_export({"profile": BACKEND_RESUME, "template": "custom", "custom_style": style}, "both")
    assert result["pdf"]["custom_style"] == normalize_custom_style(style)
    assert result["pdf"]["pages"] >= 1
    with pymupdf.open(config.EXPORT_DIR / result["pdf"]["filename"]) as pdf:
        colors = [span["color"] for block in pdf[0].get_text("dict")["blocks"]
                  for line in block.get("lines", []) for span in line["spans"]]
        assert 0xB44B4B in colors
    assert result["docx"]["custom_style"] == normalize_custom_style(style)
    document = Document(config.EXPORT_DIR / result["docx"]["filename"])
    assert document.paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.CENTER
    assert document.paragraphs[0].runs[0].font.color.rgb == RGBColor(0xB4, 0x4B, 0x4B)
    assert document.sections[0].left_margin.cm == pytest.approx(2.0, abs=0.01)


@pytest.mark.parametrize("layout", ["single", "banner", "columns"])
def test_custom_layouts_and_font_choices_render(layout):
    style = {
        "layout": layout, "font_family": "serif", "font_scale": 110,
        "section_style": "block", "text_color": "#333333", "muted_color": "#707070",
    }
    pdf_result = exporting.export_pdf(BACKEND_RESUME, template="custom", lang="zh", custom_style=style)
    word_result = exporting.export_docx(BACKEND_RESUME, template="custom", lang="zh", custom_style=style)
    assert pdf_result["pages"] >= 1
    assert pdf_result["size"] > 2000
    document = Document(config.EXPORT_DIR / word_result["filename"])
    assert document.paragraphs[0].runs[0].font.name == "宋体"
    assert document.styles["Normal"].font.color.rgb == RGBColor(0x33, 0x33, 0x33)
    if layout == "columns":
        assert document.sections[-1]._sectPr.xpath("./w:cols")[0].get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}num") == "2"


def test_custom_columns_continue_across_pages():
    profile = copy.deepcopy(BACKEND_RESUME)
    profile["experiences"] *= 4
    result = exporting.export_pdf(profile, template="custom", lang="zh", custom_style={"layout": "columns"})
    with pymupdf.open(config.EXPORT_DIR / result["filename"]) as pdf:
        assert pdf.page_count >= 2
        assert pdf[1].get_text().strip()


@pytest.mark.parametrize("style", [
    {"accent": "red"}, {"text_color": "white"}, {"density": "tiny"},
    {"align": "right"}, {"font_family": "script"}, {"layout": "grid"},
    {"section_style": "giant"}, {"font_scale": 300}, {"margin_mm": 5},
])
def test_custom_template_rejects_invalid_options(style):
    with pytest.raises(ValueError, match="custom_style"):
        api_router._do_export({"profile": BACKEND_RESUME, "template": "custom", "custom_style": style}, "pdf")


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


def test_photo_ssrf_guard(monkeypatch):
    # 离线/CI 环境可能无外网 DNS，mock example.com 解析为公网示例地址以稳定验证判定逻辑
    real_getaddrinfo = photo_mod.socket.getaddrinfo

    def _fake_getaddrinfo(host, port, *args, **kwargs):
        if host == "example.com":
            return [(photo_mod.socket.AF_INET, photo_mod.socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]
        return real_getaddrinfo(host, port, *args, **kwargs)

    monkeypatch.setattr(photo_mod.socket, "getaddrinfo", _fake_getaddrinfo)
    assert photo_mod._is_public_host("localhost") is False
    assert photo_mod._is_public_host("192.168.1.1") is False
    assert photo_mod._is_public_host("127.0.0.1") is False
    assert photo_mod._is_public_host("example.com") is True
    assert photo_mod._is_public_host("8.8.8.8") is True


def test_photo_dimensions_reportlab_fallback(monkeypatch):
    """回归：PIL 不可用时，ReportLab ImageReader 回退能正确拆包 (width, height)。"""
    from reportlab.lib import utils as rl_utils

    class _FakeImageReader:
        def __init__(self, _stream):
            pass

        def getSize(self):
            return (320, 240)

    def _fail_open(*_args, **_kwargs):
        raise OSError("simulate PIL unavailable")

    monkeypatch.setattr(Image, "open", _fail_open)
    monkeypatch.setattr(rl_utils, "ImageReader", _FakeImageReader)
    assert photo_mod.image_dimensions(b"fake-image-bytes") == (320.0, 240.0)
