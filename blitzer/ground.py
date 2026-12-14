"""Where a vehicle touches the road.

The bounding box is a poor ruler: its ends are bumpers, mirrors and shadow,
and the box "breathes" from frame to frame. The tyres are fixed points of the
car that really sit on the road. With a segmentation model the lower outline
of the mask shows them as the two lowest places, one in each half of the car:
front and rear tyre for a car passing sideways, left and right tyre for a car
coming straight at the camera. Their middle is the ground point; both are
converted to metres before averaging, so perspective and lens distortion do
not pull the middle towards one end.

Without a mask (detection-only models, e.g. the live default yolo11n) the two
bottom corners of the box are used instead.
"""
import cv2
import numpy as np


def contact_points(box, polygon=None, tolerance=3):
    """Two road-contact points (image pixels) for one vehicle: left half, right half."""
    x1, y1, x2, y2 = (float(v) for v in box)
    corners = np.array([[x1, y2], [x2, y2]])
    if polygon is None or len(polygon) < 3:
        return corners
    left, top = int(np.floor(x1)), int(np.floor(y1))
    width, height = int(np.ceil(x2)) - left + 1, int(np.ceil(y2)) - top + 1
    if width < 8 or height < 4:
        return corners
    mask = np.zeros((height, width), np.uint8)
    cv2.fillPoly(mask, [np.round(np.asarray(polygon) - [left, top]).astype(np.int32)], 1)
    filled = mask.any(axis=0)
    if filled.sum() < 8:
        return corners
    # lowest mask row per column (-1 where the column is empty)
    bottom = np.where(filled, height - 1 - np.argmax(mask[::-1], axis=0), -1)
    columns = np.arange(width)
    middle = width // 2
    points = []
    for part in (slice(0, middle), slice(middle, width)):
        rows = bottom[part]
        if rows.max() < 0:
            return corners
        lowest = rows >= rows.max() - tolerance
        points.append((columns[part][lowest].mean() + left, rows.max() + top))
    return np.array(points, np.float64)
