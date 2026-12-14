"""Global hotkey registration for Windows via Win32 RegisterHotKey + Qt native filter."""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QObject, Signal

WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

_MODIFIER_MAP: dict[str, int] = {
    "ctrl": MOD_CONTROL,
    "control": MOD_CONTROL,
    "alt": MOD_ALT,
    "shift": MOD_SHIFT,
    "win": MOD_WIN,
    "meta": MOD_WIN,
    "super": MOD_WIN,
}

_SPECIAL_VK_MAP: dict[str, int] = {
    "space": 0x20,
    "tab": 0x09,
    "enter": 0x0D,
    "return": 0x0D,
    "esc": 0x1B,
    "escape": 0x1B,
    "backspace": 0x08,
    "delete": 0x2E,
    "del": 0x2E,
    "insert": 0x2D,
    "ins": 0x2D,
    "home": 0x24,
    "end": 0x23,
    "pageup": 0x21,
    "pgup": 0x21,
    "pagedown": 0x22,
    "pgdn": 0x22,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
    "printscreen": 0x2C,
    "prtsc": 0x2C,
    "pause": 0x13,
    ";": 0xBA,
    "=": 0xBB,
    ",": 0xBC,
    "-": 0xBD,
    ".": 0xBE,
    "/": 0xBF,
    "`": 0xC0,
    "[": 0xDB,
    "\\": 0xDC,
    "]": 0xDD,
    "'": 0xDE,
}
for _i in range(1, 25):
    _SPECIAL_VK_MAP[f"f{_i}"] = 0x6F + _i


def parse_hotkey(hotkey_str: str) -> tuple[int, int]:
    """Parse a human-readable hotkey like 'Ctrl+Alt+M' into Win32 (modifiers, vk)."""
    if not hotkey_str or not hotkey_str.strip():
        raise ValueError("Hotkey cannot be empty.")

    parts = [p.strip() for p in hotkey_str.split("+") if p.strip()]
    if not parts:
        raise ValueError(f"Invalid hotkey: {hotkey_str!r}")

    modifiers = 0
    vk: int | None = None

    for part in parts:
        lower = part.lower()
        if lower in _MODIFIER_MAP:
            modifiers |= _MODIFIER_MAP[lower]
            continue

        if vk is not None:
            raise ValueError(f"Multiple non-modifier keys in hotkey: {hotkey_str!r}")

        if len(part) == 1 and part.isalnum():
            vk = ord(part.upper())
        elif lower in _SPECIAL_VK_MAP:
            vk = _SPECIAL_VK_MAP[lower]
        else:
            raise ValueError(f"Unsupported key {part!r} in hotkey {hotkey_str!r}")

    if vk is None:
        raise ValueError(f"Hotkey must include a non-modifier key: {hotkey_str!r}")
    if modifiers == 0:
        raise ValueError(
            f"Global hotkey {hotkey_str!r} must include at least one modifier (Ctrl/Alt/Shift/Win)."
        )

    return modifiers, vk


def canonicalize_hotkey(hotkey_str: str) -> str:
    """Return a clean display string for a validated hotkey."""
    modifiers, vk = parse_hotkey(hotkey_str)
    tokens: list[str] = []
    if modifiers & MOD_CONTROL:
        tokens.append("Ctrl")
    if modifiers & MOD_ALT:
        tokens.append("Alt")
    if modifiers & MOD_SHIFT:
        tokens.append("Shift")
    if modifiers & MOD_WIN:
        tokens.append("Win")

    key_name: str | None = None
    if 0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A:
        key_name = chr(vk)
    elif 0x70 <= vk <= 0x87:
        key_name = f"F{vk - 0x6F}"
    else:
        for name, code in _SPECIAL_VK_MAP.items():
            if code == vk:
                key_name = name.capitalize() if len(name) > 1 else name
                break
    tokens.append(key_name or f"0x{vk:X}")
    return "+".join(tokens)


class _WinHotkeyEventFilter(QAbstractNativeEventFilter):
    def __init__(self, hotkey_id: int, callback) -> None:
        super().__init__()
        self._hotkey_id = hotkey_id
        self._callback = callback

    def nativeEventFilter(self, event_type, message):  # type: ignore[override]
        if event_type in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and msg.wParam == self._hotkey_id:
                self._callback()
                return True, 0
        return False, 0


class GlobalHotkeyManager(QObject):
    """Registers and listens for a single system-wide hotkey."""

    triggered = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._hotkey_id = 0x4C54  # 'LT'
        self._registered = False
        self._current_hotkey = ""
        self._event_filter: _WinHotkeyEventFilter | None = None

    @property
    def current_hotkey(self) -> str:
        return self._current_hotkey

    def register(self, hotkey_str: str) -> tuple[bool, str]:
        """Register (or re-register) the global hotkey. Returns (ok, error_message)."""
        try:
            modifiers, vk = parse_hotkey(hotkey_str)
            canonical = canonicalize_hotkey(hotkey_str)
        except ValueError as exc:
            return False, str(exc)

        if sys.platform != "win32":
            self._current_hotkey = canonical
            return False, "Global hotkeys are currently only wired for Windows (Win32)."

        previous = self._current_hotkey if self._registered else ""
        self.unregister()

        user32 = ctypes.windll.user32
        ok = bool(user32.RegisterHotKey(None, self._hotkey_id, modifiers | MOD_NOREPEAT, vk))
        if not ok:
            err_code = ctypes.get_last_error()
            if previous:
                # Attempt to restore previous hotkey cleanly.
                prev_mods, prev_vk = parse_hotkey(previous)
                if user32.RegisterHotKey(None, self._hotkey_id, prev_mods | MOD_NOREPEAT, prev_vk):
                    self._registered = True
                    self._current_hotkey = previous
                    self._install_filter()
            return (
                False,
                f"Could not register global hotkey '{canonical}' "
                f"(it may already be in use by another app; Win32 error {err_code}).",
            )

        self._registered = True
        self._current_hotkey = canonical
        self._install_filter()
        return True, ""

    def unregister(self) -> None:
        if sys.platform == "win32" and self._registered:
            ctypes.windll.user32.UnregisterHotKey(None, self._hotkey_id)
            self._registered = False
        self._remove_filter()

    def _install_filter(self) -> None:
        app = QCoreApplication.instance()
        if app is not None and self._event_filter is None:
            self._event_filter = _WinHotkeyEventFilter(self._hotkey_id, self.triggered.emit)
            app.installNativeEventFilter(self._event_filter)

    def _remove_filter(self) -> None:
        app = QCoreApplication.instance()
        if app is not None and self._event_filter is not None:
            app.removeNativeEventFilter(self._event_filter)
            self._event_filter = None
