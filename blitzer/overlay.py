"""Drawing on frames: segmentation masks, outlines, labels and the title box.

With speeds (track id -> km/h) the label shows the measured speed; speed-dependent
colors follow in Phase 4.
"""
import cv2
import numpy as np

COLORS = [(255, 190, 40), (70, 235, 100), (190, 65, 255), (40, 195, 255), (255, 100, 160), (220, 240, 45)]


def render(frame, result, y_offset, speeds=None):
    out = frame.copy()
    if result is None:
        return out
    boxes = result.boxes
    polygons = result.masks.xy if result.masks is not None else []
    for i, box in enumerate(boxes):
        identity = int(box.id.item()) if box.id is not None else i + 1
        color = COLORS[(identity - 1) % len(COLORS)]
        if i < len(polygons):
            poly = np.rint(polygons[i] + [0, y_offset]).astype(np.int32)
            if len(poly) < 3:
                continue
            mask = np.zeros(frame.shape[:2], np.uint8)
            cv2.fillPoly(mask, [poly], 255)
            selected = mask > 0
            out[selected] = (out[selected] * 0.58 + np.array(color) * 0.42).astype(np.uint8)
            cv2.polylines(out, [poly], True, color, 2, cv2.LINE_AA)
        x1, y1 = np.rint(box.xyxy[0, :2].cpu().numpy()).astype(int)
        label = f'{result.names[int(box.cls.item())]} {box.conf.item():.0%}'
        if box.id is not None:
            label = f'#{identity} ' + label
        cv2.putText(out, label, (max(0, x1), max(18, y1 + y_offset - 8)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.48, color, 1, cv2.LINE_AA)
        if box.id is not None and speeds and speeds.get(identity):
            speed_tag(out, f'{speeds[identity]:.0f} km/h', x1, y1 + y_offset - 30, color)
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


def draw_title(out, text='Vehicle segmentation'):
    """Dark box with a title in the top-left corner (hidden with --clean)."""
    cv2.rectangle(out, (12, 12), (min(out.shape[1] - 12, 460), 65), (23, 23, 23), -1)
    cv2.putText(out, text, (24, 46), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (240, 240, 240), 2, cv2.LINE_AA)
    return out
