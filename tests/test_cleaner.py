import os
import tempfile
import threading
import unittest
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from core.cleaner import Rule, TEMP, clean_files, clean_recycle_bin, scan_files
from core.windows_cleanup import FILE_READ_ATTRIBUTES, FileStandardInfo, GuardedFiles
from pages.cleaner import confirm_cleanup, confirm_empty_bin


@unittest.skipUnless(os.name == "nt", "Smart Cleaner uses Windows file handles")
class CleanerFilesTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="moonslide-cleaner-test-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "allowed"
        self.root.mkdir()
        self.rules = (Rule("user_temp", str(self.root), TEMP, age=0),)
        self.cancel = threading.Event()

    def file(self, path, size=8192):
        path.write_bytes(b"x" * size)
        return path

    def scan(self):
        result = scan_files(self.rules, self.cancel)
        self.assertEqual(result.errors, 0)
        return result.files

    def test_only_allowlisted_names_and_root(self):
        eligible = self.file(self.root / "old.tmp")
        document = self.file(self.root / "document.pdf")
        settings = self.file(self.root / "settings.json")
        sibling = self.root.with_name("allowed-other")
        sibling.mkdir()
        outside = self.file(sibling / "outside.tmp")
        nested = self.root / "game"
        nested.mkdir()
        save = self.file(nested / "save.tmp")
        hardlink_source = self.file(self.root / "linked.tmp")
        os.link(hardlink_source, sibling / "alias.tmp")
        files = self.scan()
        self.assertEqual([item.path for item in files], [str(eligible)])
        forged = tuple(replace(files[0], path=path) for path in (
            str(outside), str(self.root / ".." / sibling.name / outside.name),
            str(document), str(save), str(eligible) + ":alternate.tmp",
        ))
        report = clean_files(self.rules, forged, True, self.cancel)
        self.assertEqual(report.counts["Skipped"], len(forged))
        self.assertEqual(report.reclaimed, 0)
        self.assertTrue(all(path.exists() for path in (eligible, document, settings, outside, save)))

    def test_junction_swap_after_scan_is_skipped(self):
        import _winapi

        child = self.root / "child"
        child.mkdir()
        self.rules = (replace(self.rules[0], recursive=True),)
        victim = self.file(child / "file.tmp")
        outside = self.root.with_name("outside")
        outside.mkdir()
        protected = self.file(outside / "file.tmp")
        _winapi.CreateJunction(str(outside), str(self.root / "existing-junction"))
        try:
            files = self.scan()
            self.assertEqual([item.path for item in files], [str(victim)])
            old_child = self.root.with_name("original-child")
            child.rename(old_child)
            _winapi.CreateJunction(str(outside), str(child))
            try:
                report = clean_files(self.rules, files, True, self.cancel)
                self.assertEqual(report.counts["Skipped"], 1)
                self.assertTrue(protected.exists() and (old_child / victim.name).exists())
            finally:
                child.rmdir()
        finally:
            (self.root / "existing-junction").rmdir()

    def test_recent_changed_busy_and_access_denied(self):
        import _winapi

        changed = self.file(self.root / "changed.tmp")
        busy = self.file(self.root / "busy.tmp")
        denied = self.file(self.root / "denied.tmp")
        files = self.scan()
        self.assertFalse(scan_files((replace(self.rules[0], age=48 * 3600),), self.cancel).files)
        changed.write_bytes(b"changed")
        handle = _winapi.CreateFile(str(busy), 0x80000000, 0, 0, 3, 128, 0)
        self.addCleanup(_winapi.CloseHandle, handle)
        original_open = GuardedFiles.open

        @contextmanager
        def guarded(native, path, *args, **kwargs):
            if path == str(denied):
                raise PermissionError("Test access denial")
            with original_open(native, path, *args, **kwargs) as result:
                yield result

        with patch.object(GuardedFiles, "open", guarded):
            report = clean_files(self.rules, files, True, self.cancel)
        self.assertEqual(report.counts, {"Skipped": 2, "Error": 1})
        self.assertEqual(report.reclaimed, 0)
        self.assertTrue(all(path.exists() for path in (changed, busy, denied)))

    def test_cancel_and_count_only_deleted_allocation(self):
        paths = {str(self.file(self.root / f"{index}.tmp", 8192 + index)) for index in range(3)}
        scan = scan_files(self.rules, self.cancel, lambda *_: self.cancel.set())
        self.assertTrue(scan.cancelled)
        self.cancel.clear()
        files = self.scan()
        native = GuardedFiles()
        with native.open(files[0].path, FILE_READ_ATTRIBUTES, 7) as handle:
            allocated = native.query(handle, 1, FileStandardInfo).allocation
        report = clean_files(self.rules, files, True, self.cancel, lambda *_: self.cancel.set())
        self.assertTrue(report.cancelled)
        self.assertEqual(report.remaining, 2)
        self.assertEqual(report.counts, {"Deleted": 1})
        self.assertEqual(report.reclaimed, allocated)
        self.assertEqual({path for path in paths if not Path(path).exists()}, {files[0].path})

    def test_recycling_reports_zero_freed_and_never_falls_back(self):
        first = self.file(self.root / "first.tmp")
        second = self.file(self.root / "second.tmp")
        destination = self.root.with_name("mock-bin")
        destination.mkdir()

        class FakeRecycler:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def recycle(self, path, validate):
                validate()
                if path == str(second):
                    raise OSError("Recycling unavailable")
                Path(path).rename(destination / Path(path).name)

        report = clean_files(self.rules, self.scan(), False, self.cancel, recycler_factory=FakeRecycler)
        self.assertEqual(report.counts, {"Recycled": 1, "Error": 1})
        self.assertEqual(report.reclaimed, 0)
        self.assertEqual(report.recycled_bytes, 8192)
        self.assertTrue(second.exists() and (destination / first.name).exists() and not first.exists())


