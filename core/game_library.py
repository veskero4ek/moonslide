import json
import os
import re
import tempfile
import winreg
from xml.etree import ElementTree
from dataclasses import dataclass, replace
from pathlib import Path

import psutil

from core.large_files import local_drives
from core.paths import settings_path


CONFIG = settings_path("games.json")
ARTWORK_CONFIG = settings_path("game-artwork.json")
SKIP_PROCESSES = {"crashreportclient.exe", "unitycrashhandler64.exe", "unitycrashhandler32.exe",
                  "unins000.exe", "crashpad_handler.exe"}


@dataclass(frozen=True)
class Game:
    key: str
    title: str
    source: str
    location: Path
    executable: Path | None = None
    cover: Path | None = None
    steam_app_id: str | None = None


@dataclass(frozen=True)
class RunningGame:
    name: str
    pid: int
    created: float | None
    executable: Path


def registry_value(hive, key, name):
    with winreg.OpenKey(hive, key) as handle:
        return winreg.QueryValueEx(handle, name)[0]


def vdf_pairs(path):
    try:
        source = path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return []
    pairs = re.findall(r'"([^"]+)"[ \t]+"((?:\\.|[^"\\\r\n])*)"', source)
    return [(key.casefold(), value.replace("\\\\", "\\")) for key, value in pairs]


