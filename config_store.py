"""Carga y guardado de la configuración del bot.

La configuración se guarda en un JSON fuera del repositorio:
  - Windows: %APPDATA%\\MonitoreStreamTwitch\\config.json
  - Otros sistemas: ~/.config/MonitoreStreamTwitch/config.json
Así los tokens nunca terminan subidos a GitHub por accidente.
"""

import json
import os
from pathlib import Path

APP_NAME = "MonitoreStreamTwitch"

DEFAULTS = {
    "discord_token": "",
    "twitch_client_id": "",
    "twitch_client_secret": "",
    "twitch_channels": [],
    "chat_message": "Primero",
    "chat_click_coords": None,  # [x, y] o None si todavía no se capturó
    "check_interval": 60,
    "open_discord_links": True,
    "play_sound": True,
}


def config_dir() -> Path:
    base = os.environ.get("APPDATA")
    if base:
        return Path(base) / APP_NAME
    return Path.home() / ".config" / APP_NAME


def config_path() -> Path:
    return config_dir() / "config.json"


def load_config() -> dict:
    cfg = dict(DEFAULTS)
    path = config_path()
    if path.exists():
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                cfg.update({k: v for k, v in data.items() if k in DEFAULTS})
        except (OSError, json.JSONDecodeError):
            # Archivo dañado: se usan los valores por defecto.
            pass
    return cfg


def save_config(cfg: dict) -> Path:
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {k: cfg.get(k, v) for k, v in DEFAULTS.items()}
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    return path
