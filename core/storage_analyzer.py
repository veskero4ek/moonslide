import os
import stat
import time


def scan_folder(root, cancel, progress):

    root = os.path.abspath(root)

    rows = []
    files = 0
    total = 0
    skipped = 0

    last_update = 0

    # Передаём промежуточный результат
    def report(force=False):

        nonlocal last_update

        now = time.monotonic()

        if force or now - last_update >= 0.2:

            progress({
                "files": files,
                "size": total,
                "skipped": skipped
            })

            last_update = now

    # Проверяем системные ссылки
    def safe_stat(entry):

        nonlocal skipped

        try:
            info = entry.stat(
                follow_symlinks=False
            )

            attributes = getattr(
                info,
                "st_file_attributes",
                0
            )

            reparse = getattr(
                stat,
                "FILE_ATTRIBUTE_REPARSE_POINT",
                0x400
            )

            if (
                stat.S_ISLNK(info.st_mode)
                or attributes & reparse
            ):
                skipped += 1
                return None

            return info

        except OSError:
            skipped += 1
            return None

    # Сканируем содержимое папки
    def folder_size(path):

        nonlocal files, total, skipped

        size = 0
        count = 0

        stack = [path]

        while stack and not cancel.is_set():

            current = stack.pop()

            try:

                with os.scandir(current) as entries:

                    for entry in entries:

                        if cancel.is_set():
                            break

                        info = safe_stat(entry)

                        if info is None:
                            report()
                            continue

                        if stat.S_ISDIR(info.st_mode):

                            stack.append(entry.path)

                        elif stat.S_ISREG(info.st_mode):

                            size += info.st_size
                            total += info.st_size

                            count += 1
                            files += 1

                        report()

            except OSError:

                skipped += 1
                report()

        return size, count

    root_size = 0
    root_count = 0

    # Анализируем папки первого уровня
    with os.scandir(root) as entries:

        for entry in entries:

            if cancel.is_set():
                break

            info = safe_stat(entry)

            if info is None:
                report()
                continue

            if stat.S_ISDIR(info.st_mode):

                size, count = folder_size(
                    entry.path
                )

                rows.append({
                    "name": entry.name,
                    "path": entry.path,
                    "size": size,
                    "files": count
                })

            elif stat.S_ISREG(info.st_mode):

                root_size += info.st_size
                root_count += 1

                total += info.st_size
                files += 1

            report()

    # Файлы непосредственно в выбранной папке
    if root_count:

        rows.append({
            "name": "[Files in selected folder]",
            "path": root,
            "size": root_size,
            "files": root_count
        })

    # Сортируем от больших папок к маленьким
    rows.sort(
        key=lambda row: row["size"],
        reverse=True
    )

    report(force=True)

    return {
        "path": root,
        "rows": rows,
        "total": total,
        "files": files,
        "skipped": skipped,
        "cancelled": cancel.is_set()
    }
