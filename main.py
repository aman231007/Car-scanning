"""Entry point: detect, track and measure vehicles in a video or a live camera.

The building blocks live in the blitzer/ package; this file holds the CLI, the
file pipeline with cached preview and the live loop (--live or a camera source).
"""
from pathlib import Path
import argparse
import hashlib
import json
import sys
import os
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
ROOT = Path(__file__).resolve().parent
os.environ.setdefault('YOLO_CONFIG_DIR', str(ROOT / '.cache' / 'ultralytics'))
import cv2
import numpy as np
from blitzer.calibration import Calibration
from blitzer.camera import LiveSource, is_camera, parse_source
from blitzer.ground import contact_points, outline_box
from blitzer.motion import MotionGate
from blitzer.overlay import draw_live_status, draw_points, draw_title, draw_zone, grid_under, render, road_axis
from blitzer.speed import SpeedEstimator
from blitzer.stabilize import Stabilizer
from blitzer.video import FrameWriter, VideoReader

WINDOW = 'Blitzer - Q / Esc to quit'
FILE_MODEL = ROOT / 'models' / 'yolo11m-seg.pt'
LIVE_MODEL = ROOT / 'models' / 'yolo11n.pt'

def exit_requested(delay=15):
    key = cv2.waitKey(max(1, delay)) & 255
    if key in (ord('q'), ord('Q'), 27):
        return True
    try:
        return cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1
    except cv2.error:
        return True

def source_fingerprint():
    """All code that shapes the rendered preview, so edits invalidate the cache."""
    files = [Path(__file__).resolve(), *sorted((ROOT / 'blitzer').glob('*.py'))]
    return {path.name: path.read_text(encoding='utf-8') for path in files}

def calib_signature(path):
    return Path(path).read_text(encoding='utf-8') if path else None

def ground_speeds(result, offset, frame, t, calib, stabilizer, estimator, margin=0.015, duplicate=2.0, debug=None, shake=None):
    """Feed the ground point of every fully visible tracked vehicle to the speed estimator.

    Ground point = middle of the two tyre contact points (blitzer/ground.py),
    each converted to metres first. Two boxes closer than `duplicate` metres
    in the same frame are one vehicle detected twice (e.g. as car and truck):
    only the larger box is measured. With a `debug` list, every vehicle's
    contact points and the reason it was skipped are appended for drawing.
    `shake` is the stabilizer's matrix when it was already computed elsewhere
    (the file pipeline runs the stabilizer in parallel to the next detection).
    """
    boxes = frame_boxes(result, offset)
    # register every frame, so the first frame is the stabilizer's reference
    if stabilizer is not None:
        shake = stabilizer.update(frame, boxes)
    if result is None or result.boxes.id is None:
        return {}
    ids = result.boxes.id.int().cpu().tolist()
    polygons = [p + offset for p in result.masks.xy] if getattr(result, 'masks', None) is not None else [None] * len(ids)
    zx1, zy1, zx2, zy2 = zone_edges(offset, result)
    edge = margin * frame.shape[1]
    fed = []
    order = np.argsort(-(boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1]))
    for i in order:
        box = outline_box(boxes[i], polygons[i])
        contacts = contact_points(box, polygons[i])
        note = dict(id=ids[i], contacts=contacts, skipped=None) if debug is not None else {}
        if debug is not None:
            debug.append(note)
        # boxes touching the image or zone border are cut off: their box and usually one tyre are missing
        full = box[0] > zx1 + edge and box[2] < zx2 - edge and box[3] < zy2 - edge
        if not full and not (contacts[:, 0].min() > zx1 + edge and contacts[:, 0].max() < zx2 - edge and contacts[:, 1].max() < zy2 - edge):
            note['skipped'] = 'Bildrand'
            continue
        if calib.lens_k and not calib.lens_reliable(contacts):
            note['skipped'] = 'Objektiv-Rand'
            continue
        world = calib.to_world(Stabilizer.apply(shake, contacts) if shake is not None else contacts)
        point = world.mean(axis=0)
        if any(np.hypot(*(point - other)) < duplicate for other in fed):
            note['skipped'] = 'doppelt'
            continue
        note['world'] = point
        fed.append(point)
        # cut-off vehicles only count for the pass value, and only while both tyres are visible (blitzer/speed.py)
        estimator.update(ids[i], t, point, (box[2] - box[0]) / max(box[3] - box[1], 1.0),
                         tyres=float(np.hypot(*(world[1] - world[0]))), full=full)
    speeds = {identity: estimator.current(identity) for identity in ids}
    estimator.prune(t)
    return speeds

