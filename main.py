"""Entry point: segment and track vehicles in a video with pretrained YOLO weights.

The building blocks live in the blitzer/ package; this file holds the CLI and playback.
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
ROOT = Path(__file__).resolve().parent
os.environ.setdefault('YOLO_CONFIG_DIR', str(ROOT / '.cache' / 'ultralytics'))
import cv2
import numpy as np
from blitzer.calibration import Calibration
from blitzer.overlay import draw_title, render
from blitzer.speed import SpeedEstimator
from blitzer.stabilize import Stabilizer
from blitzer.video import VideoReader

WINDOW = 'Car segmentation - Q / Esc to quit'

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

def ground_speeds(result, y_offset, frame, t, calib, stabilizer, estimator):
    """Feed the bottom centre of every tracked box to the speed estimator."""
    boxes = np.zeros((0, 4))
    if result is not None and len(result.boxes):
        boxes = result.boxes.xyxy.cpu().numpy() + [0, y_offset, 0, y_offset]
    # register every frame, so the first frame is the stabilizer's reference
    shake = stabilizer.update(frame, boxes) if stabilizer is not None else None
    if result is None or result.boxes.id is None:
        return {}
    ids = result.boxes.id.int().cpu().tolist()
    height, width = frame.shape[:2]
    ground = np.column_stack([(boxes[:, 0] + boxes[:, 2]) / 2, boxes[:, 3]])
    if shake is not None:
        ground = Stabilizer.apply(shake, ground)
    world = calib.to_world(ground)
    speeds = {}
    for identity, box, point in zip(ids, boxes, world):
        # a box cut off by the image border has a wrong bottom centre
        if box[0] > 2 and box[2] < width - 3 and box[3] < height - 3:
            estimator.update(identity, t, point)
        speeds[identity] = estimator.current(identity)
    estimator.prune(t)
    return speeds

def print_summary(estimator):
    if not estimator.summary:
        print('No speeds measured (no track lived long enough).')
        return
    print('Speed per vehicle (last = shortly before leaving the image):')
    for identity, entry in sorted(estimator.summary.items()):
        print(f"  #{identity}: last {entry['last']:5.1f} km/h at {entry['last_time']:5.2f} s "
              f"(max {entry['max']:5.1f} km/h, {entry['distance']:4.1f} m away)")

def prepared_preview(args):
    """Render in a cancellable process; keep all GUI calls on the main thread."""
    source = Path(args.source).resolve()
    model = Path(args.model)
    signature = dict(source=str(source), size=source.stat().st_size, mtime=source.stat().st_mtime_ns, width=args.width, road_top=args.road_top, model=str(model.resolve()), model_mtime=model.stat().st_mtime_ns if model.exists() else None, device=args.device, imgsz=args.imgsz, clean=args.clean, max_frames=args.max_frames, decoder=args.decoder, calib=calib_signature(args.calib), stabilize=args.stabilize, speed_window=args.speed_window, max_distance=args.max_distance, code=source_fingerprint())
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
                command = [sys.executable, str(Path(__file__).resolve()), '--headless', '--source', str(source), '--output', str(pending), '--decoder', args.decoder, '--width', str(args.width), '--road-top', str(args.road_top), '--model', args.model, '--device', args.device, '--imgsz', str(args.imgsz), '--max-frames', str(args.max_frames)]
                if args.clean:
                    command.append('--clean')
                if args.calib:
                    command += ['--calib', str(Path(args.calib).resolve()), '--speed-window', str(args.speed_window), '--max-distance', str(args.max_distance)]
                if args.stabilize:
                    command.append('--stabilize')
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

def main():
    parser = argparse.ArgumentParser(description='Vehicle instance segmentation and tracking')
    parser.add_argument('--source', required=True, help='Path to your input video')
    parser.add_argument('--decoder', choices=['auto', 'ffmpeg'], default='auto', help='Auto falls back to FFmpeg if OpenCV cannot read the video')
    parser.add_argument('--output', type=Path, help='Export MP4 with original audio; refuses overwrite')
    parser.add_argument('--headless', action='store_true')
    parser.add_argument('--width', type=int, default=1080, help='Processing/output width; 0 keeps original size')
    parser.add_argument('--road-top', type=float, default=0.0, help='Top fraction to exclude from inference (default: 0, full frame)')
    parser.add_argument('--model', default=str(ROOT / 'models/yolo11m-seg.pt'))
    parser.add_argument('--device', default='cpu', help='cpu, mps, or CUDA device index')
    parser.add_argument('--imgsz', type=int, default=960)
    parser.add_argument('--max-frames', type=int, default=0, help='0 processes the entire clip')
    parser.add_argument('--clean', action='store_true', help='Hide the title overlay')
    parser.add_argument('--calib', help='Calibration JSON from calibrate.py; enables km/h')
    parser.add_argument('--stabilize', action='store_true', help='Compensate camera shake (hand-held videos)')
    parser.add_argument('--speed-window', type=float, default=1.0, help='Seconds of track history per speed estimate')
    parser.add_argument('--max-distance', type=float, default=30.0, help='Measure only up to this many metres from the camera')
    args = parser.parse_args()
    if not 0 <= args.road_top < 1 or args.width < 0 or args.width == 1 or (args.max_frames < 0):
        parser.error('road-top must be in [0,1); width and max-frames must be nonnegative')
    if not Path(args.source).is_file():
        parser.error(f'Video not found: {args.source}')
    if args.calib and not Path(args.calib).is_file():
        parser.error(f'Calibration not found: {args.calib}')
    if args.output and args.output.exists():
        parser.error(f'Output already exists: {args.output}')
    if not args.headless and (not args.output):
        prepared_preview(args)
        return
    try:
        cap = VideoReader(args.source, args.decoder)
    except RuntimeError as exc:
        parser.error(str(exc))
    fps = cap.fps
    encoder = None
    count = 0
    calib = Calibration.load(args.calib) if args.calib else None
    estimator = SpeedEstimator(window=args.speed_window, max_distance=args.max_distance)
    stabilizer = Stabilizer() if args.stabilize else None
    try:
        from ultralytics import YOLO
        model_path = args.model
        if model_path == str(ROOT / 'models/yolo11m-seg.pt') and (not Path(model_path).exists()):
            model_path = 'yolo11m-seg.pt'
        model = YOLO(model_path)
        with tempfile.TemporaryDirectory() as tmp:
            silent = Path(tmp) / 'video.mp4'
            while True:
                start = time.monotonic()
                ok, frame = cap.read()
                if not ok:
                    break
                if args.width:
                    height = round(frame.shape[0] * args.width / frame.shape[1] / 2) * 2
                    frame = cv2.resize(frame, (args.width // 2 * 2, height))
                y = int(frame.shape[0] * args.road_top)
                options = dict(classes=[2, 5, 7], conf=0.35, iou=0.65, imgsz=args.imgsz, device=args.device, verbose=False, retina_masks=True)
                result = model.track(frame[y:], persist=True, tracker='bytetrack.yaml', **options)[0]
                speeds = {}
                if calib is not None:
                    if calib.image_width != frame.shape[1]:
                        calib = calib.scaled_to(frame.shape[1])
                    speeds = ground_speeds(result, y, frame, count / fps, calib, stabilizer, estimator)
                out = render(frame, result, y, speeds)
                if not args.clean:
                    draw_title(out)
                if args.output:
                    import imageio_ffmpeg
                    if encoder is None:
                        encoder = subprocess.Popen([imageio_ffmpeg.get_ffmpeg_exe(), '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{out.shape[1]}x{out.shape[0]}', '-r', str(fps), '-i', 'pipe:0', '-an', '-c:v', 'libx264', '-preset', 'fast', '-crf', '18', '-pix_fmt', 'yuv420p', str(silent)], stdin=subprocess.PIPE)
                    encoder.stdin.write(out.tobytes())
                count += 1
                if not args.headless:
                    scale = min(1, 960 / out.shape[0])
                    cv2.imshow(WINDOW, cv2.resize(out, None, fx=scale, fy=scale))
                    delay = max(1, round(1000 / fps - (time.monotonic() - start) * 1000))
                    if exit_requested(delay):
                        break
                if args.max_frames and count >= args.max_frames:
                    break
                if count % 60 == 0:
                    print(f'Processed {count} frames', flush=True)
            if not count:
                raise RuntimeError('Video contains no readable frames')
            if encoder:
                encoder.stdin.close()
                if encoder.wait() != 0:
                    raise RuntimeError('Video encoding failed')
                args.output.parent.mkdir(parents=True, exist_ok=True)
                subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-v', 'error', '-n', '-i', str(silent), '-i', args.source, '-map', '0:v:0', '-map', '1:a:0?', '-c:v', 'copy', '-c:a', 'aac', '-t', str(count / fps), '-movflags', '+faststart', str(args.output)], check=True)
            print(f'Processed {count} frames at {fps:.3f} FPS' + (f' -> {args.output}' if args.output else ''))
            if calib is not None:
                print_summary(estimator)
    finally:
        cap.release()
        if encoder and encoder.poll() is None:
            encoder.kill()
            encoder.wait()
        if not args.headless:
            cv2.destroyAllWindows()
if __name__ == '__main__':
    main()