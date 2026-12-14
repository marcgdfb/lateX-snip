"""Unit tests for configuration persistence and LaTeX formatting."""

from pathlib import Path

from latex_snip.config import AppConfig, format_latex, load_config, save_config


def test_format_latex_variants() -> None:
    assert format_latex("  x^2 + y^2  ", "raw") == "x^2 + y^2"
    assert format_latex("x^2 + y^2", "inline") == "$x^2 + y^2$"
    assert format_latex("x^2 + y^2", "display") == "$$x^2 + y^2$$"
    assert format_latex("a = 1 \\\\\nb = 2", "display") == "$$\na = 1 \\\\\nb = 2\n$$"
    assert format_latex("E = mc^2", "equation") == "\\begin{equation}\nE = mc^2\n\\end{equation}"
    assert format_latex("   ", "inline") == ""


def test_config_roundtrip_and_normalization(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    cfg = AppConfig(
        hotkey="Ctrl+Shift+M",
        default_format="display",
        idle_unload_minutes=15,
        auto_copy=False,
    )
    save_config(cfg, cfg_path)
    loaded = load_config(cfg_path)
    assert loaded == cfg


def test_config_handles_invalid_values(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(
        '{"hotkey": "", "default_format": "unknown", "idle_unload_minutes": -5, "extra": 123}',
        encoding="utf-8",
    )
    loaded = load_config(cfg_path)
    assert loaded.hotkey == "Ctrl+Alt+M"
    assert loaded.default_format == "raw"
    assert loaded.idle_unload_minutes == 0
