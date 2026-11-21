"""Validated appearance options shared by the PDF and Word custom template."""
from __future__ import annotations

import re
from typing import Any

DEFAULT_STYLE: dict[str, Any] = {
    "accent": "#476A88",
    "text_color": "#243343",
    "muted_color": "#586B7A",
    "font_family": "sans",
    "font_scale": 100,
    "layout": "single",
    "density": "balanced",
    "align": "left",
    "section_style": "line",
    "margin_mm": 16,
}
_HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
_CHOICES = {
    "font_family": ("sans", "serif", "bold"),
    "layout": ("single", "banner", "columns"),
    "density": ("compact", "balanced", "spacious"),
    "align": ("left", "center"),
    "section_style": ("line", "plain", "block"),
}


def normalize_custom_style(value: dict[str, Any] | None) -> dict[str, Any]:
    if value is None:
        value = {}
    if not isinstance(value, dict):
        raise TypeError("custom_style must be an object")
    result = dict(DEFAULT_STYLE)
    for key in ("accent", "text_color", "muted_color"):
        color = value.get(key, result[key])
        if not isinstance(color, str) or not _HEX_COLOR.fullmatch(color):
            raise ValueError(f"custom_style.{key} must be a #RRGGBB color")
        result[key] = color.upper()
    for key, choices in _CHOICES.items():
        selected = value.get(key, result[key])
        if selected not in choices:
            raise ValueError(f"custom_style.{key} must be one of {', '.join(choices)}")
        result[key] = selected
    for key, lower, upper in (("font_scale", 85, 120), ("margin_mm", 12, 24)):
        number = value.get(key, result[key])
        if isinstance(number, bool) or not isinstance(number, int) or not lower <= number <= upper:
            raise ValueError(f"custom_style.{key} must be an integer from {lower} to {upper}")
        result[key] = number
    return result


def pale_color(hex_color: str) -> str:
    """Blend an accent with white for readable section backgrounds."""
    channels = [int(hex_color[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(channel * 0.14 + 255 * 0.86):02X}" for channel in channels)
