"""Pixel-to-metre calibration of the road plane.

A calibration is a homography that maps image pixels (at a known processing
width) to a top-down road coordinate system in metres: x to the right, y
along the road away from the camera. Two ways to build one:

- from_points: 4 or more road points whose real positions you measured, for
  example the corners of a lane marking (calibrate.py --points).
- from_camera: pinhole model from focal length, camera height and horizon row
  (calibrate.py --camera). Handy when nothing on the road was measured.

Saved as JSON; load() rescales automatically when main.py runs at another
--width than the calibration was made at.

Wide-angle and CCTV lenses bend straight lines (barrel distortion). A pure
homography cannot model that, so speeds drift towards the image edges. An
optional one-parameter division model removes it before the homography:

    p_undistorted = c + (p - c) / (1 + lens_k * r^2),  r = |p - c| / (width / 2)

with c the image centre. lens_k is negative for barrel distortion (about
-0.3 to -0.6 for fisheye-like security cameras, 0 for phones).
"""
import json
from pathlib import Path

import cv2
import numpy as np


class Calibration:
    def __init__(self, image_to_world, image_width, meta=None, scale=1.0):
        self.matrix = np.asarray(image_to_world, dtype=np.float64)
        self.image_width = int(image_width)
        self.meta = meta or {}
        # frames at another width: multiply points by scale to get calibration pixels
        self.scale = scale
        self.lens_k = float(self.meta.get('lens_k', 0.0))
        if self.lens_k and not self.meta.get('image_height'):
            raise ValueError('lens_k needs image_height in the calibration')

    @staticmethod
    def undistort(points, lens_k, width, height):
        """Division-model lens correction in pixels of a width x height image."""
        points = np.asarray(points, np.float64).reshape(-1, 2)
        if not lens_k:
            return points
        centre = np.array([width / 2, height / 2])
        offset = points - centre
        r2 = (offset ** 2).sum(1, keepdims=True) / (width / 2) ** 2
        return centre + offset / (1 + lens_k * r2)

    @classmethod
    def from_points(cls, image_points, world_points, image_width, lens_k=0.0, image_height=None, **meta):
        image_points = np.asarray(image_points, np.float64)
        world_points = np.asarray(world_points, np.float64)
        if len(image_points) < 4 or len(image_points) != len(world_points):
            raise ValueError('Need at least 4 matching image and world points')
        if lens_k:
            if not image_height:
                raise ValueError('lens_k needs image_height')
            meta.update(lens_k=float(lens_k))
        if image_height:
            meta.update(image_height=int(image_height))
        corrected = cls.undistort(image_points, lens_k, image_width, image_height)
        matrix, _ = cv2.findHomography(corrected, world_points)
        if matrix is None:
            raise ValueError('Points are degenerate (three on one line?)')
        meta.update(method='points', image_points=image_points.tolist(), world_points=world_points.tolist())
        return cls(matrix, image_width, meta)

    @classmethod
    def from_camera(cls, focal_px, camera_height_m, horizon_y, image_width, image_height, **meta):
        """Flat road, no roll, camera looking along the road.

        focal_px and horizon_y are measured at image_width. The horizon row is
        where the road plane meets infinity; above the image centre means the
        camera looks slightly down.
        """
        cx, cy = image_width / 2, image_height / 2
        pitch = np.arctan2(cy - horizon_y, focal_px)
        c, s = np.cos(pitch), np.sin(pitch)
        world = np.array([[-3, 4], [3, 4], [-3, 40], [3, 40]], np.float64)
        image = []
        for x, y in world:
            yc = camera_height_m * c - y * s
            zc = camera_height_m * s + y * c
            image.append([cx + focal_px * x / zc, cy + focal_px * yc / zc])
        meta.update(method='camera', focal_px=focal_px, camera_height_m=camera_height_m,
                    horizon_y=horizon_y, image_height=image_height)
        matrix, _ = cv2.findHomography(np.array(image), world)
        return cls(matrix, image_width, meta)

    def scaled_to(self, width):
        """Same calibration for frames resized to another width."""
        if width * self.scale == self.image_width:
            return self
        return Calibration(self.matrix, self.image_width, self.meta, scale=self.image_width / width)

    def to_world(self, points):
        """Nx2 image points (at the current frame width) -> Nx2 road points in metres."""
        pts = np.asarray(points, np.float64).reshape(-1, 2) * self.scale
        pts = self.undistort(pts, self.lens_k, self.image_width, self.meta.get('image_height'))
        return cv2.perspectiveTransform(pts.reshape(-1, 1, 2), self.matrix).reshape(-1, 2)

    def to_image(self, points):
        """Inverse of to_world: Nx2 road points in metres -> image points at the current frame width."""
        pts = cv2.perspectiveTransform(np.asarray(points, np.float64).reshape(-1, 1, 2), np.linalg.inv(self.matrix)).reshape(-1, 2)
        if self.lens_k:
            # invert the division model r_u = r_d / (1 + k r_d^2) by bisection on the radius
            half = self.image_width / 2
            centre = np.array([half, self.meta['image_height'] / 2])
            offset = pts - centre
            r_u = np.hypot(*offset.T) / half
            low = np.zeros_like(r_u)
            high = r_u.copy() if self.lens_k < 0 else np.full_like(r_u, 1 / np.sqrt(self.lens_k) - 1e-9)
            if self.lens_k < 0:
                high = np.minimum(high, 1 / np.sqrt(-self.lens_k) - 1e-9)
            for _ in range(50):
                mid = (low + high) / 2
                below = mid / (1 + self.lens_k * mid ** 2) < r_u
                low, high = np.where(below, mid, low), np.where(below, high, mid)
            ratio = np.divide(low, r_u, out=np.ones_like(r_u), where=r_u > 0)
            pts = centre + offset * ratio[:, None]
        return pts / self.scale

    def lens_reliable(self, points, radius=0.9):
        """False if a point lies so far out that the one-parameter lens model is unreliable there.

        radius is relative to half the image width (1.0 = left/right edge).
        """
        if not self.lens_k:
            return True
        pts = np.asarray(points, np.float64).reshape(-1, 2) * self.scale
        centre = np.array([self.image_width / 2, self.meta['image_height'] / 2])
        r = np.hypot(*(pts - centre).T) / (self.image_width / 2)
        return bool((r <= radius).all())

    def save(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = dict(image_width=self.image_width, image_to_world=self.matrix.tolist(), **self.meta)
        path.write_text(json.dumps(data, indent=2), encoding='utf-8')

    @classmethod
    def load(cls, path):
        data = json.loads(Path(path).read_text(encoding='utf-8'))
        matrix = data.pop('image_to_world')
        width = data.pop('image_width')
        return cls(matrix, width, data)
