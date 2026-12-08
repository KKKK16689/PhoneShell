"""轻量 JSON 设置存储。"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from app.config import config_dir


@dataclass
class Settings:
    last_serial: str = ""
    scale: float = 0.36
    skin: str = "iqoo_neo10_pro_plus"
    color: str = "dark"
    always_on_top: bool = False
    audio: bool = True
    max_size: int = 1920
    max_fps: int = 60
    bit_rate: str = "12M"
    auto_open_last: bool = True
    bluetooth_auto_connect: bool = True
    last_wireless_endpoint: str = ""
    last_wireless_model: str = ""
    wireless_endpoints: dict[str, str] = field(default_factory=dict)

    @classmethod
    def load(cls) -> "Settings":
        path = _settings_path()
        if not path.exists():
            return cls()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        allowed = {f.name for f in fields(cls)}
        data = {k: v for k, v in raw.items() if k in allowed}
        try:
            return cls(**data)
        except TypeError:
            return cls()

    def save(self) -> None:
        path = _settings_path()
        try:
            path.write_text(
                json.dumps(asdict(self), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass


def _settings_path() -> Path:
    return config_dir() / "settings.json"
