"""Estimate lens distortion (lens_k) from vehicles driving through the picture.

A car does not change its length while it drives. Wide-angle lenses squeeze
the picture towards the edges, so in the uncorrected image the distance
between a car's front and rear tyre (its wheelbase) shrinks as it moves out of
the centre. This tool tracks the vehicles in a video, measures that distance
in metres for every frame with each candidate lens_k, and keeps the lens_k for
which it stays most constant. No known speed is needed, only a point
calibration (calibrate.py --rect/--world) of the same camera.

    python estimate_lens.py --source verkehr.mp4 --calib calib/strasse.json --out calib/strasse_lens.json

Works best with several vehicles crossing most of the picture sideways, in
both directions: cars in the near and the far lane cover different parts of
the picture. Several videos of the same camera can be given at once
(--source a.mp4 b.mp4).

Straight road lines (curbs, joints) would in theory show the distortion too,
but in practice curbs have driveway dips and two edges, so the vehicles are
the more reliable ruler.
"""
import argparse
from pathlib import Path

import numpy as np

from blitzer.calibration import Calibration
from blitzer.ground import contact_points, outline_box
from blitzer.video import VideoReader


def collect(source, model_name, width, imgsz, margin=0.015, max_frames=0):
    from ultralytics import YOLO
    import cv2
    model = YOLO(model_name)
    reader = VideoReader(source)
    tracks = {}
    count = 0
    shape = None
    while True:
        ok, frame = reader.read()
        if not ok or (max_frames and count >= max_frames):
            break
        count += 1
        if width and frame.shape[1] != width:
            frame = cv2.resize(frame, (width, round(frame.shape[0] * width / frame.shape[1])))
        shape = frame.shape
        result = model.track(frame, persist=True, tracker='bytetrack.yaml', classes=[2, 5, 7], conf=0.35,
                             imgsz=imgsz, retina_masks=True, verbose=False)[0]
        if result.boxes.id is None or result.masks is None:
            continue
        edge = margin * frame.shape[1]
        for identity, box, polygon in zip(result.boxes.id.int().tolist(), result.boxes.xyxy.cpu().numpy(), result.masks.xy):
            box = outline_box(box, polygon)
            if box[0] > edge and box[2] < frame.shape[1] - edge and box[3] < frame.shape[0] - edge:
                tracks.setdefault(identity, []).append(contact_points(box, polygon))
    reader.release()
    return tracks, shape


def spread(calib, tracks):
    """Mean relative variation of the tyre distance per vehicle (0 = perfectly constant)."""
    values = []
    for contacts in tracks:
        world = calib.to_world(np.concatenate(contacts)).reshape(-1, 2, 2)
        length = np.hypot(*(world[:, 1] - world[:, 0]).T)
        values.append(np.std(length) / np.mean(length))
    return float(np.mean(values))


def main():
    parser = argparse.ArgumentParser(description='Estimate lens distortion from passing vehicles')
    parser.add_argument('--source', required=True, nargs='+', help='One or more videos of the same camera')
    parser.add_argument('--calib', required=True, help='Point calibration of this camera (from calibrate.py --rect/--world)')
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--model', default='yolo11m-seg.pt', help='Needs a segmentation model (tyres come from the mask)')
    parser.add_argument('--imgsz', type=int, default=960)
    parser.add_argument('--max-frames', type=int, default=0)
    args = parser.parse_args()

    base = Calibration.load(args.calib)
    if 'image_points' not in base.meta:
        raise SystemExit('The calibration has no clicked points; make it with calibrate.py --rect or --world.')
    tracks, shape = [], None
    for source in args.source:
        found, shape = collect(source, args.model, base.image_width, args.imgsz, max_frames=args.max_frames)
        tracks.extend(found.values())
    height = base.meta.get('image_height') or shape[0]
    # only vehicles that moved across a good part of the picture tell something about the lens
    usable = []
    for contacts in tracks:
        centres = np.array([c.mean(axis=0) for c in contacts])
        if len(contacts) >= 3 and np.ptp(centres[:, 0]) > 0.2 * base.image_width:
            usable.append(contacts)
    if not usable:
        raise SystemExit('No vehicle crossed enough of the picture; use a video with cars passing sideways.')
    meta = {k: v for k, v in base.meta.items() if k not in ('image_points', 'world_points', 'method', 'lens_k', 'image_height')}
    results = []
    for k in np.round(np.arange(0.0, -0.9, -0.02), 2):
        calib = Calibration.from_points(base.meta['image_points'], base.meta['world_points'], base.image_width,
                                        lens_k=k, image_height=height, **meta)
        results.append((spread(calib, usable), k, calib))
    best = min(results, key=lambda r: r[0])
    print(f'{len(usable)} vehicles used. Variation of the tyre distance: '
          f'{results[0][0] * 100:.1f} % without correction, {best[0] * 100:.1f} % with lens_k {best[1]:.2f}')
    best[2].meta['lens_k_from'] = ', '.join(Path(source).name for source in args.source)
    best[2].save(args.out)
    print(f'Saved {args.out}')


if __name__ == '__main__':
    main()
