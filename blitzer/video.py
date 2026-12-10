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

    def read(self):
        if self.first is not None:
            frame, self.first = (self.first, None)
            return (True, frame)
        if self.cap is not None:
            return self.cap.read()
        frame = self._next_frame()
        return (frame is not None, frame)

    def release(self):
        if self.cap is not None:
            self.cap.release()
        if self.frames is not None:
            self.frames.close()