def steam_games():
    try:
        root = Path(registry_value(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"))
    except OSError:
        try:
            root = Path(registry_value(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"))
        except OSError:
            root = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Steam"
    libraries = {root}
    for key, value in vdf_pairs(root / "steamapps/libraryfolders.vdf"):
        candidate = Path(value)
        if (key == "path" or key.isdecimal()) and candidate.is_absolute():
            libraries.add(candidate)
    for library in libraries:
        for manifest in (library / "steamapps").glob("appmanifest_*.acf"):
            fields = dict(vdf_pairs(manifest))
            title, folder = fields.get("name"), fields.get("installdir")
            if not title or not folder or Path(folder).name != folder or folder in (".", ".."):
                continue
            location = library / "steamapps/common" / folder
            if location.is_dir() and fields.get("appid") != "228980":
                app_id = fields.get("appid", "")
                app_id = app_id if re.fullmatch(r"[0-9]{1,10}", app_id) else None
                yield Game(f"steam:{manifest.stem}:{os.path.normcase(str(location))}", title, "Steam",
                           location, cover=steam_cover(root, app_id) if app_id else None,
                           steam_app_id=app_id)


def steam_cover(root, app_id):
    cache = root / "appcache/librarycache"
    app_cache = cache / app_id
    for stem in ("library_600x900_2x", "library_600x900"):
        for extension in ("jpg", "png", "jpeg"):
            filename = f"{stem}.{extension}"
            candidates = (cache / f"{app_id}_{filename}", app_cache / filename, *app_cache.glob(f"*/{filename}"))
            for path in candidates:
                if path.is_file():
                    return path
    return None


def epic_games():
    root = Path(os.environ.get("ProgramData", r"C:\ProgramData"))
    for entry in (root / "Epic/EpicGamesLauncher/Data/Manifests").glob("*.item"):
        try:
            data = json.loads(entry.read_text(encoding="utf-8-sig"))
            if data.get("bIsIncompleteInstall"):
                continue
            title = data["DisplayName"]
            location = Path(data["InstallLocation"])
            executable = location / data["LaunchExecutable"]
            if isinstance(title, str) and title and location.is_absolute() and executable.is_file():
                yield Game(f"epic:{entry.stem}", title, "Epic Games", location, executable)
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            continue


def gog_games():
    for base in (r"SOFTWARE\GOG.com\Games", r"SOFTWARE\WOW6432Node\GOG.com\Games"):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as handle:
                children = [winreg.EnumKey(handle, index) for index in range(winreg.QueryInfoKey(handle)[0])]
        except OSError:
            continue
        for child in children:
            key = base + "\\" + child
            try:
                title = registry_value(winreg.HKEY_LOCAL_MACHINE, key, "gameName")
                location = Path(registry_value(winreg.HKEY_LOCAL_MACHINE, key, "path"))
            except (OSError, TypeError):
                continue
            try:
                path = location / registry_value(winreg.HKEY_LOCAL_MACHINE, key, "exe")
                executable = path if path.is_file() else None
            except (OSError, TypeError):
                executable = None
            if isinstance(title, str) and title and location.is_absolute() and location.is_dir():
                yield Game(f"gog:{child}", title, "GOG", location, executable)


def xbox_games():
    roots = {Path(os.environ.get("SystemDrive", "C:") + "\\") / "XboxGames"}
    for drive in local_drives():
        anchor = Path(drive).anchor
        if anchor:
            roots.add(Path(anchor) / "XboxGames")
    for root in roots:
        for manifest in root.glob("*/Content/MicrosoftGame.config"):
            try:
                config = ElementTree.parse(manifest).getroot()
            except (OSError, ElementTree.ParseError):
                continue
            location = manifest.parent
            title = location.parent.name
            for visual in config.findall(".//{*}ShellVisuals"):
                name = visual.get("DefaultDisplayName", "")
                if name and not name.startswith("ms-resource:"):
                    title = name
                    break
            yield Game(f"xbox:{canonical(location)}", title, "Xbox", location)


def canonical(path):
    return os.path.normcase(os.path.realpath(path))


def manual_game(path):
    path = Path(path)
    return Game(f"manual:{canonical(path)}", path.stem, "Manually added", path.parent, path)


def custom_games():
    try:
        data = json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ()
    return tuple(value for value in data if isinstance(value, str)) if isinstance(data, list) else ()


def save_custom_games(paths):
    save_library_data(CONFIG, paths)


def custom_artwork():
    try:
        contents = json.loads(ARTWORK_CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {key: value for key, value in contents.items() if isinstance(value, str)} if isinstance(contents, dict) else {}


def save_custom_artwork(values):
    save_library_data(ARTWORK_CONFIG, values)


def save_library_data(target, value):
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=target.parent, delete=False) as output:
        temporary = Path(output.name)
        try:
            json.dump(value, output, ensure_ascii=False, indent=2)
            output.close()
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)


def discover(paths):
    games = {}
    for finder in (steam_games, epic_games, gog_games, xbox_games):
        try:
            for game in finder():
                games[game.key] = game
        except OSError:
            continue
    installed = {canonical(game.executable) for game in games.values() if game.executable}
    for value in paths:
        path = Path(value)
        if not path.is_absolute() or path.suffix.casefold() != ".exe" or not path.is_file():
            continue
        executable = canonical(path)
        if executable in installed:
            continue
        registered = next((game for game in games.values() if game.executable is None
                           and executable.startswith(canonical(game.location) + os.sep)), None)
        game = replace(registered, executable=path) if registered is not None else manual_game(path)
        games[game.key] = game
        installed.add(executable)
    return tuple(sorted(games.values(), key=lambda game: (game.title.casefold(), game.key)))


def running_games(games):
    matches = {}
    preferred = {}
    locations = [(game, canonical(game.location), canonical(game.executable) if game.executable else None)
                 for game in games]
    for process in psutil.process_iter(["name", "exe", "create_time"]):
        info = process.info
        name, executable = info["name"], info["exe"]
        if not executable or not name or name.casefold() in SKIP_PROCESSES:
            continue
        value = canonical(executable)
        for game, location, exact in locations:
            if value != exact and (game.source == "Manually added" or not value.startswith(location + os.sep)):
                continue
            rank = (value == exact, "launcher" not in name.casefold(), -process.pid)
            if game.key not in preferred or rank > preferred[game.key]:
                preferred[game.key] = rank
                matches[game.key] = RunningGame(name, process.pid, info["create_time"], Path(executable))
    return matches


def icon_executable(game):
    candidates = []
    for pattern in ("*.exe", "Binaries/Win64/*.exe", "*/Binaries/Win64/*.exe"):
        for path in game.location.glob(pattern):
            name = path.name.casefold()
            if name in SKIP_PROCESSES or name.startswith(("unins", "setup", "install", "crash", "redist")):
                continue
            candidates.append(path)
    label = re.sub(r"[^a-z0-9]", "", game.title.casefold())
    return min(candidates, key=lambda path: (
        not (label and label in re.sub(r"[^a-z0-9]", "", path.stem.casefold())),
        "launcher" in path.stem.casefold(),
        len(path.parts),
        path.name.casefold()
    ), default=None)
