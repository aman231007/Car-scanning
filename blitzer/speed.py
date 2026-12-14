"""Speed per tracked vehicle.

- Ground point per vehicle = middle of the box's two bottom corners, each
  mapped to metres with the calibration (main.ground_speeds).
- History per track id over the last `window` seconds; speed is the slope of
  a straight-line fit of x and y against time, median-smoothed.
- Time comes from frame number / fps for files (never processing time).
- Points farther than `max_distance` metres are ignored: there one pixel is
  metres of road, so parked cars far away would get absurd speeds.
- Nothing is reported before `min_samples` points, or (at low frame
  rates) before 4 points spanning 0.3 of the window; below `standing` km/h a
  vehicle counts as standing (0 km/h).
"""
from collections import deque

import numpy as np


class SpeedEstimator:
    def __init__(self, window=1.0, min_samples=10, standing=3.0, smooth=5, forget=2.0, max_distance=30.0):
        self.max_distance = max_distance
        self.window = window
        self.min_samples = min_samples
        self.standing = standing
        self.forget = forget
        self.smooth = smooth
        self.history = {}
        self.estimates = {}
        self.summary = {}

    def update(self, track_id, t, world_xy):
        """Add one ground point (metres) at time t (s); returns km/h or None."""
        if not 0 <= world_xy[1] <= self.max_distance:
            return self.current(track_id)
        points = self.history.setdefault(track_id, deque())
        points.append((t, float(world_xy[0]), float(world_xy[1])))
        while points and t - points[0][0] > self.window:
            points.popleft()
        span = points[-1][0] - points[0][0]
        # short passes (cross traffic at low frame rates) need at least 4 points over 0.3 of the window
        if len(points) < self.min_samples and (len(points) < 4 or span < self.window * 0.3):
            return None
        data = np.array(points)
        times = data[:, 0] - data[0, 0]
        vx = np.polyfit(times, data[:, 1], 1)[0]
        vy = np.polyfit(times, data[:, 2], 1)[0]
        kmh = float(np.hypot(vx, vy) * 3.6)
        recent = self.estimates.setdefault(track_id, deque(maxlen=self.smooth))
        recent.append(kmh)
        value = float(np.median(recent))
        if value < self.standing:
            value = 0.0
        entry = self.summary.setdefault(track_id, dict(first=t, max=0.0, values=[]))
        entry['values'].append(value)
        entry.update(median=float(np.median(entry['values'])), last=value, last_time=t, max=max(entry['max'], value), distance=float(data[-1, 2]))
        return value

    def current(self, track_id):
        entry = self.summary.get(track_id)
        return None if entry is None else entry['last']

    def prune(self, t):
        """Forget tracks not seen for `forget` seconds."""
        for track_id in [k for k, v in self.history.items() if t - v[-1][0] > self.forget]:
            del self.history[track_id]
            self.estimates.pop(track_id, None)
