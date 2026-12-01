import ctypes
import json
import re
import struct
import tempfile
import zlib
from ctypes import wintypes as w
from http.client import HTTPException
from math import hypot
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

from core.paths import profile_root
from core.windows_cleanup import GUID


COVER_WIDTH = 208
COVER_HEIGHT = 312
COVER_RADIUS = 14
STEAM_STORE = "https://api.steampowered.com/IStoreBrowseService/GetItems/v1/"
STEAM_CDN = "https://shared.fastly.steamstatic.com/store_item_assets/steam/apps"
STEAM_CAPSULE = re.compile(r"(?:[a-f0-9]{40}/)?library_(?:600x900|capsule)(?:_2x)?\.(?:jpg|png)")
MAX_COVER_BYTES = 3 * 1024 * 1024


def cover_cache():
    return profile_root() / "cache" / "game-covers"


def steam_cover_urls(app_id):
    query = urlencode({"input_json": json.dumps({
        "ids": [{"appid": int(app_id)}],
        "context": {"language": "english", "country_code": "US", "steam_realm": 1},
        "data_request": {"include_assets": True},
    })})
    try:
        with urlopen(f"{STEAM_STORE}?{query}", timeout=3) as response:
            items = json.loads(response.read(256 * 1024))["response"]["store_items"]
        assets = next(item["assets"] for item in items if str(item.get("appid")) == app_id)
        filenames = (assets.get("library_capsule_2x"), assets.get("library_capsule"))
    except (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError, StopIteration):
        filenames = ()
    filenames = (*filenames, "library_600x900.jpg")
    for filename in dict.fromkeys(name for name in filenames if isinstance(name, str)):
        if STEAM_CAPSULE.fullmatch(filename):
            yield f"{STEAM_CDN}/{app_id}/{filename}"


def steam_poster(app_id):
    if not app_id or not re.fullmatch(r"[0-9]{1,10}", app_id):
        return None
    directory = cover_cache()
    for extension in ("jpg", "png"):
        path = directory / f"{app_id}.{extension}"
        if path.is_file():
            return path
    for url in steam_cover_urls(app_id):
        try:
            with urlopen(url, timeout=3) as response:
                data = response.read(MAX_COVER_BYTES + 1)
        except (OSError, HTTPException):
            continue
        signature = b"\x89PNG\r\n\x1a\n" if url.endswith(".png") else b"\xff\xd8\xff"
        if len(data) > MAX_COVER_BYTES or not data.startswith(signature):
            continue
        path = directory / f"{app_id}.{url.rsplit('.', 1)[-1]}"
        directory.mkdir(parents=True, exist_ok=True)
        temporary_path = None
        try:
            with tempfile.NamedTemporaryFile(dir=directory, suffix=".download", delete=False) as temporary:
                temporary_path = Path(temporary.name)
                temporary.write(data)
            temporary_path.replace(path)
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)
        return path
    return None


class Size(ctypes.Structure):
    _fields_ = [("width", w.LONG), ("height", w.LONG)]


class Bitmap(ctypes.Structure):
    _fields_ = [
        ("kind", w.LONG), ("width", w.LONG), ("height", w.LONG), ("stride", w.LONG),
        ("planes", w.WORD), ("depth", w.WORD), ("bits", ctypes.c_void_p)
    ]


def api(library, name, result, *arguments):
    function = getattr(library, name)
    function.restype = result
    function.argtypes = arguments
    return function


