import unittest

from core.fps_probe import FrameCSV, capture_command, capture_error, launch_error


class PresentMonTests(unittest.TestCase):
    def test_exact_pid_avoids_name_lookup(self):
        args = capture_command("MoonSlide-test", "example.exe", 42)
        self.assertIn("--process_id", args)
        self.assertNotIn("--process_name", args)
        self.assertNotIn("--stop_existing_session", args)

    def test_mixed_case_legacy_and_v2_timing(self):
        parser = FrameCSV()
        self.assertIsNone(parser.feed("\ufeffAPPLICATION,process ID,SwapChainAddress,MsBetweenPRESENTS"))
        self.assertEqual(parser.feed("game.exe,43,0x20,12.5"), ((43, "0x20"), 12.5))
        parser.feed("ProcessID,CPUFrameTime")
        self.assertEqual(parser.feed("43,9.3"), ((43, ""), 9.3))
        self.assertIsNone(parser.feed("43,NaN"))

    def test_etw_and_loader_error_classification(self):
        self.assertIn("ETW access denied", capture_error(["failed to start trace session (Access Denied)"]))
        self.assertIn("another ETW session", capture_error(["error: session already exists"]))
        self.assertIn("0xC0000135", capture_error([], 0xC0000135))

    def test_denial_to_spawn_is_separate_from_etw_failure(self):
        error = OSError("permission denied")
        error.winerror = 5
        self.assertIn("denied launching PresentMon", launch_error(error))


if __name__ == "__main__":
    unittest.main()
