"""Speed per tracked vehicle.

- Ground point per vehicle = middle of its two tyre contact points, in metres
  (main.ground_speeds, blitzer/ground.py).
- Live value: history per vehicle over the last `window` seconds; speed is
  the slope of a straight-line fit of x and y against time, median-smoothed.
- Pass value: the same fit over every point of the whole pass, after
  dropping outliers. For a car at constant speed this is the most precise
  number; for a car that is still accelerating the last live value is closer
  to its final speed.
- Time comes from the video's own timestamps for files (never processing time).
- Points farther than `max_distance` metres are ignored: there one pixel is
  metres of road, so parked cars far away would get absurd speeds.
- Nothing is reported before `min_samples` points, or (at low frame
  rates) before 4 points spanning 0.3 of the window; below `standing` km/h a
  vehicle counts as standing (0 km/h). A fast car crossing a low frame rate
  picture can get its pass value from just 3 points (no live value yet).
- Vehicles cut off by the picture border add points to the pass value while
  both tyres are still visible (tyre distance check in pass_speed).
- The tracker sometimes gives one vehicle a new id (after a short gap or a
  partial detection). A new id that starts where a vehicle seen within
  `merge_time` seconds would now be (within `merge_distance` metres) continues
  that vehicle.
"""
from collections import deque

import numpy as np


def pass_speed(points, max_points=600, full_share=0.8, tyre_tolerance=0.15):
    """km/h from a straight-line fit over a whole pass, robust to a few bad points.

    points: (t, x, y, aspect[, tyre distance, fully visible]). A vehicle that
    is still entering the picture or partly hidden shows a narrower box (lower
    width/height) than the same vehicle fully visible, and its ground point is
    off; such points are left out (aspect below `full_share` of the vehicle's
    typical full aspect).

    Points of a vehicle cut off by the picture border (fully visible = 0) are
    only used while both tyres are still in the picture: their distance in
    metres must match the vehicle's own tyre distance (median over its fully
    visible frames) within `tyre_tolerance`. A car crossing the picture is
    often fully visible in only 2 or 3 frames; this adds the frames in which
    just a bumper is cut off and makes the pass about twice as long.
    """
    data = np.asarray(points, np.float64)[-max_points:]
    if data.shape[1] > 5:
        full = data[:, 5] > 0
        if full.sum() >= 4:
            full &= data[:, 3] >= full_share * np.percentile(data[full, 3], 90)
        if full.sum() >= 2:
            reference = np.median(data[full, 4])
            data = data[full | (np.abs(data[:, 4] - reference) <= tyre_tolerance * reference)]
        else:
            data = data[full]
    elif data.shape[1] > 3 and len(data) >= 4:
        data = data[data[:, 3] >= full_share * np.percentile(data[:, 3], 90)]
    # 3 points suffice: a car crossing a 7 fps picture is often fully visible in just 3 frames
    if len(data) < 3 or data[-1, 0] - data[0, 0] <= 0:
        return None
    times = data[:, 0] - data[0, 0]
    keep = np.ones(len(data), bool)
    for _ in range(2):
        fx = np.polyfit(times[keep], data[keep, 1], 1)
        fy = np.polyfit(times[keep], data[keep, 2], 1)
        residual = np.hypot(data[:, 1] - np.polyval(fx, times), data[:, 2] - np.polyval(fy, times))
        limit = 3 * 1.4826 * np.median(np.abs(residual[keep] - np.median(residual[keep]))) + 0.05
        new = residual <= np.median(residual[keep]) + limit
        if new.sum() < 4 or (new == keep).all():
            break
        keep = new
    return float(np.hypot(fx[0], fy[0]) * 3.6)


