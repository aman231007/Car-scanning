"""Video input: OpenCV first, FFmpeg as fallback when OpenCV lacks a codec."""
import cv2
import numpy as np


class VideoReader:
    """Validate the first frame and fall back when OpenCV lacks a codec."""

    def __init__(self, source, decoder='auto'):
        self.cap = None
        self.frames = None
        self.first = None
        if decoder != 'ffmpeg':
            self.cap = cv2.VideoCapture(source)
            ok, frame = self.cap.read()
            self.fps = self.cap.get(cv2.CAP_PROP_FPS)
            if ok and self.fps > 0 and np.isfinite(self.fps):
                self.first = frame
                self.first_time = self._position()
                self.last_time = None
                return
            self.cap.release()
            self.cap = None
            print('OpenCV could not decode the video; trying FFmpeg.', flush=True)
        try:
            import imageio_ffmpeg
            self.frames = imageio_ffmpeg.read_frames(source, pix_fmt='bgr24')
            metadata = next(self.frames)
            self.fps = metadata['fps']
            self.size = metadata['size']
            self.first = self._next_frame()
            if self.first is None or not self.fps or (not np.isfinite(self.fps)):
                raise RuntimeError('No readable frames or valid frame rate')
        except Exception as exc:
            self.release()
            raise RuntimeError(f'Cannot decode video: {exc}. Run with the Python in .venv and install requirements.txt. Check that your terminal can read the source file.') from exc

    def _next_frame(self):
        data = next(self.frames, None)
        if data is None:
            return None
        width, height = self.size
        return np.frombuffer(data, np.uint8).reshape(height, width, 3).copy()

    def _position(self):
        value = self.cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
        return value if np.isfinite(value) else None

    def timestamp(self):
        """Presentation time (s) of the frame read last, from the file; None if unknown.

        Security cameras often record with a variable frame rate, so frame
        number / fps can be off by a frame or two; the file's own timestamps are not.
        """
        return getattr(self, 'last_time', None)

    def read(self):
        if self.first is not None:
            frame, self.first = (self.first, None)
            if self.cap is not None:
                self.last_time = self.first_time
            return (True, frame)
        if self.cap is not None:
            ok, frame = self.cap.read()
            self.last_time = self._position() if ok else None
            return ok, frame
        frame = self._next_frame()
        return (frame is not None, frame)

    def release(self):
        if self.cap is not None:
            self.cap.release()
        if self.frames is not None:
            self.frames.close()


class FrameWriter:
    """H.264 MP4 through an FFmpeg pipe; starts with the first frame's size."""

    def __init__(self, path, fps, preset='fast'):
        self.path = path
        self.fps = fps
        self.preset = preset
        self.process = None
        self.frames = 0

    def write(self, frame, repeat=1):
        import subprocess
        import imageio_ffmpeg
        if self.process is None:
            height, width = frame.shape[:2]
            self.process = subprocess.Popen(
                [imageio_ffmpeg.get_ffmpeg_exe(), '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'bgr24',
                 '-s', f'{width}x{height}', '-r', str(self.fps), '-i', 'pipe:0', '-an', '-c:v', 'libx264',
                 '-preset', self.preset, '-crf', '18', '-pix_fmt', 'yuv420p', '-movflags', '+faststart',
                 str(self.path)], stdin=subprocess.PIPE)
        data = frame.tobytes()
        for _ in range(repeat):
            self.process.stdin.write(data)
        self.frames += repeat

    def close(self):
        if self.process is None:
            return
        self.process.stdin.close()
        if self.process.wait() != 0:
            raise RuntimeError('Video encoding failed')

    def kill(self):
        if self.process is not None and self.process.poll() is None:
            self.process.kill()
            self.process.wait()
