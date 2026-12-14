"""Application configuration, LaTeX formatting helpers, and Windows autostart."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

APP_NAME = "lateX-snip"
VALID_FORMATS = ("raw", "inline", "display", "equation")
DEFAULT_MODEL_REPO = "breezedeus/pix2text-mfr-1.5"


def get_app_data_dir() -> Path:
    """Return the per-user data directory for settings and cached models."""
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        return base / APP_NAME
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "latex-snip"


def get_config_path() -> Path:
    return get_app_data_dir() / "config.json"


def get_models_dir() -> Path:
    return get_app_data_dir() / "models"


def get_project_root() -> Path:
    """Resolve the repository/project root (parent of src/latex_snip)."""
    return Path(__file__).resolve().parents[2]


def get_assets_dir() -> Path:
    return get_project_root() / "assets"


@dataclass
class AppConfig:
    hotkey: str = "Ctrl+Alt+M"
    default_format: str = "raw"
    idle_unload_minutes: int = 10
    model_repo_id: str = DEFAULT_MODEL_REPO
    auto_copy: bool = True

    def normalized(self) -> AppConfig:
        fmt = self.default_format if self.default_format in VALID_FORMATS else "raw"
        idle = max(0, min(int(self.idle_unload_minutes), 240))
        hotkey = self.hotkey.strip() or "Ctrl+Alt+M"
        repo = self.model_repo_id.strip() or DEFAULT_MODEL_REPO
        return AppConfig(
            hotkey=hotkey,
            default_format=fmt,
            idle_unload_minutes=idle,
            model_repo_id=repo,
            auto_copy=bool(self.auto_copy),
        )


def load_config(path: Path | None = None) -> AppConfig:
    cfg_path = path or get_config_path()
    if not cfg_path.exists():
        return AppConfig()
    try:
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return AppConfig()
        known = {k: v for k, v in data.items() if k in AppConfig.__dataclass_fields__}
        return AppConfig(**known).normalized()
    except (OSError, ValueError, TypeError):
        return AppConfig()


def save_config(config: AppConfig, path: Path | None = None) -> None:
    cfg_path = path or get_config_path()
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(
        json.dumps(asdict(config.normalized()), indent=2) + "\n",
        encoding="utf-8",
    )


def format_latex(raw_latex: str, fmt: str) -> str:
    """Wrap raw LaTeX according to the chosen output format."""
    cleaned = raw_latex.strip()
    if not cleaned:
        return ""
    if fmt == "inline":
        return f"${cleaned}$"
    if fmt == "display":
        if "\n" in cleaned:
            return f"$$\n{cleaned}\n$$"
        return f"$${cleaned}$$"
    if fmt == "equation":
        return f"\\begin{{equation}}\n{cleaned}\n\\end{{equation}}"
    return cleaned


# --- Windows Start-with-Windows helper (HKCU\...\Run) ---

_WIN_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_WIN_RUN_VALUE = "lateX-snip"


def is_autostart_supported() -> bool:
    return sys.platform == "win32"


def is_autostart_enabled() -> bool:
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _WIN_RUN_KEY, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, _WIN_RUN_VALUE)
            return bool(val)
    except OSError:
        return False


def set_autostart(enabled: bool) -> None:
    if sys.platform != "win32":
        return
    import winreg

    with winreg.OpenKey(
        winreg.HKEY_CURRENT_USER, _WIN_RUN_KEY, 0, winreg.KEY_SET_VALUE
    ) as key:
        if enabled:
            launcher = get_project_root() / "scripts" / "launch_windows.vbs"
            if launcher.exists():
                cmd = f'wscript.exe "{launcher}"'
            else:
                pythonw = Path(sys.executable).with_name("pythonw.exe")
                exe = pythonw if pythonw.exists() else Path(sys.executable)
                cmd = f'"{exe}" -m latex_snip.app'
            winreg.SetValueEx(key, _WIN_RUN_VALUE, 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(key, _WIN_RUN_VALUE)
            except FileNotFoundError:
                pass
