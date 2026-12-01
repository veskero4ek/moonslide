import os
import re
import stat
import time
from collections import Counter
from contextlib import ExitStack, contextmanager, nullcontext
from dataclasses import dataclass, field
from pathlib import Path

from core.large_files import is_link
from core.windows_cleanup import (
    DELETE, FILE_READ_ATTRIBUTES, SHARE_DELETE, SHARE_READ_WRITE, FileBasicInfo,
    FileStandardInfo, GuardedFiles, WindowsRecycler, empty_bin, known_folder, query_bin, windows_directory,
)


DAY = 86400
PROTECTED = 0x1 | 0x4 | 0x400 | 0x1000  # Read-only, system, reparse, offline.
FILETIME_EPOCH = 11644473600
CATEGORIES = {
    "user_temp": ("User temporary files", "Temporary files at the top level only"),
    "windows_temp": ("Windows temporary files", "Temporary files at the top level only"),
    "thumbnails": ("Thumbnail cache", "Windows will rebuild thumbnails as needed"),
    "shaders": ("DirectX shader cache", "May cause temporary stutter in games"),
    "reports": ("Error reports and crash dumps", "Diagnostic files at least 7 days old"),
}
TEMP = r"[^\\/:]+\.(?:tmp|temp)"
DUMP = r"[^\\/:]+\.(?:dmp|mdmp|hdmp)"


@dataclass(frozen=True, slots=True)
class Rule:
    category: str
    root: str
    pattern: str
    age: int = 2 * DAY
    recursive: bool = False

    def permits(self, path):
        if not local_path(self.root) or not local_path(path):
            return False
        try:
            relative = os.path.relpath(path, self.root)
        except ValueError:
            return False
        parts = relative.split(os.sep)
        if any(part in ("", ".", "..") or part.endswith((" ", ".")) for part in parts):
            return False
        return (self.recursive or len(parts) == 1) and bool(re.fullmatch(
            self.pattern, parts[-1], re.IGNORECASE | re.ASCII
        ))


def local_path(path):
    drive, tail = os.path.splitdrive(path)
    return bool(re.fullmatch(r"[a-zA-Z]:", drive) and tail.startswith(os.sep)
                and ":" not in tail and path == os.path.normpath(path))


def windows_rules():
    local = Path(known_folder("f1b32785-6fba-4fcf-9d55-7b8e7f157091"))
    program_data = Path(known_folder("62ab5d82-fdc1-4dc3-a9dd-070d1d495d97"))
    windows = Path(windows_directory())
    rules = [
        Rule("user_temp", str(local / "Temp"), TEMP),
        Rule("windows_temp", str(windows / "Temp"), TEMP),
        Rule("thumbnails", str(local / "Microsoft/Windows/Explorer"),
             r"thumbcache_(?:[0-9]+|idx|sr|custom_stream|wide|exif)\.db"),
        Rule("shaders", str(local / "D3DSCache"), r"[^\\/:]+\.(?:bin|cache|idx|tmp)", recursive=True),
        Rule("reports", str(local / "CrashDumps"), DUMP, 7 * DAY),
        Rule("reports", str(windows / "Minidump"), DUMP, 7 * DAY),
        Rule("reports", str(windows), r"memory\.dmp", 7 * DAY),
    ]
    for base in (local, program_data):
        for folder in ("ReportArchive", "ReportQueue"):
            rules.append(Rule("reports", str(base / "Microsoft/Windows/WER" / folder),
                              f"(?:report\\.wer|{DUMP})", 7 * DAY, True))
    return tuple(rules)


class SkipFile(OSError):
    pass


def file_signature(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
            getattr(info, "st_birthtime_ns", info.st_ctime_ns))


def eligible(info, age, now):
    attrs = getattr(info, "st_file_attributes", 0)
    return (stat.S_ISREG(info.st_mode) and not is_link(info) and not attrs & PROTECTED
            and info.st_nlink == 1 and info.st_ino != 0
            and max(info.st_mtime, getattr(info, "st_birthtime", info.st_ctime)) <= now - age)


@dataclass(frozen=True, slots=True)
class Candidate:
    path: str
    category: str
    signature: tuple
    change_time: int

    @property
    def size(self):
        return self.signature[2]


