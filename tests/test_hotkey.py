"""Unit tests for Win32 global hotkey string parsing and canonicalization."""

import pytest

from latex_snip.hotkey import (
    MOD_ALT,
    MOD_CONTROL,
    MOD_SHIFT,
    MOD_WIN,
    canonicalize_hotkey,
    parse_hotkey,
)


def test_parse_standard_hotkeys() -> None:
    assert parse_hotkey("Ctrl+Alt+M") == (MOD_CONTROL | MOD_ALT, ord("M"))
    assert parse_hotkey("control + shift + f9") == (MOD_CONTROL | MOD_SHIFT, 0x78)
    assert parse_hotkey("Win+Alt+Space") == (MOD_WIN | MOD_ALT, 0x20)
    assert parse_hotkey("Ctrl+5") == (MOD_CONTROL, ord("5"))


def test_canonicalize_hotkey() -> None:
    assert canonicalize_hotkey("alt+ctrl+m") == "Ctrl+Alt+M"
    assert canonicalize_hotkey("shift+control+f12") == "Ctrl+Shift+F12"


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "   ",
        "M",  # missing modifier
        "Ctrl+Alt",  # missing key
        "Ctrl+A+B",  # two keys
        "Ctrl+NotAKey",
    ],
)
def test_parse_invalid_hotkeys(bad: str) -> None:
    with pytest.raises(ValueError):
        parse_hotkey(bad)
