import csv
import hashlib
import os
import sqlite3
import stat
import tempfile
import time
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from core.large_files import EXTENSION_CATEGORY, checked_directory, is_link


SAMPLE = 64 * 1024
BLOCK = 256 * 1024
BATCH = 128
READ_RATE = 80 * 1024**2
GROUP_ORDERS = {
    "Recoverable space": "savings DESC, g.id",
    "Copies": "g.copies DESC, g.id",
    "File name": "g.name_key, g.id",
    "Size": "g.size DESC, g.id",
    "Modified": "g.modified DESC, g.id",
}


@dataclass(frozen=True, slots=True)
class DuplicateFile:
    path: str
    size: int
    modified: float
    extension: str


class DuplicateResults:
    def __init__(self):
        self.directory = tempfile.TemporaryDirectory(prefix="moonslide-duplicates-")
        self.path = Path(self.directory.name) / "index.sqlite"

    def connect(self):
        db = sqlite3.connect(self.path, cached_statements=32)
        db.execute("PRAGMA cache_size = -4096")
        db.execute("PRAGMA temp_store = FILE")
        return db

    def close(self):
        self.directory.cleanup()

    def group_page(self, db, search, order, offset, limit):
        condition = ""
        parameters = ()
        if search:
            condition = """WHERE EXISTS (
                SELECT 1 FROM files f WHERE f.group_id = g.id AND instr(f.path_key, ?) > 0
            )"""
            parameters = (search.casefold(),)
        return db.execute(f"""
            SELECT g.id, g.name, g.copies, g.size, (g.copies - 1) * g.size AS savings
            FROM groups g {condition} ORDER BY {GROUP_ORDERS[order]} LIMIT ? OFFSET ?
        """, (*parameters, limit, offset)).fetchall()

    def members(self, db, group_id, offset, limit):
        rows = db.execute("""
            SELECT path, size, modified / 1000000000.0, extension
            FROM files WHERE group_id = ? ORDER BY id LIMIT ? OFFSET ?
        """, (group_id, limit, offset))
        return [DuplicateFile(*row) for row in rows]

    def export(self, filename, incomplete, cancel):
        with closing(self.connect()) as db, open(filename, "x", encoding="utf-8-sig", newline="") as output:
            writer = csv.writer(output)
            writer.writerow(("Group", "Copies", "Potential savings (bytes)", "Full path",
                             "Size (bytes)", "Extension", "Modified (local time)", "Scan status"))
            status = "Incomplete" if incomplete else "Complete"
            for group, copies, savings, path, size, extension, modified in db.execute("""
                SELECT g.id, g.copies, (g.copies - 1) * g.size, f.path, f.size,
                       f.extension, f.modified / 1000000000.0
                FROM groups g JOIN files f ON f.group_id = g.id ORDER BY g.id, f.id
            """):
                if cancel.is_set():
                    return
                date = datetime.fromtimestamp(modified).isoformat(sep=" ", timespec="seconds")
                writer.writerow((group, copies, savings, path, size, extension, date, status))


def path_key(path):
    return os.path.normcase(os.path.abspath(path))


def signature(info):
    # Windows path and handle stat can report different ctime values for a hard link.
    stable_time = getattr(info, "st_birthtime_ns", 0) if os.name == "nt" else info.st_ctime_ns
    return (str(info.st_dev), str(info.st_ino), info.st_size, info.st_mtime_ns, stable_time)


def check_file(info, expected):
    if is_link(info) or not stat.S_ISREG(info.st_mode) or signature(info) != expected:
        raise OSError("File disappeared or changed during the scan.")


def digest_file(path, expected, partial, cancel, pace):
    checked_directory(os.path.dirname(path))
    check_file(os.lstat(path), expected)
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        check_file(os.fstat(stream.fileno()), expected)
        if partial:
            first = stream.read(SAMPLE)
            digest.update(first)
            bytes_read = len(first)
            if expected[2] > SAMPLE:
                stream.seek(max(SAMPLE, expected[2] - SAMPLE))
                last = stream.read(SAMPLE)
                digest.update(last)
                bytes_read += len(last)
            if bytes_read != min(expected[2], 2 * SAMPLE):
                raise OSError("File was shortened during the scan.")
            pace(bytes_read)
        else:
            bytes_read = 0
            while not cancel.is_set():
                block = stream.read(BLOCK)
                if not block:
                    break
                bytes_read += len(block)
                digest.update(block)
                if bytes_read > expected[2]:
                    raise OSError("File grew during the scan.")
                pace(len(block))
            if not cancel.is_set() and bytes_read != expected[2]:
                raise OSError("File was shortened during the scan.")
        check_file(os.fstat(stream.fileno()), expected)
    check_file(os.lstat(path), expected)
    return None if cancel.is_set() else digest.digest()