@dataclass(slots=True)
class Scan:
    files: list = field(default_factory=list)
    checked: int = 0
    skipped: int = 0
    errors: int = 0
    cancelled: bool = False


@dataclass(frozen=True, slots=True)
class Outcome:
    path: str
    status: str
    detail: str
    size: int = 0
    reclaimed: int = 0


@dataclass(slots=True)
class Cleanup:
    outcomes: list = field(default_factory=list)
    counts: Counter = field(default_factory=Counter)
    reclaimed: int = 0
    recycled_bytes: int = 0
    cancelled: bool = False
    remaining: int = 0


def scan_files(rules, cancel, progress=lambda *_: None):
    result = Scan()
    native = GuardedFiles()
    seen = set()
    now = time.time()
    next_report = 0
    for rule in rules:
        if cancel.is_set():
            break
        if not local_path(rule.root):
            result.errors += 1
            continue
        folders = [rule.root]
        while folders and not cancel.is_set():
            folder = folders.pop()
            try:
                with locked_parents(native, folder, include_folder=True), os.scandir(folder) as entries:
                    for entry in entries:
                        if cancel.is_set():
                            break
                        try:
                            info = entry.stat(follow_symlinks=False)
                            if is_link(info):
                                result.skipped += 1
                            elif stat.S_ISDIR(info.st_mode):
                                if rule.recursive:
                                    folders.append(entry.path)
                            elif rule.permits(entry.path):
                                result.checked += 1
                                info = os.lstat(entry.path)
                                key = os.path.normcase(entry.path)
                                if eligible(info, rule.age, now) and key not in seen:
                                    with native.open(entry.path, FILE_READ_ATTRIBUTES,
                                                     SHARE_READ_WRITE | SHARE_DELETE) as handle:
                                        basic = native.query(handle, 0, FileBasicInfo)
                                        if (basic.attributes & PROTECTED or too_recent(basic.changed, rule.age, now)
                                                or file_signature(handle_stat(handle)) != file_signature(info)
                                                or not native.matches_path(handle, entry.path)):
                                            result.skipped += 1
                                            continue
                                        seen.add(key)
                                        result.files.append(Candidate(
                                            entry.path, rule.category, file_signature(info), basic.changed
                                        ))
                                else:
                                    result.skipped += 1
                        except OSError:
                            result.errors += 1
                        moment = time.monotonic()
                        if moment >= next_report:
                            progress(result.checked, len(result.files))
                            next_report = moment + 0.2
            except FileNotFoundError:
                if folder != rule.root:
                    result.skipped += 1
            except OSError:
                result.errors += 1
    result.cancelled = cancel.is_set()
    progress(result.checked, len(result.files))
    return result


def approved_rule(candidate, rules):
    for rule in rules:
        if rule.category == candidate.category and rule.permits(candidate.path):
            return rule
    raise SkipFile("Path or file type is outside the cleanup allowlist.")


def handle_stat(handle):
    import _winapi
    import msvcrt

    process = _winapi.GetCurrentProcess()
    duplicate = _winapi.DuplicateHandle(process, handle, process, 0, False, 2)
    try:
        fd = msvcrt.open_osfhandle(duplicate, os.O_RDONLY)
    except OSError:
        _winapi.CloseHandle(duplicate)
        raise
    try:
        return os.fstat(fd)
    finally:
        os.close(fd)


@contextmanager
def locked_parents(native, path, include_folder=False):
    directories = list(reversed(Path(path).parents))
    if include_folder:
        directories.append(Path(path))
    with ExitStack() as stack:
        for parent in directories:
            directory = str(parent)
            handle = stack.enter_context(native.open(directory, FILE_READ_ATTRIBUTES, SHARE_READ_WRITE, True))
            info = native.query(handle, 0, FileBasicInfo)
            if not info.attributes & 0x10 or info.attributes & 0x400 or not native.matches_path(handle, directory):
                raise SkipFile("A parent folder was redirected or replaced.")
        yield


def too_recent(filetime, age, now):
    return filetime / 10_000_000 - FILETIME_EPOCH > now - age


