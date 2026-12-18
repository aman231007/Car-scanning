"""Where a vehicle touches the road.

The bounding box is a poor ruler: its ends are bumpers, mirrors and shadow,
and the box "breathes" from frame to frame. The tyres are fixed points of the
car that really sit on the road. With a segmentation model they are the two
places where a straight line laid under the mask outline touches it (the
longest edge of the outline's lower hull): front and rear tyre for a car
passing sideways, left and right tyre for a car coming straight at the
camera. This also holds when the car stands at a slant in the picture (wide
angle lens, road at an angle), where simply "the lowest place in each half"
picks the sill instead of the front tyre. Their middle is the ground point;
both are converted to metres before averaging, so perspective and lens
distortion do not pull the middle towards one end.

Without a mask (detection-only models, e.g. the live default yolo11n) the two
bottom corners of the box are used instead.
"""
import cv2
import numpy as np


def outline_box(box, polygon):
    """Bounding box of the vehicle's mask outline, or the detection box without a mask.

    At low frame rates the tracker sometimes pairs a vehicle with a box that
    covers only part of it (a lagging or second, smaller detection), while
    the segmentation mask still shows the whole vehicle. The tyres are found
    in the mask, and the mask must not be cut by a too narrow box.
    """
    if polygon is None or len(polygon) < 3:
        return box
    return np.array([*polygon.min(axis=0), *polygon.max(axis=0)], np.float64)


def contact_points(box, polygon=None, tolerance=3):
    """Two road-contact points (image pixels) for one vehicle, left one first."""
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
    hull = support_points(columns[filled], bottom[filled], tolerance)
    if hull is not None:
        return hull + [left, top]
    # no clear tyre line (very small or odd mask): lowest place in each half
    middle = width // 2
    points = []
    for part in (slice(0, middle), slice(middle, width)):
        rows = bottom[part]
        if rows.max() < 0:
            return corners
        lowest = rows >= rows.max() - tolerance
        points.append((columns[part][lowest].mean() + left, rows.max() + top))
    return np.array(points, np.float64)


def support_points(xs, ys, tolerance=3, min_span=0.3):
    """The two places a vehicle stands on: ends of the longest edge of the lower hull of its outline.

    A car rests on its tyres, so a straight line under the mask touches it at
    the front and rear tyre and nowhere in between (sills and bumpers are
    higher). Unlike "lowest point per half" this still works when the car is
    tilted in the picture (wide-angle lens, road at an angle), where the sill
    in the middle can be lower than the front tyre.
    Returns None if the longest edge spans less than `min_span` of the outline.
    """
    xs = np.asarray(xs, np.float64)
    ys = np.asarray(ys, np.float64)
    if len(xs) < 8:
        return None
    chain = []
    for point in zip(xs, ys):
        # image y grows downwards: keep the chain below (larger y than) every point
        while len(chain) >= 2:
            (x1, y1), (x2, y2) = chain[-2], chain[-1]
            if (x2 - x1) * (point[1] - y1) - (y2 - y1) * (point[0] - x1) >= 0:
                chain.pop()
            else:
                break
        chain.append(point)
    if len(chain) < 2:
        return None
    chain = np.array(chain)
    spans = np.diff(chain[:, 0])
    best = int(np.argmax(spans))
    (x1, y1), (x2, y2) = chain[best], chain[best + 1]
    if x2 - x1 < min_span * (xs[-1] - xs[0] + 1):
        return None
    # a tyre touches the line over a few columns: centre of the columns close to it, per end
    line = y1 + (y2 - y1) * (xs - x1) / (x2 - x1)
    close = ys >= line - tolerance
    reach = 0.15 * (x2 - x1)
    points = []
    for end in (x1, x2):
        near = close & (np.abs(xs - end) <= reach)
        x = xs[near].mean() if near.any() else end
        points.append((x, y1 + (y2 - y1) * (x - x1) / (x2 - x1)))
    return np.array(points, np.float64)
