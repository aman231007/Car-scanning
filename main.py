"""Segment and track vehicles in a video with pretrained YOLO weights."""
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
COLORS = [(255, 190, 40), (70, 235, 100), (190, 65, 255), (40, 195, 255), (255, 100, 160), (220, 240, 45)]

class VideoReader:
    """Validate the first frame and fall back when OpenCV lacks a codec."""

    def __init__(self, source, decoder='auto'):
        self.cap = None
        self.frames = None
        self.first = None
        if decoder != 'ffmpeg':
            self.cap = cv2.VideoCapture(source)
            ok, frame = self.cap.read()
            self.fps = self.cap.get(cv2.CAP_PROP_FPS)
            if ok and self.fps > 0 and np.isfinite(self.fps):
                self.first = frame
                return
            self.cap.release()
            self.cap = None
            print('OpenCV could not decode the video; trying FFmpeg.', flush=True)
        try:
            import imageio_ffmpeg
            self.frames = imageio_ffmpeg.read_frames(source, pix_fmt='bgr24')
            metadata = next(self.frames)
            self.fps = metadata['fps']
            self.size = metadata['size']
            self.first = self._next_frame()
            if self.first is None or not self.fps or (not np.isfinite(self.fps)):
                raise RuntimeError('No readable frames or valid frame rate')
        except Exception as exc:
            self.release()
            raise RuntimeError(f'Cannot decode video: {exc}. Run with .venv/bin/python and install requirements.txt. Check that your terminal can read the source file.') from exc

    def _next_frame(self):
        data = next(self.frames, None)
        if data is None:
            return None
        width, height = self.size
        return np.frombuffer(data, np.uint8).reshape(height, width, 3).copy()

    def read(self):
        if self.first is not None:
            frame, self.first = (self.first, None)
            return (True, frame)
        if self.cap is not None:
            return self.cap.read()
        frame = self._next_frame()
        return (frame is not None, frame)

    def release(self):
        if self.cap is not None:
            self.cap.release()
        if self.frames is not None:
            self.frames.close()


def render(frame, result, y_offset):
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
    return out


WINDOW = 'Car segmentation - Q / Esc to quit'

def exit_requested(delay=15):
    key = cv2.waitKey(max(1, delay)) & 255
    if key in (ord('q'), ord('Q'), 27):
        return True
    try:
        return cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1
    except cv2.error:
        return True

def prepared_preview(args):
    """Render in a cancellable process; keep all GUI calls on the main thread."""
    source = Path(args.source).resolve()
    model = Path(args.model)
    signature = dict(source=str(source), size=source.stat().st_size, mtime=source.stat().st_mtime_ns, width=args.width, road_top=args.road_top, model=str(model.resolve()), model_mtime=model.stat().st_mtime_ns if model.exists() else None, device=args.device, imgsz=args.imgsz, clean=args.clean, max_frames=args.max_frames, decoder=args.decoder, code=Path(__file__).read_text())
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
    args = parser.parse_args()
    if not 0 <= args.road_top < 1 or args.width < 0 or args.width == 1 or (args.max_frames < 0):
        parser.error('road-top must be in [0,1); width and max-frames must be nonnegative')
    if not Path(args.source).is_file():
        parser.error(f'Video not found: {args.source}')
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
                out = render(frame, result, y)
                if not args.clean:
                    cv2.rectangle(out, (12, 12), (min(out.shape[1] - 12, 460), 65), (23, 23, 23), -1)
                    cv2.putText(out, 'Vehicle segmentation', (24, 46), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (240, 240, 240), 2, cv2.LINE_AA)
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
    finally:
        cap.release()
        if encoder and encoder.poll() is None:
            encoder.kill()
            encoder.wait()
        if not args.headless:
            cv2.destroyAllWindows()
if __name__ == '__main__':
    main()