def png_chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def bitmap_png(handle, fit=None):
    gdi, user = ctypes.windll.gdi32, ctypes.windll.user32
    get_object = api(gdi, "GetObjectW", ctypes.c_int, w.HANDLE, ctypes.c_int, ctypes.c_void_p)
    get_bits = api(gdi, "GetDIBits", ctypes.c_int, w.HDC, w.HBITMAP, w.UINT, w.UINT,
                   ctypes.c_void_p, ctypes.c_void_p, w.UINT)
    get_dc = api(user, "GetDC", w.HDC, w.HWND)
    release_dc = api(user, "ReleaseDC", ctypes.c_int, w.HWND, w.HDC)
    bitmap = Bitmap()
    if not get_object(handle, ctypes.sizeof(bitmap), ctypes.byref(bitmap)):
        return None
    width, height = bitmap.width, bitmap.height
    if not (0 < width <= 512 and 0 < height <= 512):
        return None
    header = ctypes.create_string_buffer(struct.pack("<IiiHHIIiiII", 40, width, -height, 1, 32, 0,
                                                      0, 0, 0, 0, 0))
    pixels = ctypes.create_string_buffer(width * height * 4)
    dc = get_dc(None)
    if not dc:
        return None
    try:
        if get_bits(dc, handle, 0, height, pixels, header, 0) != height:
            return None
    finally:
        release_dc(None, dc)
    bgra = pixels.raw
    rgba = bytearray(len(bgra))
    rgba[0::4], rgba[1::4], rgba[2::4] = bgra[2::4], bgra[1::4], bgra[0::4]
    alpha = bgra[3::4]
    rgba[3::4] = alpha if any(alpha) else b"\xff" * (width * height)
    if fit:
        rgba, width, height = fit_bitmap(rgba, width, height, *fit)
        round_poster_corners(rgba, width, height, *fit)
    stride = width * 4
    rows = b"".join(b"\0" + rgba[index:index + stride] for index in range(0, len(rgba), stride))
    png_header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + png_chunk(b"IHDR", png_header)
            + png_chunk(b"IDAT", zlib.compress(rows)) + png_chunk(b"IEND", b""))


def fit_bitmap(pixels, width, height, max_width, max_height):
    scale = min(max_width / width, max_height / height)
    new_width, new_height = max(1, round(width * scale)), max(1, round(height * scale))
    if (new_width, new_height) == (width, height):
        return pixels, width, height
    columns = [min(width - 1, (x * width) // new_width) * 4 for x in range(new_width)]
    rows = bytearray()
    for y in range(new_height):
        start = min(height - 1, (y * height) // new_height) * width * 4
        rows.extend(b"".join(pixels[start + x:start + x + 4] for x in columns))
    return rows, new_width, new_height


def round_poster_corners(pixels, width, height, poster_width, poster_height):
    radius = COVER_RADIUS
    offset_x = (poster_width - width) // 2
    offset_y = (poster_height - height) // 2
    # Apply the mask in card coordinates, including when a custom image is letterboxed.
    for y in range(min(height // 2, max(0, radius - offset_y))):
        for x in range(min(width // 2, max(0, radius - offset_x))):
            distance = hypot(radius - offset_x - x - .5, radius - offset_y - y - .5)
            coverage = min(1, max(0, radius + .5 - distance))
            for row in (y, height - 1 - y):
                for column in (x, width - 1 - x):
                    alpha = (row * width + column) * 4 + 3
                    pixels[alpha] = round(pixels[alpha] * coverage)


def shell_image(path, thumbnail=False):
    ole = ctypes.windll.ole32
    initialize = api(ole, "CoInitializeEx", ctypes.c_long, ctypes.c_void_p, w.DWORD)
    uninitialize = api(ole, "CoUninitialize", None)
    if initialize(None, 2) < 0:
        return None
    image = ctypes.c_void_p()
    bitmap = w.HBITMAP()
    try:
        create = api(ctypes.windll.shell32, "SHCreateItemFromParsingName", ctypes.c_long,
                     w.LPCWSTR, ctypes.c_void_p, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))
        iid = GUID.parse("bcc18b79-ba16-442f-80c4-8a59c30c463b")
        if create(str(path), None, ctypes.byref(iid), ctypes.byref(image)) < 0:
            return None
        vtable = ctypes.cast(image, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        get_image = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, Size, w.DWORD,
                                      ctypes.POINTER(w.HBITMAP))(vtable[3])
        size = Size(COVER_WIDTH, COVER_HEIGHT) if thumbnail else Size(66, 66)
        flags = 0x8 if thumbnail else 0x4  # SIIGBF_THUMBNAILONLY / SIIGBF_ICONONLY
        if get_image(image, size, flags, ctypes.byref(bitmap)) < 0:
            return None
        return bitmap_png(bitmap, (COVER_WIDTH, COVER_HEIGHT) if thumbnail else None)
    finally:
        if bitmap:
            api(ctypes.windll.gdi32, "DeleteObject", w.BOOL, w.HANDLE)(bitmap)
        if image.value:
            vtable = ctypes.cast(image, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
            ctypes.WINFUNCTYPE(w.ULONG, ctypes.c_void_p)(vtable[2])(image)
        uninitialize()
