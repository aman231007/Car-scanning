"""Drawing on frames: segmentation masks, outlines, labels and the title box.

With speeds (track id -> km/h) the label shows the measured speed; speed-dependent
colors follow in Phase 4.
"""
import cv2
import numpy as np

COLORS = [(255, 190, 40), (70, 235, 100), (190, 65, 255), (40, 195, 255), (255, 100, 160), (220, 240, 45)]


def render(frame, result, offset=(0, 0), speeds=None, moving=None):
    """Draw detections; offset = (x, y) of the detection crop in the frame.

    With `moving` (track id -> bool) only moving vehicles are drawn; standing
    ones stay tracked but get no outline.
    """
    out = frame.copy()
    if result is None:
        return out
    x_offset, y_offset = offset
    boxes = result.boxes
    polygons = result.masks.xy if result.masks is not None else []
    for i, box in enumerate(boxes):
        identity = int(box.id.item()) if box.id is not None else i + 1
        if moving is not None and not moving.get(identity, False):
            continue
        color = COLORS[(identity - 1) % len(COLORS)]
        if i < len(polygons):
            poly = np.rint(polygons[i] + [x_offset, y_offset]).astype(np.int32)
            if len(poly) < 3:
                continue
            mask = np.zeros(frame.shape[:2], np.uint8)
            cv2.fillPoly(mask, [poly], 255)
            selected = mask > 0
            out[selected] = (out[selected] * 0.58 + np.array(color) * 0.42).astype(np.uint8)
            cv2.polylines(out, [poly], True, color, 2, cv2.LINE_AA)
        x1, y1, x2, y2 = np.rint(box.xyxy[0].cpu().numpy() + [x_offset, y_offset] * 2).astype(int)
        if not len(polygons):
            cv2.rectangle(out, (x1, y1), (x2, y2), color, 2, cv2.LINE_AA)
        label = f'{result.names[int(box.cls.item())]} {box.conf.item():.0%}'
        if box.id is not None:
            label = f'#{identity} ' + label
        cv2.putText(out, label, (max(0, x1), max(18, y1 - 8)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.48, color, 1, cv2.LINE_AA)
        if box.id is not None and speeds and speeds.get(identity):
            speed_tag(out, f'{speeds[identity]:.0f} km/h', x1, y1 - 30, color)
    return out


def speed_tag(out, text, x, bottom, color):
    """Large km/h tag above a vehicle, sized to the frame width."""
    scale = out.shape[1] / 1080
    font, size, thick = cv2.FONT_HERSHEY_SIMPLEX, 1.1 * scale, max(2, round(2.5 * scale))
    (w, h), base = cv2.getTextSize(text, font, size, thick)
    pad = round(8 * scale)
    x = int(min(max(0, x), out.shape[1] - w - 2 * pad))
    top = int(max(0, bottom - h - base - 2 * pad))
    cv2.rectangle(out, (x, top), (x + w + 2 * pad, top + h + base + 2 * pad), (20, 20, 20), -1)
    cv2.rectangle(out, (x, top), (x + w + 2 * pad, top + h + base + 2 * pad), color, max(2, thick // 2))
    cv2.putText(out, text, (x + pad, top + pad + h), font, size, (255, 255, 255), thick, cv2.LINE_AA)


def draw_zone(out, zone):
    """Thin outline of the detection zone (only drawn when it is not the full frame)."""
    x1, y1, x2, y2 = zone
    if (x1, y1, x2, y2) != (0, 0, out.shape[1], out.shape[0]):
        cv2.rectangle(out, (x1, y1), (x2 - 1, y2 - 1), (200, 200, 200), 1, cv2.LINE_AA)
    return out


def draw_live_status(out, fps, latency_ms, dropped, source_fps):
    """Processing rate and delay; green at >= 20 FPS, otherwise orange/red."""
    color = (90, 220, 90) if fps >= 20 else (40, 170, 255) if fps >= 10 else (60, 60, 255)
    lines = [f'LIVE  {fps:4.1f} FPS  (Quelle {source_fps:.0f})', f'Verzoegerung {latency_ms:4.0f} ms  verworfen {dropped:3.0f} %']
    cv2.rectangle(out, (12, 12), (min(out.shape[1] - 12, 460), 92), (23, 23, 23), -1)
    for row, text in enumerate(lines):
        cv2.putText(out, text, (24, 44 + row * 32), cv2.FONT_HERSHEY_SIMPLEX, 0.62, color if row == 0 else (240, 240, 240), 2, cv2.LINE_AA)
    return out


def draw_title(out, text='Vehicle segmentation'):
    """Dark box with a title in the top-left corner (hidden with --clean)."""
    cv2.rectangle(out, (12, 12), (min(out.shape[1] - 12, 460), 65), (23, 23, 23), -1)
    cv2.putText(out, text, (24, 46), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (240, 240, 240), 2, cv2.LINE_AA)
    return out


POINT_FONT = cv2.FONT_HERSHEY_SIMPLEX


def _text(out, text, org, color, scale=0.5, thick=1):
    """Small label with a dark outline so it stays readable on any background."""
    x, y = int(org[0]), int(org[1])
    # outline by shifted copies: with OpenCV 5 a thicker stroke also widens the letter spacing
    for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2), (-1, -1), (1, 1), (-1, 1), (1, -1)):
        cv2.putText(out, text, (x + dx, y + dy), POINT_FONT, scale, (15, 15, 15), thick, cv2.LINE_AA)
    cv2.putText(out, text, (x, y), POINT_FONT, scale, color, thick, cv2.LINE_AA)


def calibration_outline(calib):
    """World corners (m) of the area the calibration was made from."""
    meta = calib.meta
    if meta.get('world_points'):
        return np.asarray(meta['world_points'], np.float64)
    # camera model: road strip 3 m left/right of the camera axis, 4 .. 40 m ahead
    return np.array([[-3, 4], [3, 4], [3, 40], [-3, 40]], np.float64)


def _segment(calib, a, b, steps=24):
    """A straight road line as image polyline (curves slightly with lens distortion)."""
    world = np.linspace(a, b, steps)
    return np.rint(calib.to_image(world)).astype(np.int32)


def draw_calibration(out, calib):
    """Road area of the calibration with a 1 m grid and the corner coordinates in metres.

    This is the flat plane on which every tyre point is converted to metres.
    """
    scale = out.shape[1] / 1920
    corners = calibration_outline(calib)
    lo, hi = corners.min(0), corners.max(0)
    grid = out.copy()
    step = 1.0 if (hi - lo).max() <= 12 else 2.0
    for x in np.arange(np.ceil(lo[0]), hi[0] + 1e-6, step):
        cv2.polylines(grid, [_segment(calib, (x, lo[1]), (x, hi[1]))], False, (0, 200, 255), 1, cv2.LINE_AA)
    for y in np.arange(np.ceil(lo[1]), hi[1] + 1e-6, step):
        cv2.polylines(grid, [_segment(calib, (lo[0], y), (hi[0], y))], False, (0, 200, 255), 1, cv2.LINE_AA)
    cv2.addWeighted(grid, 0.45, out, 0.55, 0, out)
    for a, b in zip(corners, np.roll(corners, -1, axis=0)):
        cv2.polylines(out, [_segment(calib, a, b)], False, (0, 200, 255), max(2, round(2 * scale)), cv2.LINE_AA)
    for world, pixel in zip(corners, calib.to_image(corners)):
        if 0 <= pixel[0] < out.shape[1] and 0 <= pixel[1] < out.shape[0]:
            cv2.circle(out, tuple(np.rint(pixel).astype(int)), max(4, round(6 * scale)), (0, 200, 255), -1, cv2.LINE_AA)
            _text(out, f'({world[0]:.1f} | {world[1]:.1f} m)', pixel + [8, -8], (0, 220, 255), 0.75 * max(scale, 0.7))
    label = f'Kalibrier-Flaeche, Gitter {step:.0f} m'
    _text(out, label, (14, out.shape[0] - 18), (0, 220, 255), 0.8 * max(scale, 0.7), 2)
    return out


def draw_points(out, notes, trails, t, estimator, moving=None, window=1.0, keep=2.5):
    """What the speed calculation uses, per vehicle and frame.

    yellow rings  = the two tyre contact points (lowest mask points, left and right half)
    red dot       = ground point = middle of both, converted to metres (label = road x | y)
    red trail     = ground points of the last seconds; the bright part is the last
                    `window` seconds, over which the speed line is fitted
    grey ring     = vehicle seen but not measured in this frame, with the reason
    """
    scale = max(out.shape[1] / 1920, 0.7) * 1.4
    radius = max(5, round(7 * scale))
    for note in notes:
        identity = note['id']
        if moving is not None and not moving.get(identity, False):
            continue
        contacts = np.asarray(note['contacts'], np.float64)
        if note.get('skipped'):
            for p in contacts:
                cv2.circle(out, tuple(np.rint(p).astype(int)), radius, (170, 170, 170), 2, cv2.LINE_AA)
            centre = contacts.mean(0)
            _text(out, f'nicht gemessen: {note["skipped"]}', centre + [-60, 28 * scale], (200, 200, 200), 0.5 * scale)
            continue
        a, b = np.rint(contacts).astype(int)
        cv2.line(out, tuple(a), tuple(b), (0, 230, 255), 1, cv2.LINE_AA)
        for p in (a, b):
            cv2.circle(out, tuple(p), radius, (0, 230, 255), 2, cv2.LINE_AA)
        centre = contacts.mean(0)
        world = note['world']
        key = estimator.canonical(identity)
        trails.setdefault(key, []).append((t, centre, np.asarray(world, np.float64)))
        cv2.circle(out, tuple(np.rint(centre).astype(int)), radius, (40, 40, 255), -1, cv2.LINE_AA)
        _text(out, f'Boden ({world[0]:.1f} | {world[1]:.1f} m)', centre + [radius + 4, 30 * scale], (120, 120, 255), 0.55 * scale)
    for key in list(trails):
        trail = [entry for entry in trails[key] if t - entry[0] <= keep]
        if not trail:
            del trails[key]
            continue
        trails[key] = trail
        if trail[-1][0] != t:
            continue
        for (t0, p0, _), (t1, p1, _) in zip(trail, trail[1:]):
            recent = t - t1 <= window
            color = (40, 40, 255) if recent else (90, 90, 160)
            cv2.line(out, tuple(np.rint(p0).astype(int)), tuple(np.rint(p1).astype(int)), color, 2 if recent else 1, cv2.LINE_AA)
            cv2.circle(out, tuple(np.rint(p1).astype(int)), 2 if recent else 1, color, -1, cv2.LINE_AA)
        inside = [entry for entry in trail if t - entry[0] <= window]
        if len(inside) >= 4:
            times = np.array([entry[0] for entry in inside])
            span = times[-1] - times[0]
            if span > 0.2:
                # same idea as the speed estimate: a straight line through the ground points of the window
                world = np.array([entry[2] for entry in inside])
                vx, vy = (np.polyfit(times - times[-1], world[:, k], 1)[0] for k in (0, 1))
                start = inside[0][1]
                cv2.circle(out, tuple(np.rint(start).astype(int)), radius, (40, 40, 255), 2, cv2.LINE_AA)
                text = f'Gerade durch {len(inside)} Punkte in {span:.1f} s: {np.hypot(vx, vy):.1f} m/s = {np.hypot(vx, vy) * 3.6:.0f} km/h'
                _text(out, text, trail[-1][1] + [radius + 4, 56 * scale], (255, 255, 255), 0.55 * scale, 1)
    return out


def road_axis(points, min_length=3.0):
    """Driving line from the ground points of moving vehicles (metres).

    Main direction by PCA; None until the trail is at least `min_length` long.
    """
    points = np.asarray(points, np.float64).reshape(-1, 2)
    if len(points) < 5:
        return None
    origin = points.mean(0)
    _, _, vt = np.linalg.svd(points - origin, full_matrices=False)
    direction = vt[0]
    normal = np.array([-direction[1], direction[0]])
    along = (points - origin) @ direction
    across = (points - origin) @ normal
    if along.max() - along.min() < min_length:
        return None
    # the driving line may curve: lateral offset as a smooth polynomial of the position along it
    degree = 2 if len(points) >= 8 else 1
    keep = np.ones(len(points), bool)
    for _ in range(2):
        coeffs = np.polyfit(along[keep], across[keep], degree)
        residual = across - np.polyval(coeffs, along)
        spread = 1.4826 * np.median(np.abs(residual[keep] - np.median(residual[keep]))) + 0.05
        if (np.abs(residual) < 3 * spread).sum() < degree + 3:
            break
        keep = np.abs(residual) < 3 * spread
    return dict(origin=origin, direction=direction, curve=coeffs, near=float(along.min()), far=float(along.max()))


def _road_line(calib, road, s0, s1, v0, v1, shake, steps=40):
    """Line on the road from (s0, v0) to (s1, v1): s along the driving line, v sideways from it -> image polyline."""
    d = road['direction']
    n = np.array([-d[1], d[0]])
    curve = road.get('curve', np.zeros(1))
    slope = np.polyder(curve) if len(curve) > 1 else np.zeros(1)
    s = np.linspace(s0, s1, steps)[:, None]
    v = np.linspace(v0, v1, steps)[:, None]
    centre = road['origin'] + s * d + np.polyval(curve, s) * n
    tangent = d + np.polyval(slope, s) * n
    tangent /= np.linalg.norm(tangent, axis=1, keepdims=True)
    side = np.stack([-tangent[:, 1], tangent[:, 0]], axis=1)
    pixels = calib.to_image(centre + v * side)
    if shake is not None:
        pixels = cv2.perspectiveTransform(pixels.reshape(-1, 1, 2), np.linalg.inv(shake)).reshape(-1, 2)
    return np.rint(pixels).astype(np.int32)


def draw_road_grid(out, calib, road, shake=None, half_width=3.0):
    """Grid lying on the road around the driving line (the red trail), not around the camera axis.

    Purely a display aid: turning the grid on the road plane changes no distance,
    so the km/h are the same.
    """
    scale = max(out.shape[1] / 1920, 0.7)
    s0, s1 = road['near'] - 1.0, road['far'] + 1.0
    step = 1.0 if s1 - s0 <= 15 else 2.0
    grid = out.copy()
    for v in np.arange(-half_width, half_width + 1e-6, 1.0):
        cv2.polylines(grid, [_road_line(calib, road, s0, s1, v, v, shake)], False, (0, 200, 255), 1, cv2.LINE_AA)
    for s in np.arange(np.ceil(s0 / step) * step, s1 + 1e-6, step):
        cv2.polylines(grid, [_road_line(calib, road, s, s, -half_width, half_width, shake)], False, (0, 200, 255), 1, cv2.LINE_AA)
    cv2.addWeighted(grid, 0.5, out, 0.5, 0, out)
    for v in (-half_width, half_width):
        cv2.polylines(out, [_road_line(calib, road, s0, s1, v, v, shake)], False, (0, 200, 255), 2, cv2.LINE_AA)
    cv2.polylines(out, [_road_line(calib, road, s0, s1, 0, 0, shake)], False, (0, 120, 255), 2, cv2.LINE_AA)
    label = f'Raster entlang der Fahrlinie (orange, geglaettete Kurve der Spur), Gitter {step:.0f} m, +-{half_width:.0f} m'
    if calib.meta.get('method') == 'camera':
        angle = np.degrees(np.arctan2(abs(road['direction'][0]), abs(road['direction'][1])))
        label += f', {angle:.0f} Grad schraeg zur Kamera'
    _text(out, label, (14, out.shape[0] - 18), (0, 220, 255), 0.8 * scale, 2)
    return out


def grid_under(out, overlay_mask, calib, road, shake=None):
    """Road grid only where nothing else is drawn, so cars, points and labels stay on top."""
    if road is None:
        return out
    grid = out.copy()
    draw_road_grid(grid, calib, road, shake)
    keep = ~overlay_mask
    out[keep] = grid[keep]
    return out
