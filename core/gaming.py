import subprocess
import threading
import time
import uuid
from collections import defaultdict, deque

import psutil

from core.fps_probe import PRESENTMON, FrameCSV, capture_command, capture_error, launch_error, logger
from core.i18n import tr


class GamingMonitor:
    def __init__(self):
        self.process = None
        self.lock = threading.Lock()
        self.frames = deque(maxlen=20000)
        self.history = deque(maxlen=120)
        self.active = False
        self.game = ""
        self.pid = None
        self.target_created = None
        self.status = "Ready"
        self.started = None
        self.elapsed = 0
        self.reset_statistics()

    def reset_statistics(self):
        self.fps = self.frametime = self.average = self.peak = None
        self.total_fps = self.samples = self.received = 0
        self.header_found = self.unsupported_csv = False
        self.last_error = ""
        self.messages = deque(maxlen=12)

    def start(self, game, pid=None, created=None):
        self.stop()
        self.game, self.pid, self.target_created = game.strip(), pid, created
        self.reset_statistics()
        self.history.clear()
        if not PRESENTMON.is_file():
            self.status = "PresentMon not installed"
            logger().error("Bundled PresentMon not found: %s", PRESENTMON)
            return
        if self.target_exited():
            self.status = "The selected game process ended. Select it again."
            return
        session = "MoonSlide-" + uuid.uuid4().hex
        command = capture_command(session, self.game, self.pid)
        try:
            process = subprocess.Popen(
                command, cwd=PRESENTMON.parent, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, text=True, encoding="utf-8-sig",
                errors="replace", bufsize=1, creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except OSError as error:
            logger().exception("Could not launch PresentMon: %r", command)
            self.status = launch_error(error)
            return
        self.process = process
        self.active = True
        self.started = time.monotonic()
        self.elapsed = 0
        self.status = "Starting PresentMon and Windows ETW..."
        logger().info("Capture started child=%d target=%r command=%r", process.pid, self.game, command)
        threading.Thread(target=self.read_frames, args=(process, session), name="PresentMon capture").start()

    def target_exited(self):
        if self.pid is None:
            return False
        try:
            process = psutil.Process(self.pid)
            return not process.is_running() or (
                self.target_created is not None and process.create_time() != self.target_created
            )
        except psutil.NoSuchProcess:
            return True
        except psutil.AccessDenied:
            return False

    def read_frames(self, process, session):
        parser = FrameCSV()
        drained = threading.Event()

        def read_errors():
            try:
                for line in process.stderr:
                    self.capture_message(process, line)
            finally:
                process.stderr.close()
                drained.set()

        threading.Thread(target=read_errors, name="PresentMon stderr", daemon=True).start()
        try:
            for line in process.stdout:
                previous = parser.columns
                frame = parser.feed(line)
                with self.lock:
                    if self.process is process:
                        self.header_found = parser.columns is not None
                        self.unsupported_csv = parser.unrecognized_header
                        if frame is not None:
                            key, milliseconds = frame
                            self.frames.append((time.monotonic(), key, milliseconds))
                            self.received += 1
                            if self.received == 1:
                                logger().info("First frame session=%s PID=%s", session, key[0])
                if previous is None and parser.columns:
                    logger().info("CSV header session=%s: %s", session, line.strip())
                elif not parser.columns and line.strip() and not parser.unrecognized_header:
                    self.capture_message(process, line)
        except (OSError, ValueError):
            logger().exception("PresentMon output reader failed")
        finally:
            process.stdout.close()
            try:
                code = process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                code = process.wait()
            drained.wait(1)
            with self.lock:
                if self.process is process:
                    self.exit_result = code
            logger().info("PresentMon exit session=%s code=%s invalid_rows=%s", session, code, parser.invalid)
            if code != 0:
                try:
                    subprocess.run(
                        [str(PRESENTMON), "--session_name", session, "--terminate_existing_session"],
                        cwd=PRESENTMON.parent, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        timeout=4, creationflags=subprocess.CREATE_NO_WINDOW,
                    )
                except (OSError, subprocess.SubprocessError):
                    logger().exception("Could not clean up owned ETW session %s", session)

    def capture_message(self, process, line):
        text = line.strip()[:500]
        if not text:
            return
        with self.lock:
            if self.process is process and text not in self.messages:
                self.messages.append(text)
                self.last_error = text
                logger().info("PresentMon child=%s: %s", process.pid, text)

    def tick(self):
        if not self.active:
            return
        now = time.monotonic()
        self.elapsed = int(now - self.started)
        self.fps = self.frametime = None
        if self.target_exited():
            self.stop()
            self.status = "The selected game process ended. Select it again."
            return
        groups = defaultdict(list)
        with self.lock:
            while self.frames and now - self.frames[0][0] > 1.5:
                self.frames.popleft()
            for _, key, milliseconds in self.frames:
                groups[key].append(milliseconds)
            received, header = self.received, self.header_found
            messages = tuple(self.messages)
            exit_result = getattr(self, "exit_result", None)
        if exit_result is not None:
            self.active = False
            self.status = capture_error(messages, exit_result) or tr("Capture stopped (code {0}). Open FPS Diagnostics.", exit_result)
        elif groups and len(values := max(groups.values(), key=len)) >= 2:
            self.frametime = sum(values) / len(values)
            self.fps = 1000 / self.frametime
            self.status = tr("FPS capture active | {0} frames received", received)
            self.total_fps += self.fps
            self.samples += 1
            self.average = self.total_fps / self.samples
            self.peak = max(self.peak or 0, self.fps)
        elif self.elapsed >= 8:
            if self.unsupported_csv:
                self.status = "The PresentMon CSV format has no supported frame-time column."
            else:
                self.status = capture_error(messages) or tr(
                    "No frames from the selected PID. Keep the game rendering and check the selected process."
                    if header or received else
                    "PresentMon has supplied no frame CSV. Check the game process and open FPS Diagnostics."
                )
        else:
            self.status = "Collecting frame data..." if header else "Starting PresentMon and Windows ETW..."
        self.history.append(self.fps)

    def stop(self):
        if self.active and self.started is not None:
            self.elapsed = int(time.monotonic() - self.started)
        self.active = False
        with self.lock:
            process = self.process
            self.process = None
            self.exit_result = None
            self.frames.clear()
        if process is not None and process.poll() is None:
            try:
                process.terminate()
            except OSError:
                logger().exception("Could not stop PresentMon child %s", process.pid)
        self.fps = self.frametime = None
        self.status = "Session stopped"
