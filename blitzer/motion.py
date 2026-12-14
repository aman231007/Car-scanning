"""Decide per track whether a vehicle is moving or standing.

Parked cars are tracked like every other vehicle but should get no outline and
no km/h. Their measured position is never perfectly still: the hand-held camera
shakes and far away one pixel is metres of road, so the speed estimator can
report a few km/h for a parked car. Motion is therefore judged in the image,
relative to the scene, and independently of the calibration:

- The camera shift between frames is measured with phase correlation on a small
  grey image (about 1 ms) and subtracted from every box.
- Per track the box's bottom centre and height are kept for `window` seconds.
  Movement = shift of the bottom centre and change of size, both relative to
  the box height (so near and far cars are judged alike), per second.
- Hysteresis: a track becomes moving above `start` and only falls back to
  standing after staying below `stop` for `hold` seconds. Until a track has
  `window` seconds of history it counts as standing, unless it already moves
  clearly (twice `start`) over at least `early` seconds: a car crossing the
  picture is often visible for barely a second and must be measured at once.
- A box partly hidden behind a nearer vehicle changes shape without moving.
  While that lasts the track keeps its state and its history starts over.
"""
from collections import deque

import cv2
import numpy as np


class MotionGate:
    def __init__(self, window=1.0, start=0.25, stop=0.10, hold=1.0, work_width=480, forget=2.0, early=0.3):
        self.window = window
        self.early = early
        self.start = start
        self.stop = stop
        self.hold = hold
        self.work_width = work_width
        self.forget = forget
        self.previous = None
        self.window_fn = None
        self.camera = np.zeros(2)
        self.tracks = {}
        self.moving = {}
        self.still_since = {}

    def camera_shift(self, frame):
        """Accumulated camera movement in frame pixels since the first frame."""
        scale = self.work_width / frame.shape[1]
        small = cv2.resize(frame, (self.work_width, round(frame.shape[0] * scale)), interpolation=cv2.INTER_AREA)
        gray = np.float32(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY))
        if self.window_fn is None or self.window_fn.shape != gray.shape:
            self.window_fn = cv2.createHanningWindow(gray.shape[::-1], cv2.CV_32F)
            self.previous = None
        if self.previous is not None:
            (dx, dy), response = cv2.phaseCorrelate(self.previous, gray, self.window_fn)
            if response > 0.05:
                self.camera += np.array([dx, dy]) / scale
        self.previous = gray
        return self.camera

    def update(self, frame, t, ids, boxes):
        """Feed one frame; returns {track id: True if moving}."""
        shift = self.camera_shift(frame)
        boxes = np.asarray(boxes, np.float64).reshape(-1, 4)
        hidden = occluded(boxes)
        for identity, (x1, y1, x2, y2), covered in zip(ids, boxes, hidden):
            points = self.tracks.setdefault(identity, deque())
            if covered:
                points.clear()
                self.moving.setdefault(identity, False)
                continue
            points.append((t, (x1 + x2) / 2 - shift[0], y2 - shift[1], max(y2 - y1, 1.0)))
            while t - points[0][0] > self.window:
                points.popleft()
            self.moving[identity] = self._decide(identity, t, points)
        for identity in [k for k, v in self.tracks.items() if v and t - v[-1][0] > self.forget]:
            del self.tracks[identity]
            self.moving.pop(identity, None)
            self.still_since.pop(identity, None)
        return {identity: self.moving[identity] for identity in ids}

    def _decide(self, identity, t, points):
        span = points[-1][0] - points[0][0]
        if span < self.early or len(points) < 3:
            return self.moving.get(identity, False)
        data = np.array(points)
        third = max(1, len(data) // 3)
        early, late = np.median(data[:third], axis=0), np.median(data[-third:], axis=0)
        size = (early[3] + late[3]) / 2
        shift = np.hypot(late[1] - early[1], late[2] - early[2]) / size
        growth = abs(np.log(late[3] / early[3]))
        # the medians are about two thirds of the window apart
        score = max(shift, growth) / (span * 2 / 3)
        if span < self.window * 0.8 or len(points) < 4:
            if score >= 2 * self.start:
                return True
            return self.moving.get(identity, False)
        if score >= self.start:
            self.still_since.pop(identity, None)
            return True
        if not self.moving.get(identity, False):
            return False
        if score < self.stop:
            since = self.still_since.setdefault(identity, t)
            if t - since >= self.hold:
                del self.still_since[identity]
                return False
        else:
            self.still_since.pop(identity, None)
        return True


def occluded(boxes, overlap=0.1):
    """True for boxes covered by more than `overlap` of their area by a nearer box.

    Nearer = lower bottom edge in the image (the camera looks down the road).
    """
    if len(boxes) < 2:
        return np.zeros(len(boxes), bool)
    lt = np.maximum(boxes[:, None, :2], boxes[None, :, :2])
    rb = np.minimum(boxes[:, None, 2:], boxes[None, :, 2:])
    inter = np.prod(np.clip(rb - lt, 0, None), axis=2)
    area = np.prod(boxes[:, 2:] - boxes[:, :2], axis=1)
    nearer = boxes[None, :, 3] > boxes[:, None, 3]
    return ((inter > overlap * area[:, None]) & nearer).any(axis=1)
