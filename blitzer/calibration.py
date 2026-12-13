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
"""
import json
from pathlib import Path

import cv2
import numpy as np


class Calibration:
    def __init__(self, image_to_world, image_width, meta=None):
        self.matrix = np.asarray(image_to_world, dtype=np.float64)
        self.image_width = int(image_width)
        self.meta = meta or {}

    @classmethod
    def from_points(cls, image_points, world_points, image_width, **meta):
        image_points = np.asarray(image_points, np.float64)
        world_points = np.asarray(world_points, np.float64)
        if len(image_points) < 4 or len(image_points) != len(world_points):
            raise ValueError('Need at least 4 matching image and world points')
        matrix, _ = cv2.findHomography(image_points, world_points)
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
        if width == self.image_width:
            return self
        k = self.image_width / width
        scale = np.diag([k, k, 1.0])
        return Calibration(self.matrix @ scale, width, self.meta)

    def to_world(self, points):
        """Nx2 image points -> Nx2 road points in metres."""
        pts = np.asarray(points, np.float64).reshape(-1, 1, 2)
        return cv2.perspectiveTransform(pts, self.matrix).reshape(-1, 2)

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