class CleanerConfirmationTest(unittest.TestCase):
    def test_permanent_requires_two_confirmations_and_warns_about_shaders(self):
        file = Mock(category="shaders", size=4096)
        with patch("pages.cleaner.messagebox.askyesno", side_effect=[True, False]) as ask:
            self.assertFalse(confirm_cleanup(None, (file,), True))
            self.assertEqual(ask.call_count, 2)
            self.assertIn("stutter", ask.call_args_list[0].args[1])
            self.assertEqual(ask.call_args_list[1].kwargs["default"], "no")
        with patch("pages.cleaner.messagebox.askyesno", return_value=False) as ask:
            self.assertFalse(confirm_cleanup(None, (file,), False))
            ask.assert_called_once()
            self.assertFalse(confirm_cleanup(None, (), True))
            ask.assert_called_once()

    def test_bin_confirmation_stale_snapshot_cancellation_and_measured_delta(self):
        before = (5, 24576)
        with patch("pages.cleaner.messagebox.askyesno", return_value=False) as ask:
            self.assertFalse(confirm_empty_bin(None, before))
            self.assertIn("Recycle Bin", ask.call_args.args[0])
        cancel = threading.Event()
        empty = Mock()
        stale = clean_recycle_bin(before, None, cancel, query=lambda: (4, 16384), empty=empty)
        self.assertIn("changed", stale.note)
        cancel.set()
        cancelled = clean_recycle_bin(before, None, cancel, query=lambda: before, empty=empty)
        self.assertIn("Cancelled", cancelled.note)
        empty.assert_not_called()
        cancel.clear()
        result = clean_recycle_bin(before, 42, cancel, query=Mock(side_effect=[before, (2, 8192)]), empty=empty)
        self.assertEqual((result.removed, result.reclaimed, result.remaining), (3, 16384, 2))
        empty.assert_called_once_with(42)


if __name__ == "__main__":
    unittest.main()
