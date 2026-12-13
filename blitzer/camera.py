"""Live input: webcam, IP camera (RTSP/HTTP) or a video file played in real time.

A background thread reads frames as fast as the source delivers them and keeps
only the newest one (buffer of 1). The processing loop always gets the latest
frame, so a slow detector drops frames instead of falling further and further
behind the real scene.

Every frame carries a timestamp in seconds:
- camera: time.monotonic() taken right after the grab, because webcams deliver
  uneven frame rates and dropped frames must not distort the time base;
- file: the frame's position in the video (frame number / fps), so speeds stay
  exact while the file is played at real-time pace with frames dropped.
"""
import sys
import threading
import time
from pathlib import Path

import cv2


def parse_source(source):
    """'0' -> camera index 0; URLs and paths stay strings."""
    return int(source) if str(source).isdigit() else source


def is_camera(source):
    return isinstance(source, int) or '://' in str(source)


class LiveSource:
    def __init__(self, source, size=None, fps=None, loop=False):
        source = parse_source(source)
        self.camera = is_camera(source)
        self.loop = loop
        if isinstance(source, int) and sys.platform == 'win32':
            # DirectShow opens much faster than MSMF and honours size/fps requests
            self.cap = cv2.VideoCapture(source, cv2.CAP_DSHOW)
        else:
            self.cap = cv2.VideoCapture(source)
        if not self.cap.isOpened():
            raise RuntimeError(f'Cannot open source: {source}')
        if self.camera:
            self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            if size:
                self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, size[0])
                self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, size[1])
            if fps:
                self.cap.set(cv2.CAP_PROP_FPS, fps)
        reported = self.cap.get(cv2.CAP_PROP_FPS)
        self.fps = reported if reported and 0 < reported < 1000 else 30.0
        self.name = f'camera {source}' if isinstance(source, int) else Path(str(source)).name
        self._lock = threading.Condition()
        self._frame = None
        self._time = None
        self._wall = None
        self.dropped = 0
        self.wall = None
        self._seq = 0
        self._taken = 0
        self.grabbed = 0
        self.failed = None
        self.running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _publish(self, frame, t):
        with self._lock:
            self._frame, self._time, self._wall = frame, t, time.monotonic()
            self._seq += 1
            self.grabbed += 1
            self._lock.notify_all()

    def _run(self):
        try:
            if self.camera:
                self._run_camera()
            else:
                self._run_file()
        except Exception as exc:  # surface errors in the main thread
            self.failed = exc
        finally:
            with self._lock:
                self.running = False
                self._lock.notify_all()

    def _run_camera(self):
        misses = 0
        while self.running:
            ok, frame = self.cap.read()
            t = time.monotonic()
            if not ok:
                misses += 1
                if misses > 50:
                    raise RuntimeError('Camera delivers no frames')
                time.sleep(0.02)
                continue
            misses = 0
            self._publish(frame, t)

    def _run_file(self):
        """Pace the file like a camera: frame i is due at start + i / fps."""
        start = time.monotonic()
        index = 0
        offset = 0.0
        while self.running:
            due = start + index / self.fps
            wait = due - time.monotonic()
            if wait > 0:
                time.sleep(wait)
                ok, frame = self.cap.read()
            elif time.monotonic() - due > 1 / self.fps and self._seq > self._taken:
                # behind and the last frame was not even used: skip decoding to BGR
                ok, frame = self.cap.grab(), None
            else:
                ok, frame = self.cap.read()
            if not ok:
                if not self.loop or index == 0:
                    return
                self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                offset += index / self.fps + 1.0  # jump in time so tracks restart
                start, index = time.monotonic(), 0
                continue
            if frame is not None:
                self._publish(frame, offset + index / self.fps)
            index += 1

    def read(self, timeout=5.0):
        """Newest frame not returned before: (ok, frame, timestamp_s)."""
        with self._lock:
            ready = self._lock.wait_for(lambda: self._seq > self._taken or not self.running, timeout)
            if self.failed:
                raise RuntimeError(str(self.failed)) from self.failed
            if not ready or self._seq == self._taken:
                return False, None, None
            self.dropped = self._seq - self._taken - 1
            self.wall = self._wall  # monotonic time the frame arrived, for the latency display
            self._taken = self._seq
            return True, self._frame, self._time

    def release(self):
        self.running = False
        self._thread.join(timeout=2)
        self.cap.release()
