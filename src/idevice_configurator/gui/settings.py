# ABOUTME: The settings that the app remembers: the backup folder, known devices, and two switches.
# ABOUTME: They are not secret. A damaged file is the same as no settings.
import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from idevice_configurator.private_files import replace


@dataclass
class Settings:
    directory: str = ""
    devices: dict[str, str] = field(default_factory=dict[str, str])
    keep_awake: bool = True
    nerd_stats: bool = False


def _path() -> Path:
    config = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(config) / "idevice-configurator/settings.json"


def load() -> Settings:
    try:
        content: dict[str, Any] = dict(json.loads(_path().read_text(encoding="utf-8")))
        devices = {str(udid): str(name) for udid, name in content.get("devices", {}).items()}
    except OSError, ValueError, TypeError, AttributeError:
        return Settings()
    directory = content.get("directory")
    keep_awake = content.get("keep_awake") is not False
    nerd_stats = content.get("nerd_stats") is True
    return Settings(directory if isinstance(directory, str) else "", devices, keep_awake, nerd_stats)


def save(settings: Settings) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Only ASCII, because the name of a folder can have bytes that are not UTF-8.
    replace(path, json.dumps(asdict(settings), indent=2).encode())