def collect_files(db, roots, excluded, minimum, category, cancel, report):
    db.execute("CREATE TABLE pending (id INTEGER PRIMARY KEY, path TEXT)")
    roots = sorted(map(os.path.abspath, roots), key=len)
    selected = []
    selected_keys = []
    for root in roots:
        key = path_key(root)
        if not within(key, selected_keys):
            selected.append(root)
            selected_keys.append(key)
    db.executemany("INSERT INTO pending(path) VALUES (?)", ((root,) for root in selected))
    checked = skipped = pending_writes = 0
    while not cancel.is_set():
        item = db.execute("SELECT id, path FROM pending ORDER BY id DESC LIMIT 1").fetchone()
        if item is None:
            break
        item_id, folder = item
        db.execute("DELETE FROM pending WHERE id = ?", (item_id,))
        if within(path_key(folder), excluded):
            continue
        try:
            checked_directory(folder)
            with os.scandir(folder) as entries:
                for entry in entries:
                    if cancel.is_set():
                        break
                    try:
                        info = entry.stat(follow_symlinks=False)
                        if is_link(info):
                            skipped += 1
                        elif stat.S_ISDIR(info.st_mode):
                            db.execute("INSERT INTO pending(path) VALUES (?)", (entry.path,))
                        elif stat.S_ISREG(info.st_mode):
                            checked += 1
                            extension = os.path.splitext(entry.name)[1].lower().lstrip(".")
                            if info.st_size >= minimum and (
                                category == "All files"
                                or EXTENSION_CATEGORY.get(extension, "Other files") == category
                            ):
                                info = os.lstat(entry.path)
                                if is_link(info) or not stat.S_ISREG(info.st_mode) or info.st_size < minimum:
                                    skipped += 1
                                    continue
                                device, inode, size, modified, changed = signature(info)
                                identity = f"{device}:{inode}" if info.st_ino else path_key(entry.path)
                                db.execute("""
                                    INSERT OR IGNORE INTO files
                                    (identity, path, path_key, name, name_key, extension, dev, ino,
                                     size, modified, changed)
                                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                                """, (identity, entry.path, entry.path.casefold(), entry.name, entry.name.casefold(),
                                      extension, device, inode, size, modified, changed))
                    except OSError:
                        skipped += 1
                    pending_writes += 1
                    if pending_writes >= 2048:
                        db.commit()
                        pending_writes = 0
                    report("Listing files", checked, skipped, folder)
        except OSError:
            skipped += 1
        report("Listing files", checked, skipped, folder)
    db.execute("DROP TABLE pending")
    db.commit()
    return checked, skipped


def within(path, roots):
    return any(path == root or path.startswith(root.rstrip(os.sep) + os.sep) for root in roots)


def hash_candidates(db, column, predicate, partial, cancel, report, checked, skipped):
    last_id = 0
    hashed = 0
    available_at = time.monotonic()
    phase = "Comparing samples" if partial else "Verifying SHA-256"

    def pace(size):
        nonlocal available_at
        now = time.monotonic()
        available_at = max(available_at, now - 0.02) + size / READ_RATE
        if available_at > now:
            cancel.wait(available_at - now)

    report(phase, checked, skipped, "", force=True)
    while not cancel.is_set():
        rows = db.execute(f"""
            SELECT id, path, dev, ino, size, modified, changed
            FROM files WHERE id > ? AND {predicate} ORDER BY id LIMIT ?
        """, (last_id, BATCH)).fetchall()
        if not rows:
            break
        for file_id, path, *expected in rows:
            if cancel.is_set():
                break
            try:
                digest = digest_file(path, tuple(expected), partial, cancel, pace)
                if digest is not None:
                    db.execute(f"UPDATE files SET {column} = ? WHERE id = ?", (digest, file_id))
                    hashed += 1
            except OSError:
                skipped += 1
            report(phase, checked, skipped, path)
        last_id = rows[-1][0]
        db.commit()
    return skipped, hashed


def prepare_candidates(db, script, cancel):
    db.set_progress_handler(lambda: int(cancel.is_set()), 4096)
    try:
        db.executescript(script)
    except sqlite3.OperationalError as error:
        if error.sqlite_errorcode != sqlite3.SQLITE_INTERRUPT or not cancel.is_set():
            raise
    finally:
        db.set_progress_handler(None, 0)
    return not cancel.is_set()