def road_samples(notes, estimator):
    """(vehicle, ground point in m) of every measured vehicle; the moving ones trace the driving line."""
    return [(estimator.canonical(note['id']), note['world']) for note in notes if note.get('world') is not None]

def driving_points(samples, moved):
    """Ground points of vehicles that moved at some time (parked cars would pull the line sideways)."""
    return [point for key, point in samples if key in moved]

def add_road_grid(video, folder, calib, road, shakes, fps):
    """Second pass: lay the road grid under the drawn overlay of every frame."""
    if road is None:
        print('No driving line found (no moving vehicle measured over 3 m): video without road grid')
        return video
    print('Rendering road grid', flush=True)
    reader = cv2.VideoCapture(str(video))
    result = folder / 'grid.mp4'
    writer = FrameWriter(result, fps)
    try:
        with (folder / 'masks.bin').open('rb') as masks:
            for shake in shakes:
                ok, frame = reader.read()
                if not ok:
                    break
                size = frame.shape[0] * frame.shape[1]
                mask = np.unpackbits(np.frombuffer(masks.read((size + 7) // 8), np.uint8))[:size].reshape(frame.shape[:2]).astype(bool)
                writer.write(grid_under(frame, mask, calib, road, shake))
        writer.close()
    finally:
        reader.release()
        writer.kill()
    return result

def frame_boxes(result, offset):
    """Measured vehicle boxes of one detection result in frame pixels."""
    if result is None or not len(result.boxes):
        return np.zeros((0, 4))
    measured = getattr(result, 'measured_xyxy', None)
    return (result.boxes.xyxy.cpu().numpy() if measured is None else measured) + [*offset, *offset]

def moving_tracks(result, offset, frame, t, gate):
    """Track id -> True while the vehicle moves (parked cars stay tracked but hidden)."""
    if result is None or result.boxes.id is None:
        return gate.update(frame, t, [], [])
    measured = getattr(result, 'measured_xyxy', None)
    boxes = (result.boxes.xyxy.cpu().numpy() if measured is None else measured) + [*offset, *offset]
    return gate.update(frame, t, result.boxes.id.int().cpu().tolist(), boxes)

def visible_speeds(speeds, moving):
    """km/h only for moving vehicles: a parked car never gets a speed."""
    return {identity: value for identity, value in speeds.items() if moving.get(identity)}

def zone_edges(offset, result):
    """Frame-pixel rectangle that was given to the detector."""
    height, width = result.orig_shape
    return offset[0], offset[1], offset[0] + width, offset[1] + height

def print_summary(estimator, start=0.0, moved=None):
    entries = {k: v for k, v in estimator.summary.items() if moved is None or k in moved}
    if not entries:
        print('No speeds measured (no moving vehicle lived long enough).')
        return
    print('Speed per moving vehicle (pass = fit over the whole pass, best at constant speed; last = shortly before leaving the image):')
    for identity, entry in sorted(entries.items()):
        print(f"  #{identity}: pass {entry['pass_kmh']:5.1f} km/h, last {entry['last']:5.1f} km/h at {entry['last_time'] - start:5.2f} s "
              f"(max {entry['max']:5.1f} km/h, {entry['distance']:4.1f} m away)")

def track_boxes(result, offset):
    """Track id -> measured box in frame pixels."""
    if result is None or result.boxes.id is None:
        return {}
    return dict(zip(result.boxes.id.int().cpu().tolist(), frame_boxes(result, offset)))

def remember_snapshots(snapshots, result, offset, t, speeds, estimator, timelines=None):
    """Per vehicle the frame where its measured box was largest: the "Blitzerfoto".

    With `timelines`, every detected frame's shown km/h and box is kept too, so
    the API can pick the best photo while the car is above the speed limit and
    the frontend can mark when it is too fast.
    """
    for identity, box in track_boxes(result, offset).items():
        if not speeds.get(identity):
            continue
        key = estimator.canonical(identity)
        area = float((box[2] - box[0]) * (box[3] - box[1]))
        if key not in snapshots or area > snapshots[key]['area']:
            snapshots[key] = dict(area=area, t=t, label=identity, box=[round(float(v), 1) for v in box])
        if timelines is not None:
            timelines.setdefault(key, []).append((t, float(speeds[identity]), [round(float(v), 1) for v in box]))

def write_report(path, estimator, moved, snapshots, start, frame_size, fps, frames, timelines=None):
    """JSON with one entry per moving, measured vehicle (used by api/server.py).

    `samples` per car: [t_s, shown km/h, x1, y1, x2, y2] for every detected frame.
    """
    timelines = timelines or {}
    cars = []
    for key, entry in sorted(estimator.summary.items()):
        if key not in moved or key not in snapshots or not entry['pass_kmh']:
            continue
        shot = snapshots[key]
        cars.append(dict(id=shot['label'], kmh=round(entry['pass_kmh'], 1), kmh_last=round(entry['last'], 1),
                         kmh_max=round(entry['max'], 1), t_s=round(shot['t'] - start, 3), box=shot['box'],
                         first_s=round(entry['first'] - start, 3), last_s=round(entry['last_time'] - start, 3),
                         samples=[[round(t - start, 3), round(kmh, 1), *box] for t, kmh, box in timelines.get(key, [])]))
    data = dict(width=frame_size[1], height=frame_size[0], fps=fps, frames=frames, cars=cars)
    Path(path).write_text(json.dumps(data, indent=2), encoding='utf-8')

def prepared_preview(args):
    """Render in a cancellable process; keep all GUI calls on the main thread."""
    source = Path(args.source).resolve()
    model = Path(args.model)
    signature = dict(source=str(source), size=source.stat().st_size, mtime=source.stat().st_mtime_ns, width=args.width, road_top=args.road_top, model=str(model.resolve()), model_mtime=model.stat().st_mtime_ns if model.exists() else None, device=args.device, backend=args.backend, imgsz=args.imgsz, clean=args.clean, max_frames=args.max_frames, decoder=args.decoder, calib=calib_signature(args.calib), stabilize=args.stabilize, speed_window=args.speed_window, max_distance=args.max_distance, zone=args.zone, half=args.half, stride=args.stride, show_standing=args.show_standing, show_points=args.show_points, code=source_fingerprint())
    digest = hashlib.sha256(json.dumps(signature, sort_keys=True).encode()).hexdigest()[:20]
    cache = ROOT / '.cache' / 'previews'
    cache.mkdir(parents=True, exist_ok=True)
    target = cache / f'tracking_{digest}.mp4'
    reader = None
    try:
        cv2.namedWindow(WINDOW, cv2.WINDOW_AUTOSIZE)
        if not target.exists():
            print('Preparing smooth playback (first run only). Focus the video window and press Q/Esc to cancel.', flush=True)
            with tempfile.TemporaryDirectory(dir=cache) as temporary:
                pending = Path(temporary) / 'preview.mp4'
                command = [sys.executable, str(Path(__file__).resolve()), '--headless', '--source', str(source), '--output', str(pending), '--decoder', args.decoder, '--width', str(args.width), '--road-top', str(args.road_top), '--model', args.model, '--device', args.device, '--backend', args.backend, '--imgsz', str(args.imgsz), '--max-frames', str(args.max_frames), '--stride', str(args.stride)]
                if args.clean:
                    command.append('--clean')
                if args.zone:
                    command += ['--zone', *map(str, args.zone)]
                if args.half:
                    command.append('--half')
                if args.calib:
                    command += ['--calib', str(Path(args.calib).resolve()), '--speed-window', str(args.speed_window), '--max-distance', str(args.max_distance)]
                if args.stabilize:
                    command.append('--stabilize')
                if args.show_standing:
                    command.append('--show-standing')
                if args.show_points:
                    command.append('--show-points')
                with (Path(temporary) / 'worker.log').open('w+') as log:
                    worker = subprocess.Popen(command, stdout=log, stderr=log)
                    try:
                        started = time.monotonic()
                        while worker.poll() is None:
                            card = np.full((240, 720, 3), 23, np.uint8)
                            for row, text in enumerate(['Preparing tracked segmentation', f'{time.monotonic() - started:.0f}s elapsed - playback starts when ready', 'Q / Esc or close window to cancel']):
                                cv2.putText(card, text, (24, 65 + row * 55), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (240, 240, 240), 1, cv2.LINE_AA)
                            cv2.imshow(WINDOW, card)
                            if exit_requested():
                                return
                        if worker.returncode:
                            log.seek(0)
                            raise RuntimeError('Preview preparation failed:\n' + log.read()[-6000:])
                    finally:
                        if worker.poll() is None:
                            worker.terminate()
                            try:
                                worker.wait(timeout=3)
                            except subprocess.TimeoutExpired:
                                worker.kill()
                                worker.wait()
                pending.replace(target)
        reader = VideoReader(str(target), args.decoder)
        started = time.monotonic()
        index = 0
        while True:
            ok, frame = reader.read()
            if not ok:
                break
            deadline = started + (index + 1) / reader.fps
            index += 1
            if time.monotonic() > deadline:
                if exit_requested(1):
                    break
                continue
            scale = min(1, 960 / frame.shape[0])
            cv2.imshow(WINDOW, cv2.resize(frame, None, fx=scale, fy=scale))
            if exit_requested(max(1, round((deadline - time.monotonic()) * 1000))):
                break
    finally:
        if reader:
            reader.release()
        cv2.destroyAllWindows()

def resolve_device(device):
    """'auto' picks a CUDA GPU, then Apple MPS, then the CPU."""
    if device != 'auto':
        return device
    import torch
    if torch.cuda.is_available():
        return '0'
    if getattr(torch.backends, 'mps', None) and torch.backends.mps.is_available():
        return 'mps'
    return 'cpu'

def load_model(path, backend='torch'):
    """Local weights if present, otherwise let Ultralytics download them by name.

    With backend 'openvino' the PyTorch weights are exported once to an
    OpenVINO folder next to them (same network, same weights) and that folder
    is loaded instead: on a CPU it runs the same model about 4-5 times faster.
    """
    from ultralytics import YOLO
    path = Path(path)
    if not path.exists() and path.parent == ROOT / 'models':
        path = Path(path.name)
    if backend == 'openvino' and path.suffix == '.pt':
        return YOLO(str(openvino_export(path)))
    return YOLO(str(path))

def openvino_export(weights):
    """Folder of the OpenVINO export of `weights`, made on first use.

    Exported with dynamic input size, so every --imgsz and --zone crop works
    with one export. A new .pt file (newer than the export) is exported again.
    """
    from ultralytics import YOLO
    model = YOLO(str(weights))
    weights = Path(model.ckpt_path or weights)
    folder = weights.with_name(f'{weights.stem}_openvino_model')
    meta = folder / 'metadata.yaml'
    fresh = meta.exists() and meta.stat().st_mtime >= weights.stat().st_mtime and 'dynamic: true' in meta.read_text(encoding='utf-8')
    if not fresh:
        print(f'Exporting {weights.name} to OpenVINO (first run only, about a minute)...', flush=True)
        model.export(format='openvino', dynamic=True, half=False, verbose=False)
    return folder

def resolve_backend(backend, device):
    """'auto' runs on OpenVINO when inference is on the CPU and OpenVINO is installed."""
    if backend != 'auto':
        return backend
    if device != 'cpu':
        return 'torch'
    try:
        import openvino  # noqa: F401
    except ImportError:
        print('Tip: pip install openvino makes the CPU about 4x faster (same model, same results).', flush=True)
        return 'torch'
    return 'openvino'

def zone_rect(frame, args):
    """Detection zone in frame pixels: --zone fractions, or everything below --road-top."""
    height, width = frame.shape[:2]
    x1, y1, x2, y2 = args.zone or (0.0, args.road_top, 1.0, 1.0)
    return (int(x1 * width), int(y1 * height), max(int(x1 * width) + 32, round(x2 * width)), max(int(y1 * height) + 32, round(y2 * height)))

class Detector:
    """YOLO + ByteTrack on the zone crop; one place for model options."""

    def __init__(self, args):
        self.device = resolve_device(args.device)
        self.backend = resolve_backend(args.backend, self.device)
        self.model = load_model(args.model, self.backend)
        segment = self.model.task == 'segment'
        self.options = dict(classes=[2, 5, 7], conf=0.35, iou=0.65, imgsz=args.imgsz, device=self.device, verbose=False)
        if self.backend == 'openvino':
            # OpenVINO runs on the CPU unless BLITZER_OV_DEVICE names another device, e.g. intel:gpu for Intel Iris Xe / Arc.
            self.options['device'] = os.environ.get('BLITZER_OV_DEVICE', 'cpu')
        if args.half and self.device != 'cpu':
            self.options['half'] = True
        if segment:
            self.options['retina_masks'] = True
        self.tracker = tracker_config(getattr(args, 'stride', 1))
        self.raw = np.zeros((0, 4))
        # registered before the tracker's own callback, so it sees the untouched detections
        self.model.add_callback('on_predict_postprocess_end', self._keep_raw)

    def _keep_raw(self, predictor):
        self.raw = predictor.results[0].boxes.xyxy.cpu().numpy().copy()

    def __call__(self, frame, zone):
        x1, y1, x2, y2 = zone
        self.raw = np.zeros((0, 4))
        result = self.model.track(frame[y1:y2, x1:x2], persist=True, tracker=self.tracker, **self.options)[0]
        result.measured_xyxy = measured_boxes(result.boxes.xyxy.cpu().numpy(), self.raw)
        return result, (x1, y1)

def tracker_config(stride):
    """ByteTrack settings for detecting every `stride`-th frame.

    ByteTrack counts its patience for lost cars (track_buffer) in detected
    frames, so with stride 2 the default of 30 would keep a lost car alive for
    2 s instead of 1 s. The buffer is scaled down to keep the same time.
    """
    if stride <= 1:
        return 'bytetrack.yaml'
    import re
    from ultralytics.utils import ROOT as ULTRALYTICS
    text = (ULTRALYTICS / 'cfg' / 'trackers' / 'bytetrack.yaml').read_text(encoding='utf-8')
    text = re.sub(r'^(track_buffer:\s*)(\d+)', lambda m: f'{m[1]}{max(1, round(int(m[2]) / stride))}', text, count=1, flags=re.M)
    folder = ROOT / '.cache' / 'trackers'
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f'bytetrack_stride{stride}.yaml'
    path.write_text(text, encoding='utf-8')
    return str(path)

def measured_boxes(tracked, raw):
    """Swap each tracker box for the detection it came from.

    ByteTrack returns Kalman-filtered boxes. The filter assumes a constant time
    step, so with dropped live frames it lags behind fast cars and the ground
    point (and the km/h) come out wrong. The raw detection has no such bias.
    """
    out = tracked.copy()
    if not len(tracked) or not len(raw):
        return out
    lt = np.maximum(tracked[:, None, :2], raw[None, :, :2])
    rb = np.minimum(tracked[:, None, 2:], raw[None, :, 2:])
    inter = np.prod(np.clip(rb - lt, 0, None), axis=2)
    area = lambda b: (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1])
    iou = inter / (area(tracked)[:, None] + area(raw)[None, :] - inter + 1e-9)
    best = iou.argmax(axis=1)
    keep = iou[np.arange(len(tracked)), best] > 0.5
    out[keep] = raw[best[keep]]
    return out

def resize(frame, width):
    if not width or frame.shape[1] == width:
        return frame
    height = round(frame.shape[0] * width / frame.shape[1] / 2) * 2
    return cv2.resize(frame, (width // 2 * 2, height))

def run_live(args):
    """Newest frame -> detect -> measure -> draw -> show/record, no caching."""
    # load the model first: a file source starts playing as soon as it is opened
    detect = Detector(args)
    source = LiveSource(args.source, size=args.cam_size, fps=args.cam_fps, loop=args.loop)
    print(f'Live: {source.name} at {source.fps:.1f} FPS, model {Path(args.model).name}, imgsz {args.imgsz}, device {detect.device} ({detect.backend}). Q / Esc or Ctrl+C to stop.', flush=True)
    calib = Calibration.load(args.calib) if args.calib else None
    estimator = SpeedEstimator(window=args.speed_window, max_distance=args.max_distance)
    stabilizer = Stabilizer() if args.stabilize else None
    gate = MotionGate()
    moved = set()
    debug = [] if args.show_points else None
    trails = {}
    road_points = []
    writer = FrameWriter(args.output, source.fps, preset='veryfast') if args.output else None
    count = 0
    start = None
    rate, latency, drop = 0.0, 0.0, 0.0
    last = None
    try:
        if not args.headless:
            cv2.namedWindow(WINDOW, cv2.WINDOW_AUTOSIZE)
        while True:
            ok, frame, t = source.read()
            if not ok:
                break
            frame = resize(frame, args.width)
            if start is None:
                start = t
                if calib is not None:
                    check_aspect(calib, frame)
                    calib = calib.scaled_to(frame.shape[1])
            zone = zone_rect(frame, args)
            result, offset = detect(frame, zone)
            speeds = ground_speeds(result, offset, frame, t, calib, stabilizer, estimator, debug=debug) if calib is not None else {}
            moving = moving_tracks(result, offset, frame, t, gate)
            moved.update(estimator.canonical(k) for k, v in moving.items() if v)
            out = render(frame, result, offset, visible_speeds(speeds, moving), None if args.show_standing else moving)
            if debug is not None and calib is not None:
                draw_points(out, debug, trails, t, estimator, None if args.show_standing else moving, window=args.speed_window)
                road_points.extend(road_samples(debug, estimator))
                debug.clear()
                del road_points[:-3000]
                grid_under(out, (out != frame).any(2), calib, road_axis(driving_points(road_points, moved)), stabilizer.last if stabilizer else None)
            now = time.monotonic()
            if last is not None:
                # exponential averages keep the display calm
                rate = 0.9 * rate + 0.1 / max(now - last, 1e-6) if rate else 1 / max(now - last, 1e-6)
            last = now
            latency = 0.9 * latency + 0.1 * (now - source.wall) * 1000 if count else (now - source.wall) * 1000
            drop = 0.95 * drop + 0.05 * 100 * source.dropped / (source.dropped + 1)
            if not args.clean:
                draw_zone(out, zone)
                draw_live_status(out, rate, latency, drop, source.fps)
            if writer is not None:
                # fill the gaps of dropped frames so the recording plays in real time
                repeat = round((t - start) * writer.fps) + 1 - writer.frames
                if repeat > 0:
                    writer.write(out, repeat)
            count += 1
            if not args.headless:
                scale = min(1, 960 / out.shape[0])
                cv2.imshow(WINDOW, out if scale == 1 else cv2.resize(out, None, fx=scale, fy=scale))
                if exit_requested(1):
                    break
            elif count % 30 == 0:
                print(f'{count} frames, {rate:.1f} FPS, latency {latency:.0f} ms, dropped {drop:.0f} %', flush=True)
            if args.max_frames and count >= args.max_frames:
                break
    except KeyboardInterrupt:
        pass
    finally:
        source.release()
        if writer is not None:
            try:
                writer.close()
            except Exception:
                writer.kill()
                raise
        if not args.headless:
            cv2.destroyAllWindows()
    print(f'Processed {count} frames, {rate:.1f} FPS at the end' + (f' -> {args.output}' if writer and writer.frames else ''))
    if calib is not None:
        print_summary(estimator, start or 0.0, moved)

def check_aspect(calib, frame):
    """A calibration only fits frames with the aspect ratio it was made on."""
    height = calib.meta.get('image_height')
    if height:
        expected = height * frame.shape[1] / calib.image_width
        if abs(expected - frame.shape[0]) > 4:
            print(f'Warning: calibration was made on another aspect ratio ({frame.shape[1]}x{expected:.0f} expected, got {frame.shape[1]}x{frame.shape[0]}). km/h will be wrong.', flush=True)

def hold_overlay(frame, drawn_out, drawn):
    """A skipped frame (--stride) with the boxes and km/h of the last detected frame on top."""
    out = frame.copy()
    out[drawn] = drawn_out[drawn]
    return out

def frame_time(cap, count, fps, previous):
    """The file's timestamp of the current frame, falling back to frame number / fps."""
    stamp = cap.timestamp()
    if stamp is None or (previous is not None and stamp <= previous) or (count and stamp == 0):
        return count / fps if previous is None else max(count / fps, previous + 1e-3)
    return stamp

def run_file(args):
    try:
        cap = VideoReader(args.source, args.decoder)
    except RuntimeError as exc:
        raise SystemExit(str(exc))
    fps = cap.fps
    writer = None
    count = 0
    calib = Calibration.load(args.calib) if args.calib else None
    estimator = SpeedEstimator(window=args.speed_window, max_distance=args.max_distance)
    stabilizer = Stabilizer() if args.stabilize else None
    gate = MotionGate()
    moved = set()
    last_t = None
    debug = [] if args.show_points else None
    trails = {}
    road_points = []
    snapshots = {}
    timelines = {}
    first_t = None
    frame_size = None
    try:
        detect = Detector(args)
        with tempfile.TemporaryDirectory() as tmp:
            silent = Path(tmp) / 'video.mp4'
            if args.output:
                writer = FrameWriter(silent, fps)
            masks = (Path(tmp) / 'masks.bin').open('wb') if debug is not None and args.output else None
            shakes = []
            # Detection of frame n+1 runs while a worker thread stabilizes frame n
            # (both release the GIL): same results as one after the other, less waiting.
            stabilizing = ThreadPoolExecutor(1) if stabilizer is not None and calib is not None else None
            pending = None
            stopped = False

            def finish(job):
                """Measure, draw and write one detected frame; True to stop."""
                nonlocal count
                frame, t, zone, result, offset, shake, began, held = job
                speeds = {}
                if calib is not None:
                    shake = shake.result() if shake is not None else None
                    speeds = ground_speeds(result, offset, frame, t, calib, None if stabilizing else stabilizer, estimator, debug=debug, shake=shake)
                moving = moving_tracks(result, offset, frame, t, gate)
                moved.update(estimator.canonical(k) for k, v in moving.items() if v)
                out = render(frame, result, offset, visible_speeds(speeds, moving), None if args.show_standing else moving)
                if args.report:
                    remember_snapshots(snapshots, result, offset, t, visible_speeds(speeds, moving), estimator, timelines)
                if debug is not None and calib is not None:
                    draw_points(out, debug, trails, t, estimator, None if args.show_standing else moving, window=args.speed_window)
                    road_points.extend(road_samples(debug, estimator))
                    debug.clear()
                if not args.clean:
                    draw_title(out)
                    draw_zone(out, zone)
                drawn = (out != frame).any(2) if held or (writer is not None and debug is not None and calib is not None) else None
                for picture in [out] + [hold_overlay(extra, out, drawn) for extra in held]:
                    if writer is not None:
                        writer.write(picture)
                        if debug is not None and calib is not None:
                            # the road grid follows in a second pass, once the whole trail is known
                            masks.write(np.packbits(drawn).tobytes())
                            shakes.append(shake)
                    count += 1
                    if count % 15 == 0:
                        print(f'Processed {count} frames', flush=True)
                if not args.headless:
                    scale = min(1, 960 / out.shape[0])
                    cv2.imshow(WINDOW, cv2.resize(out, None, fx=scale, fy=scale))
                    delay = max(1, round(1000 / fps - (time.monotonic() - began) * 1000))
                    if exit_requested(delay):
                        return True
                return bool(args.max_frames and count >= args.max_frames)

            try:
                read = 0
                while not stopped:
                    began = time.monotonic()
                    ok, frame = cap.read() if not (args.max_frames and read >= args.max_frames) else (False, None)
                    if not ok:
                        break
                    t = frame_time(cap, read, fps, last_t)
                    last_t = t
                    first_t = t if first_t is None else first_t
                    read += 1
                    frame = resize(frame, args.width)
                    frame_size = frame.shape[:2]
                    if pending is not None and (read - 1) % args.stride:
                        # skipped frame: shown with the overlay of the last detected one
                        pending[-1].append(frame)
                        continue
                    if calib is not None and calib.image_width != frame.shape[1]:
                        calib = calib.scaled_to(frame.shape[1])
                    zone = zone_rect(frame, args)
                    result, offset = detect(frame, zone)
                    shake = stabilizing.submit(stabilizer.update, frame, frame_boxes(result, offset)) if stabilizing else None
                    if pending is not None:
                        stopped = finish(pending)
                    pending = (frame, t, zone, result, offset, shake, began, [])
                if pending is not None and not stopped:
                    finish(pending)
            finally:
                if stabilizing is not None:
                    stabilizing.shutdown(cancel_futures=True)
            if not count:
                raise RuntimeError('Video contains no readable frames')
            if writer is not None:
                writer.close()
                if debug is not None and calib is not None:
                    masks.close()
                    silent = add_road_grid(silent, Path(tmp), calib, road_axis(driving_points(road_points, moved)), shakes, fps)
                import imageio_ffmpeg
                args.output.parent.mkdir(parents=True, exist_ok=True)
                subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-v', 'error', '-n', '-i', str(silent), '-i', args.source, '-map', '0:v:0', '-map', '1:a:0?', '-c:v', 'copy', '-c:a', 'aac', '-t', str(count / fps), '-movflags', '+faststart', str(args.output)], check=True)
            print(f'Processed {count} frames at {fps:.3f} FPS' + (f' -> {args.output}' if args.output else ''))
            if calib is not None:
                print_summary(estimator, moved=moved)
            if args.report:
                write_report(args.report, estimator, moved, snapshots, first_t or 0.0, frame_size, fps, count, timelines)
    finally:
        cap.release()
        if writer is not None:
            writer.kill()
        if not args.headless:
            cv2.destroyAllWindows()

def parse_size(text):
    width, _, height = text.lower().partition('x')
    return int(width), int(height)

def main():
    parser = argparse.ArgumentParser(description='Vehicle detection, tracking and speed measurement')
    parser.add_argument('--source', required=True, help='Video file, camera index (0, 1, ...) or stream URL (rtsp://...)')
    parser.add_argument('--live', action='store_true', help='Real-time mode: newest frame only, no pre-rendering (automatic for cameras and URLs)')
    parser.add_argument('--loop', action='store_true', help='Live mode with a file: start over at the end')
    parser.add_argument('--cam-size', type=parse_size, help='Requested camera resolution, e.g. 1920x1080')
    parser.add_argument('--cam-fps', type=float, help='Requested camera frame rate')
    parser.add_argument('--decoder', choices=['auto', 'ffmpeg'], default='auto', help='Auto falls back to FFmpeg if OpenCV cannot read the video')
    parser.add_argument('--output', type=Path, help='Export MP4 (files: with original audio); refuses overwrite')
    parser.add_argument('--headless', action='store_true')
    parser.add_argument('--width', type=int, default=1080, help='Processing/output width; 0 keeps original size')
    parser.add_argument('--road-top', type=float, default=0.0, help='Top fraction to exclude from detection (default: 0, full frame)')
    parser.add_argument('--zone', type=float, nargs=4, metavar=('X1', 'Y1', 'X2', 'Y2'), help='Detection zone as fractions of the frame, e.g. 0 0.4 1 1; only this crop goes to YOLO')
    parser.add_argument('--model', help=f'YOLO weights (default: {FILE_MODEL.name} for files, {LIVE_MODEL.name} live)')
    parser.add_argument('--device', default='auto', help='auto (CUDA, then MPS, then CPU), cpu, mps or a CUDA index like 0')
    parser.add_argument('--backend', choices=['auto', 'torch', 'openvino'], default='auto', help='auto: OpenVINO on the CPU (about 4x faster, same model), PyTorch on a GPU')
    parser.add_argument('--half', action='store_true', help='FP16 inference on a GPU (faster on NVIDIA)')
    parser.add_argument('--imgsz', type=int, help='YOLO input size (default: 960 for files, 640 live)')
    parser.add_argument('--max-frames', type=int, default=0, help='0 processes the entire clip')
    parser.add_argument('--stride', type=int, default=1, help='Files only: detect every N-th frame (2 is about twice as fast); km/h use the real frame times, skipped frames keep the last overlay')
    parser.add_argument('--clean', action='store_true', help='Hide title, status box and zone outline')
    parser.add_argument('--show-points', action='store_true', help='Draw what the speed is measured from: tyre contact points, ground point and its track, calibration rectangle')
    parser.add_argument('--show-standing', action='store_true', help='Also outline standing (parked) vehicles; they never get a km/h')
    parser.add_argument('--report', type=Path, help='Files only: write a JSON with km/h, time and box of every measured moving vehicle')
    parser.add_argument('--calib', help='Calibration JSON from calibrate.py; enables km/h')
    parser.add_argument('--stabilize', action='store_true', help='Compensate camera shake (hand-held videos)')
    parser.add_argument('--speed-window', type=float, default=1.0, help='Seconds of track history per speed estimate')
    parser.add_argument('--max-distance', type=float, default=30.0, help='Measure only up to this many metres from the camera')
    args = parser.parse_args()
    camera = is_camera(parse_source(args.source))
    args.live = args.live or camera
    args.model = args.model or str(LIVE_MODEL if args.live else FILE_MODEL)
    args.imgsz = args.imgsz or (640 if args.live else 960)
    if not 0 <= args.road_top < 1 or args.width < 0 or args.width == 1 or (args.max_frames < 0):
        parser.error('road-top must be in [0,1); width and max-frames must be nonnegative')
    if args.stride < 1:
        parser.error('stride must be at least 1')
    if args.zone and not (0 <= args.zone[0] < args.zone[2] <= 1 and 0 <= args.zone[1] < args.zone[3] <= 1):
        parser.error('zone needs 0 <= X1 < X2 <= 1 and 0 <= Y1 < Y2 <= 1')
    if not camera and not Path(args.source).is_file():
        parser.error(f'Video not found: {args.source}')
    if args.calib and not Path(args.calib).is_file():
        parser.error(f'Calibration not found: {args.calib}')
    if args.output and args.output.exists():
        parser.error(f'Output already exists: {args.output}')
    if args.live:
        run_live(args)
    elif not args.headless and not args.output:
        prepared_preview(args)
    else:
        run_file(args)
if __name__ == '__main__':
    main()
