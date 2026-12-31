"""Sozlamalar muhit o‘zgaruvchilaridan (.env) olinadi."""
import os
import re
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo


@dataclass
class Config:
    token: str
    admins: set[int]
    web_url: str
    tz: ZoneInfo
    data_dir: Path
    panel_url: str = ""         # boshqaruv sahifasi ma’lumot oladigan manzil: https://… (bo‘sh: sahifa o‘chiq)


def load() -> Config:
    token = os.getenv("BOT_TOKEN", "").strip()
    admins = {int(x) for x in re.findall(r"\d+", os.getenv("ADMIN_IDS", ""))}
    web = os.getenv("WEB_URL", "").strip()
    if not token or not web.startswith("https://"):
        raise SystemExit(".env da BOT_TOKEN va https:// bilan boshlanadigan WEB_URL bo‘lishi kerak")
    data = Path(os.getenv("DATA_DIR", "data"))
    data.mkdir(parents=True, exist_ok=True)
    panel = os.getenv("PANEL_URL", "").strip().rstrip("/")
    return Config(token, admins, web.rstrip("/") + "/", ZoneInfo(os.getenv("TIMEZONE", "Asia/Tashkent")), data, panel if panel.startswith("https://") else "")