def verify_file(native, handle, candidate, rule):
    info = handle_stat(handle)
    basic = native.query(handle, 0, FileBasicInfo)
    standard = native.query(handle, 1, FileStandardInfo)
    now = time.time()
    if (not native.matches_path(handle, candidate.path) or not eligible(info, rule.age, now)
            or basic.attributes & PROTECTED or standard.links != 1 or standard.pending or standard.directory
            or basic.changed != candidate.change_time or too_recent(basic.changed, rule.age, now)
            or file_signature(info) != candidate.signature):
        raise SkipFile("File changed, is recent, or is no longer an eligible regular file.")
    return max(0, standard.allocation)


def process_file(native, candidate, rules, recycler, cancel):
    rule = approved_rule(candidate, rules)
    path = candidate.path
    with locked_parents(native, path):
        with native.open(path, DELETE | FILE_READ_ATTRIBUTES, 0) as handle:
            allocated = verify_file(native, handle, candidate, rule)
            if cancel.is_set():
                raise SkipFile("Operation cancelled before processing the file.")
            if recycler is None:
                native.delete(handle)
        if recycler is not None:
            # Keep writers out while allowing the Shell to move the verified file.
            with native.open(path, FILE_READ_ATTRIBUTES, SHARE_DELETE) as handle:
                def verify_before_recycle():
                    if cancel.is_set():
                        raise SkipFile("Operation cancelled before recycling the file.")
                    verify_file(native, handle, candidate, rule)
                    current = os.lstat(path)
                    if not eligible(current, rule.age, time.time()) or file_signature(current) != candidate.signature:
                        raise SkipFile("The file at the original path was replaced.")

                verify_before_recycle()
                recycler.recycle(path, verify_before_recycle)
        try:
            os.lstat(path)
        except FileNotFoundError:
            return allocated if recycler is None else 0
        raise SkipFile("Windows did not remove the file from its original location.")


def clean_files(rules, selected, permanent, cancel, progress=lambda *_: None, recycler_factory=WindowsRecycler):
    result = Cleanup()
    if not selected or cancel.is_set():
        result.cancelled = cancel.is_set()
        result.remaining = len(selected)
        return result
    native = GuardedFiles()
    next_report = 0
    with (nullcontext(None) if permanent else recycler_factory()) as recycler:
        for candidate in selected:
            if cancel.is_set():
                break
            try:
                freed = process_file(native, candidate, rules, recycler, cancel)
                status = "Deleted" if permanent else "Recycled"
                outcome = Outcome(candidate.path, status, "", candidate.size, freed)
                result.reclaimed += freed
                if recycler is not None:
                    result.recycled_bytes += candidate.size
            except (SkipFile, FileNotFoundError) as error:
                outcome = Outcome(candidate.path, "Skipped", str(error))
            except OSError as error:
                if getattr(error, "winerror", None) in (32, 33):
                    outcome = Outcome(candidate.path, "Skipped", "File is in use.")
                else:
                    outcome = Outcome(candidate.path, "Error", str(error))
            result.outcomes.append(outcome)
            result.counts[outcome.status] += 1
            now = time.monotonic()
            if now >= next_report:
                progress(len(result.outcomes), len(selected))
                next_report = now + .2
    result.cancelled = cancel.is_set()
    result.remaining = len(selected) - len(result.outcomes)
    progress(len(result.outcomes), len(selected))
    return result


@dataclass(frozen=True, slots=True)
class BinCleanup:
    removed: int = 0
    reclaimed: int = 0
    remaining: int = 0
    note: str = ""


def clean_recycle_bin(expected, owner, cancel, query=query_bin, empty=empty_bin):
    before = query()
    if expected != before:
        return BinCleanup(remaining=before[0], note="Recycle Bin contents changed. Review them again.")
    if cancel.is_set():
        return BinCleanup(remaining=before[0], note="Cancelled before emptying the Recycle Bin.")
    if not before[0]:
        return BinCleanup()
    note = ""
    try:
        empty(owner)
    except OSError as error:
        note = str(error)
    after = query()
    return BinCleanup(max(0, before[0] - after[0]), max(0, before[1] - after[1]), after[0], note)
