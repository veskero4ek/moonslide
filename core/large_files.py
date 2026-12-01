import ctypes
import os
import stat
import time
from dataclasses import dataclass

import psutil


CATEGORIES = {
    "Videos": frozenset("mp4 mkv avi mov webm wmv m4v mpg mpeg ts flv".split()),
    "Archives": frozenset("zip 7z rar tar gz bz2 xz tgz zst cab".split()),
    "Images": frozenset("jpg jpeg png gif bmp webp tiff tif heic avif raw dng svg psd ico".split()),
    "Documents": frozenset("pdf doc docx xls xlsx ppt pptx odt ods odp txt rtf csv epub".split()),
    "Installers": frozenset("exe msi msix msp msu appx appxbundle msixbundle iso".split()),
}
EXTENSION_CATEGORY = {
    extension: category
    for category, extensions in CATEGORIES.items()
    for extension in extensions
}


@dataclass(frozen=True, slots=True)
class LargeFile:
    path: str
    name: str
    size: int
    modified: float


def local_drives():
    drives = (partition.mountpoint for partition in psutil.disk_partitions(all=True))
    if os.name == "nt":
        drive_type = ctypes.windll.kernel32.GetDriveTypeW
        drives = (drive for drive in drives if drive_type(ctypes.c_wchar_p(drive)) in (2, 3, 5, 6))
    return sorted(set(drives), key=str.casefold)


def is_link(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def checked_directory(root):
    root = os.path.abspath(root)
    ancestor = root
    while True:
        info = os.lstat(ancestor)
        if is_link(info) or not stat.S_ISDIR(info.st_mode):
            raise OSError("Choose a folder outside symbolic links and reparse points.")
        parent = os.path.dirname(ancestor)
        if parent == ancestor:
            return root
        ancestor = parent


def find_large_files(root, minimum, name, extension, category, cancel, progress):
    root = checked_directory(root)
    name = name.casefold()
    extension = extension.casefold().lstrip(".")
    pending = [root]
    matches = []
    checked = total = skipped = 0
    next_report = 0

    while pending and not cancel.is_set():
        current = pending.pop()
        try:
            # A directory can change after it is added to the pending list.
            if is_link(os.lstat(current)):
                skipped += 1
                continue
            with os.scandir(current) as entries:
                for entry in entries:
                    if cancel.is_set():
                        break
                    try:
                        info = entry.stat(follow_symlinks=False)
                        if is_link(info):
                            skipped += 1
                        elif stat.S_ISDIR(info.st_mode):
                            pending.append(entry.path)
                        elif stat.S_ISREG(info.st_mode):
                            checked += 1
                            if info.st_size >= minimum:
                                filename = entry.name.casefold()
                                suffix = os.path.splitext(filename)[1].lstrip(".")
                                file_category = EXTENSION_CATEGORY.get(suffix, "Other files")
                                if (
                                    name in filename
                                    and (not extension or filename.endswith("." + extension))
                                    and (category == "All files" or category == file_category)
                                ):
                                    matches.append(LargeFile(
                                        entry.path, entry.name, info.st_size, info.st_mtime
                                    ))
                                    total += info.st_size
                    except OSError:
                        skipped += 1
                    now = time.monotonic()
                    if now >= next_report:
                        progress(checked, len(matches), total, skipped, current)
                        next_report = now + 0.2
        except OSError:
            if current == root:
                raise
            skipped += 1

    progress(checked, len(matches), total, skipped, "")
    return matches
