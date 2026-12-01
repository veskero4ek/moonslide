
import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from core.paths import settings_path

# Основная палитра
BG = "#0D1018"
SIDEBAR = "#131722"
CARD = "#171C29"
BORDER = "#262D3D"
TEXT = "#F1F4FC"
MUTED = "#98A3B9"

PURPLE = "#A78BFA"
BLUE = "#48C9E8"
GREEN = "#58D6A0"
RED = "#F87171"
YELLOW = "#FBBF24"

# Дополнительные цвета интерфейса
LUNAR = {
    "BG": BG,
    "SIDEBAR": SIDEBAR,
    "CARD": CARD,
    "BORDER": BORDER,
    "TEXT": TEXT,
    "MUTED": MUTED,
    "PURPLE": PURPLE,
    "BLUE": BLUE,
    "GREEN": GREEN,
    "ACTIVE": "#29233F",
    "BUTTON": "#252B3A",
    "HOVER": "#343C50",
    "CPU_AREA": "#302640",
    "RAM_AREA": "#193747"
}

# Готовые цветовые темы
THEMES = {
    "Lunar": {},
    "AMOLED": {
        "BG": "#000000",
        "SIDEBAR": "#101010",
        "CARD": "#191919",
        "BORDER": "#303030",
        "PURPLE": "#EEEEEE"
    },
    "Ocean": {
        "BG": "#081724",
        "SIDEBAR": "#102333",
        "CARD": "#142C40",
        "BORDER": "#25465C",
        "PURPLE": "#38BDF8"
    },
    "Emerald": {
        "BG": "#091710",
        "SIDEBAR": "#11231A",
        "CARD": "#142B20",
        "BORDER": "#284536",
        "PURPLE": "#34D399"
    },
    "Crimson": {
        "BG": "#190C10",
        "SIDEBAR": "#251217",
        "CARD": "#301820",
        "BORDER": "#492832",
        "PURPLE": "#FB526D"
    },
    "Cyberpunk": {
        "BG": "#110C1B",
        "SIDEBAR": "#1B102A",
        "CARD": "#241332",
        "BORDER": "#402651",
        "PURPLE": "#F23ECF"
    }
}

@dataclass(frozen=True)
class Appearance:
    name: str = "Lunar"
    wallpaper: str | None = None
    dim: int = 25

    def palette(self):
        palette = LUNAR | THEMES[self.name]
        if self.name != "Lunar":
            palette["ACTIVE"] = blend(palette["SIDEBAR"], palette["PURPLE"], 0.18)
            palette["BUTTON"] = palette["BORDER"]
            palette["HOVER"] = blend(palette["BUTTON"], palette["TEXT"], 0.12)
            palette["CPU_AREA"] = blend(palette["CARD"], palette["PURPLE"], 0.18)
            palette["RAM_AREA"] = blend(palette["CARD"], palette["BLUE"], 0.18)
        return palette


def blend(first, second, amount):
    a = bytes.fromhex(first[1:])
    b = bytes.fromhex(second[1:])

    return "#" + "".join(
        f"{int(x + (y - x) * amount):02x}"
        for x, y in zip(a, b)
    )


def make_palette(name):
    return Appearance(name if name in THEMES else "Lunar").palette()


# Файл сохранения настроек
CONFIG = settings_path("settings.json")


def read_settings():
    try:
        data = json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_settings(appearance=None, *, language=None):
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    data = read_settings()
    if appearance is not None:
        data.update(theme=appearance.name, wallpaper=appearance.wallpaper, wallpaper_dim=appearance.dim)
        data.pop("colors", None)
        data.pop("custom_bg", None)
    if language is not None:
        data["language"] = language
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=CONFIG.parent, delete=False) as output:
        path = Path(output.name)
        try:
            json.dump(data, output, ensure_ascii=False, indent=4)
            output.close()
            os.replace(path, CONFIG)
        finally:
            output.close()
            path.unlink(missing_ok=True)


def load_appearance(data):
    name = data.get("theme")
    if not isinstance(name, str) or name not in THEMES:
        name = "Lunar"
    wallpaper = data.get("wallpaper")
    dim = data.get("wallpaper_dim")
    return Appearance(name=name,
                      wallpaper=wallpaper if isinstance(wallpaper, str) and wallpaper else None,
                      dim=dim if type(dim) is int and 0 <= dim <= 80 else 25)