def recheck_matches(db, cancel, report, checked, skipped):
    last_id = 0
    while not cancel.is_set():
        rows = db.execute("""
            SELECT f.id, f.path, f.dev, f.ino, f.size, f.modified, f.changed
            FROM files f WHERE f.id > ? AND f.digest IS NOT NULL AND EXISTS (
                SELECT 1 FROM files c WHERE c.size = f.size AND c.digest = f.digest AND c.id != f.id
            ) ORDER BY f.id LIMIT ?
        """, (last_id, BATCH)).fetchall()
        if not rows:
            break
        for file_id, path, *expected in rows:
            if cancel.is_set():
                break
            try:
                checked_directory(os.path.dirname(path))
                check_file(os.lstat(path), tuple(expected))
            except OSError:
                db.execute("UPDATE files SET digest = NULL WHERE id = ?", (file_id,))
                skipped += 1
            report("Checking for changed files", checked, skipped, path)
        db.commit()
        last_id = rows[-1][0]
    return skipped


def find_duplicates(roots, excluded, minimum, category, cancel, progress):
    results = DuplicateResults()
    next_report = 0

    def report(phase, checked, skipped, path, force=False):
        nonlocal next_report
        now = time.monotonic()
        if force or now >= next_report:
            progress(phase, checked, skipped, path)
            next_report = now + .2

    try:
        with closing(results.connect()) as db:
            db.executescript("""
                CREATE TABLE files (
                    id INTEGER PRIMARY KEY, identity TEXT UNIQUE, path TEXT, path_key TEXT,
                    name TEXT, name_key TEXT, extension TEXT, dev TEXT, ino TEXT, size INTEGER,
                    modified INTEGER, changed INTEGER, sample BLOB, digest BLOB,
                    candidate INTEGER DEFAULT 0, group_id INTEGER
                );
                CREATE TABLE groups (
                    id INTEGER PRIMARY KEY, size INTEGER, digest BLOB, copies INTEGER,
                    name TEXT, name_key TEXT, modified INTEGER
                );
            """)
            blocked = (*map(path_key, excluded), path_key(results.directory.name))
            checked, skipped = collect_files(db, roots, blocked, minimum, category, cancel, report)
            if not cancel.is_set() and prepare_candidates(db, """
                    CREATE INDEX sizes ON files(size);
                    UPDATE files SET candidate = 1 WHERE size IN (
                        SELECT size FROM files GROUP BY size HAVING COUNT(*) > 1
                    );
                """, cancel):
                skipped, _ = hash_candidates(db, "sample", "candidate = 1", True, cancel, report, checked, skipped)
            hashed = 0
            if not cancel.is_set() and prepare_candidates(db, """
                    CREATE INDEX samples ON files(size, sample) WHERE sample IS NOT NULL;
                    UPDATE files SET candidate = 2 WHERE sample IS NOT NULL AND (size, sample) IN (
                        SELECT size, sample FROM files WHERE sample IS NOT NULL
                        GROUP BY size, sample HAVING COUNT(*) > 1
                    );
                """, cancel):
                skipped, hashed = hash_candidates(db, "digest", "candidate = 2", False, cancel, report, checked, skipped)

            if hashed < 2:
                return results, (checked, skipped, 0, 0, 0), cancel.is_set()
            db.execute("CREATE INDEX digests ON files(size, digest) WHERE digest IS NOT NULL")
            if not cancel.is_set():
                skipped = recheck_matches(db, cancel, report, checked, skipped)
            report("Preparing results", checked, skipped, "", force=True)
            db.executescript("""
                INSERT INTO groups(size, digest, copies, name, name_key, modified)
                SELECT size, digest, COUNT(*), MIN(name), MIN(name_key), MAX(modified)
                FROM files WHERE digest IS NOT NULL GROUP BY size, digest HAVING COUNT(*) > 1;
                CREATE UNIQUE INDEX group_digest ON groups(size, digest);
                UPDATE files SET group_id = (
                    SELECT g.id FROM groups g WHERE g.size = files.size AND g.digest = files.digest
                ) WHERE digest IS NOT NULL;
                CREATE INDEX group_members ON files(group_id) WHERE group_id IS NOT NULL;
                CREATE INDEX group_name ON groups(name_key);
                CREATE INDEX group_copies ON groups(copies DESC, id);
                CREATE INDEX group_size ON groups(size DESC, id);
                CREATE INDEX group_modified ON groups(modified DESC, id);
                CREATE INDEX group_savings ON groups(((copies - 1) * size) DESC, id);
            """)
            groups, copies, savings = db.execute("""
                SELECT COUNT(*), COALESCE(SUM(copies), 0), COALESCE(SUM((copies - 1) * size), 0)
                FROM groups
            """).fetchone()
        return results, (checked, skipped, groups, copies, savings), cancel.is_set()
    except BaseException:
        results.close()
        raise
