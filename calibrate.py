"""Create a road calibration (pixels -> metres) for main.py --calib.

Mode 1, measured rectangle on the road (most accurate):
    python calibrate.py --source video.mp4 --out calib/strasse.json --rect 3.0 6.0
    Click 4 corners in this order: near left, near right, far right, far left.
    3.0 = width across the road, 6.0 = length along the road, in metres.
    Any other measured points: --world "0,0;3,0;3,6;0,6" (x across, y along).

Mode 2, camera model (no clicks, when nothing was measured):
    python calibrate.py --source video.mp4 --out calib/x.json --camera --focal 1540 --height 1.6 --horizon 463
    focal and horizon in pixels at --width 1920 (scaled to the frame width here).

Wide-angle / security cameras: add --lens-k (e.g. -0.4) so straight road lines
and passing cars are not bent towards the image edges; see blitzer/calibration.py.

The calibration belongs to the first frame at the given --width; main.py
rescales it to its own --width. With a hand-held video use main.py --stabilize.
"""
import argparse
from pathlib import Path

import cv2
import numpy as np

from blitzer.calibration import Calibration
from blitzer.video import VideoReader

WINDOW = 'Calibration - click points, Backspace = undo, Enter = done, Esc = abort'


def first_frame(source, width, decoder):
    reader = VideoReader(source, decoder)
    ok, frame = reader.read()
    reader.release()
    if not ok:
        raise SystemExit('Cannot read the first frame')
    if width:
        height = round(frame.shape[0] * width / frame.shape[1] / 2) * 2
        frame = cv2.resize(frame, (width // 2 * 2, height))
    return frame


def click_points(frame, count):
    points = []
    scale = min(1.0, 1400 / frame.shape[1], 900 / frame.shape[0])

    def on_mouse(event, x, y, *_):
        if event == cv2.EVENT_LBUTTONDOWN and len(points) < count:
            points.append((x / scale, y / scale))

    cv2.namedWindow(WINDOW)
    cv2.setMouseCallback(WINDOW, on_mouse)
    while True:
        view = cv2.resize(frame, None, fx=scale, fy=scale)
        for i, (x, y) in enumerate(points):
            p = (int(x * scale), int(y * scale))
            cv2.circle(view, p, 5, (0, 0, 255), -1)
            cv2.putText(view, str(i + 1), (p[0] + 8, p[1] - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
        if len(points) > 1:
            cv2.polylines(view, [np.int32(np.array(points) * scale)], len(points) == count, (0, 255, 255), 1)
        cv2.imshow(WINDOW, view)
        key = cv2.waitKey(20) & 255
        if key == 27:
            raise SystemExit('Aborted')
        if key == 8 and points:
            points.pop()
        if key in (10, 13) and len(points) == count:
            cv2.destroyAllWindows()
            return points


def main():
    parser = argparse.ArgumentParser(description='Road calibration for speed measurement')
    parser.add_argument('--source', required=True)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--width', type=int, default=1920, help='Width the clicks/pixels refer to')
    parser.add_argument('--decoder', choices=['auto', 'ffmpeg'], default='auto')
    parser.add_argument('--rect', nargs=2, type=float, metavar=('ACROSS', 'ALONG'), help='Measured rectangle in metres')
    parser.add_argument('--world', help='Measured points "x,y;x,y;..." in metres, clicked in the same order')
    parser.add_argument('--camera', action='store_true', help='Pinhole model instead of clicked points')
    parser.add_argument('--focal', type=float, help='Focal length in pixels at --width')
    parser.add_argument('--height', type=float, help='Camera height above the road in metres')
    parser.add_argument('--horizon', type=float, help='Image row of the road horizon at --width')
    parser.add_argument('--lens-k', type=float, default=0.0, help='Lens distortion (division model, negative = barrel): 0 for phones, about -0.3 to -0.6 for wide-angle security cameras')
    args = parser.parse_args()

    frame = first_frame(args.source, args.width, args.decoder)
    height, width = frame.shape[:2]
    if args.camera:
        if None in (args.focal, args.height, args.horizon):
            parser.error('--camera needs --focal, --height and --horizon')
        calib = Calibration.from_camera(args.focal, args.height, args.horizon, width, height,
                                        source=Path(args.source).name)
    else:
        if args.rect:
            across, along = args.rect
            world = [(0, 0), (across, 0), (across, along), (0, along)]
        elif args.world:
            world = [tuple(float(v) for v in p.split(',')) for p in args.world.split(';')]
        else:
            parser.error('Give --rect, --world or --camera')
        image = click_points(frame, len(world))
        calib = Calibration.from_points(image, world, width, lens_k=args.lens_k, image_height=height, source=Path(args.source).name)
    calib.save(args.out)
    print(f'Saved {args.out} (image width {width}px)')


if __name__ == '__main__':
    main()