class SpeedEstimator:
    def __init__(self, window=1.0, min_samples=10, standing=3.0, smooth=5, forget=2.0, max_distance=30.0,
                 merge_time=0.6, merge_distance=2.5, min_travel=2.0, min_pass_only=10.0):
        self.max_distance = max_distance
        self.window = window
        self.min_samples = min_samples
        self.standing = standing
        self.forget = forget
        self.smooth = smooth
        self.merge_time = merge_time
        self.merge_distance = merge_distance
        self.min_travel = min_travel
        self.min_pass_only = min_pass_only
        self.history = {}
        self.passes = {}
        self.estimates = {}
        self.summary = {}
        self.alias = {}
        self.velocity = {}

    def _canonical(self, track_id, t, world_xy):
        if track_id in self.alias:
            return self.alias[track_id]
        if track_id in self.history:
            return track_id
        best, best_distance = None, self.merge_distance
        for other, points in self.history.items():
            last_t, last_x, last_y = points[-1]
            if not 0 < t - last_t <= self.merge_time:
                continue
            vx, vy = self.velocity.get(other, (0.0, 0.0))
            dt = t - last_t
            distance = np.hypot(world_xy[0] - (last_x + vx * dt), world_xy[1] - (last_y + vy * dt))
            if distance < best_distance:
                best, best_distance = other, distance
        if best is not None:
            self.alias[track_id] = best
            return best
        return track_id

    def update(self, track_id, t, world_xy, aspect=1.0, tyres=0.0, full=True):
        """Add one ground point (metres) at time t (s); returns km/h or None.

        aspect = box width / height, used to spot partly visible vehicles.
        tyres = distance of the two tyre contact points in metres.
        full = False for a vehicle cut off by the picture border: the point
        only goes into the pass value, and only if its tyre distance shows
        that both tyres are still visible (see pass_speed).
        """
        if not 0 <= world_xy[1] <= self.max_distance:
            return self.current(track_id)
        track_id = self._canonical(track_id, t, world_xy)
        if not full:
            if track_id not in self.passes:
                return self.current(track_id)
            self.passes[track_id].append((t, float(world_xy[0]), float(world_xy[1]), float(aspect), float(tyres), 0.0))
            return self._pass_only(track_id, t, world_xy)
        points = self.history.setdefault(track_id, deque())
        if points and points[-1][0] == t:
            return self.current(track_id)
        points.append((t, float(world_xy[0]), float(world_xy[1])))
        self.passes.setdefault(track_id, []).append((*points[-1], float(aspect), float(tyres), 1.0))
        while points and t - points[0][0] > self.window:
            points.popleft()
        span = points[-1][0] - points[0][0]
        # short passes (cross traffic at low frame rates) need at least 4 points over 0.3 of the window
        if len(points) < self.min_samples and (len(points) < 4 or span < self.window * 0.3):
            # too few points for a live value; the pass value may already work (see pass_speed)
            return self._pass_only(track_id, t, world_xy)
        data = np.array(points)
        times = data[:, 0] - data[0, 0]
        vx = np.polyfit(times, data[:, 1], 1)[0]
        vy = np.polyfit(times, data[:, 2], 1)[0]
        self.velocity[track_id] = (vx, vy)
        kmh = float(np.hypot(vx, vy) * 3.6)
        recent = self.estimates.setdefault(track_id, deque(maxlen=self.smooth))
        recent.append(kmh)
        value = float(np.median(recent))
        if value < self.standing:
            value = 0.0
        entry = self.summary.setdefault(track_id, dict(first=t, max=0.0))
        whole = pass_speed(self.passes[track_id])
        entry.update(last=value, last_time=t, max=max(entry['max'], value), distance=float(data[-1, 2]),
                     pass_kmh=whole if whole is not None and whole >= self.standing else 0.0)
        return value

    def _pass_only(self, track_id, t, world_xy):
        """Update only the pass value (no live estimate yet); a vehicle with a pass value gets an entry."""
        whole = pass_speed(self.passes[track_id])
        entry = self.summary.get(track_id)
        # a parked car that only wobbles (partly hidden by a passing one) must not get a value from 3 points:
        # the vehicle has to have really moved between the start and the end of its pass
        points = np.array([p[1:3] for p in self.passes[track_id]])
        ends = min(3, len(points) // 2) or 1
        travel = np.hypot(*(np.median(points[-ends:], axis=0) - np.median(points[:ends], axis=0)))
        # only fast crossings need this shortcut; a slow car stays long enough in the picture for a live value
        if whole is not None and whole >= self.min_pass_only and travel >= self.min_travel:
            if entry is None:
                entry = self.summary[track_id] = dict(first=self.passes[track_id][0][0], max=whole, last=whole)
            entry.update(pass_kmh=whole, last_time=t, distance=float(world_xy[1]))
        return self.current(track_id)

    def current(self, track_id):
        entry = self.summary.get(self.alias.get(track_id, track_id))
        return None if entry is None else entry['last']

    def canonical(self, track_id):
        return self.alias.get(track_id, track_id)

    def prune(self, t):
        """Forget tracks not seen for `forget` seconds (their summary stays)."""
        for track_id in [k for k, v in self.history.items() if t - v[-1][0] > self.forget]:
            del self.history[track_id]
            self.estimates.pop(track_id, None)
            self.passes.pop(track_id, None)
            self.velocity.pop(track_id, None)
        for alias in [k for k, v in self.alias.items() if v not in self.history]:
            del self.alias[alias]
