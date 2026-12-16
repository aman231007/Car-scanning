"""HTTP API for the Blitzer web frontend (e.g. built with Lovable).

Start:  python -m api.server        (http://localhost:8000, docs at /docs)

Jobs run one after the other in a background thread: each one calls
main.py --headless --output ... --report ... on the uploaded video, so the
API measures exactly like the command line. Everything of a job lives in
api_data/jobs/<id>/ (video, job.json, result.mp4, snapshots), so the history
survives a restart.

Endpoints (all JSON unless noted):
    POST   /api/jobs                 multipart: video, limit, show_points, show_standing,
                                     camera_height, calib, stabilize, stride (default 2)  -> {id}
    GET    /api/jobs                 history, newest first
    GET    /api/jobs/{id}            {status, progress, step, eta_s, error, ...}
    GET    /api/jobs/{id}/result     {video_url, cars: [{id, kmh, t_s, snapshot_url, ...}], ...}
    DELETE /api/jobs/{id}            removes the job and its files
    GET    /api/calibrations         names usable as calib
    GET    /api/health
    GET    /files/{id}/...           result.mp4, snapshots (with Range support for seeking)
"""
from __future__ import annotations

import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from blitzer.violations import blitz_sample, over_stretch

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get('BLITZER_DATA', ROOT / 'api_data')).resolve()
JOBS = DATA / 'jobs'
CALIB = ROOT / 'calib'
MAX_BYTES = int(float(os.environ.get('BLITZER_MAX_MB', 500)) * 1024 * 1024)
EXTENSIONS = {'.mp4', '.mov', '.m4v', '.avi', '.mkv', '.webm'}
# Default camera model when no calibration is chosen: iPhone main camera
# (1670 px focal length at 1920 px width), horizon at 43 % of the height.
# Only an estimate; a measured calibration (calibrate.py) is far more exact.
DEFAULT_FOCAL_AT_1920 = 1670.0
DEFAULT_HORIZON = 0.43
DEFAULT_HEIGHT_M = 1.6
# Detect every 2nd frame by default: about twice as fast on a laptop CPU, km/h
# still from the real frame times (main.py --stride). Override per job.
DEFAULT_STRIDE = int(os.environ.get('BLITZER_STRIDE', 2))
WIDTH = 1080
UNREADABLE = 'Das Video konnte nicht gelesen werden (Datei beschädigt oder Format nicht unterstützt).'
STEPS = ['Hochladen', 'Autos erkennen', 'Geschwindigkeit messen', 'Video rendern']
CORS_REGEX = r'https://([a-z0-9-]+\.)*(lovable\.app|lovableproject\.com|lovable\.dev)|http://(localhost|127\.0\.0\.1)(:\d+)?'

@asynccontextmanager
async def _lifespan(_app):
    _load_jobs()
    threading.Thread(target=_worker, daemon=True, name='blitzer-worker').start()
    yield


app = FastAPI(title='Blitzer API', version='1.0', lifespan=_lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=CORS_REGEX,
    allow_origins=[o.strip() for o in os.environ.get('BLITZER_CORS_ORIGINS', '').split(',') if o.strip()],
    allow_methods=['*'],
    allow_headers=['*'],
)

_lock = threading.Lock()
_jobs: dict[str, dict] = {}
_queue: queue.Queue[str] = queue.Queue()
_running: dict[str, subprocess.Popen] = {}


# ---------------------------------------------------------------- storage

def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _save(job):
    folder = JOBS / job['id']
    if not folder.is_dir():
        return
    tmp = folder / 'job.json.tmp'
    tmp.write_text(json.dumps(job, indent=2, ensure_ascii=False), encoding='utf-8')
    tmp.replace(folder / 'job.json')


def _update(job_id, **changes):
    with _lock:
        job = _jobs.get(job_id)
        if job is None:
            return None
        job.update(changes)
        _save(job)
        return dict(job)


def _load_jobs():
    """Read all jobs from disk; a job that was running when the server stopped is failed, queued ones run again."""
    JOBS.mkdir(parents=True, exist_ok=True)
    pending = []
    for path in JOBS.glob('*/job.json'):
        try:
            job = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if job.get('status') == 'running':
            job.update(status='error', error='Server wurde während der Auswertung neu gestartet. Bitte erneut hochladen.')
            _save(job)
        _jobs[job['id']] = job
        if job.get('status') == 'queued':
            pending.append(job)
    for job in sorted(pending, key=lambda j: j['created_at']):
        _queue.put(job['id'])


# ---------------------------------------------------------------- worker

def _video_info(path):
    cap = cv2.VideoCapture(str(path))
    try:
        frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        fps = cap.get(cv2.CAP_PROP_FPS) or 0
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        ok = cap.isOpened() and width > 0
    finally:
        cap.release()
    if not ok:
        # OpenCV without the codec: ask FFmpeg
        import imageio_ffmpeg
        try:
            reader = imageio_ffmpeg.read_frames(str(path))
            meta = next(reader)
            reader.close()
        except Exception as exc:
            raise RuntimeError(UNREADABLE) from exc
        width, height = meta['size']
        fps = meta.get('fps') or 30
        frames = int((meta.get('duration') or 0) * fps)
    return dict(frames=frames, fps=fps, width=width, height=height)


def _calibration(job, folder, info):
    """Path of the calibration JSON for this job: a preset from calib/ or a camera model from the camera height."""
    if job['params'].get('calib'):
        return _calib_presets()[job['params']['calib']]
    from blitzer.calibration import Calibration
    width, height = info['width'], info['height']
    if not width or not height:
        raise RuntimeError('Video hat keine lesbare Bildgröße')
    w, h = WIDTH, round(height * WIDTH / width / 2) * 2
    focal = DEFAULT_FOCAL_AT_1920 / 1920 * max(w, h)
    calib = Calibration.from_camera(focal, job['params']['camera_height'], DEFAULT_HORIZON * h, w, h, source=job['filename'])
    path = folder / 'calib.json'
    calib.save(path)
    return path


def _run(job_id):
    job = _jobs[job_id]
    folder = JOBS / job_id
    params = job['params']
    started = time.monotonic()
    _update(job_id, status='running', step=STEPS[1], progress=2, started_at=_now(), eta_s=None)
    try:
        video = folder / job['input']
        info = _video_info(video)
        calib = _calibration(job, folder, info)
        output, report = folder / 'result.mp4', folder / 'report.json'
        for stale in (output, report):
            stale.unlink(missing_ok=True)
        command = [sys.executable, '-u', str(ROOT / 'main.py'), '--source', str(video), '--headless', '--clean',
                   '--width', str(WIDTH), '--output', str(output), '--report', str(report), '--calib', str(calib)]
        if params.get('show_points'):
            command.append('--show-points')
        if params.get('show_standing'):
            command.append('--show-standing')
        if params.get('stabilize'):
            command.append('--stabilize')
        command += ['--stride', str(params.get('stride') or 1)]
        log_path = folder / 'log.txt'
        with log_path.open('w', encoding='utf-8') as log:
            process = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                       text=True, encoding='utf-8', errors='replace',
                                       env={**os.environ, 'PYTHONUNBUFFERED': '1', 'PYTHONIOENCODING': 'utf-8'})
            _running[job_id] = process
            total = max(info['frames'], 1)
            for line in process.stdout:
                log.write(line)
                log.flush()
                match = re.match(r'Processed (\d+) frames$', line.strip())
                if match:
                    share = min(int(match.group(1)) / total, 1.0)
                    progress = 2 + 83 * share
                    elapsed = time.monotonic() - started
                    # the 2nd pass (road grid) and rendering take about a tenth on top
                    remaining = elapsed / max(share, 1e-3) * (1 - share) + elapsed * (0.25 if params.get('show_points') else 0.05)
                    _update(job_id, progress=round(progress, 1), eta_s=round(remaining))
                elif line.startswith('Rendering road grid'):
                    _update(job_id, step=STEPS[3], progress=86)
            code = process.wait()
        _running.pop(job_id, None)
        if _jobs.get(job_id, {}).get('status') != 'running':
            return  # deleted while running
        if code != 0:
            tail = log_path.read_text(encoding='utf-8', errors='replace').strip().splitlines()[-8:]
            raise RuntimeError(_friendly(tail))
        _update(job_id, step=STEPS[2], progress=90, eta_s=5)
        data = json.loads(report.read_text(encoding='utf-8'))
        _update(job_id, step=STEPS[3], progress=94, eta_s=3)
        cars = _snapshots(folder, output, data, video, params['limit'])
        message = None if cars else 'Kein fahrendes Auto gefunden'
        _update(job_id, status='done', progress=100, step='Fertig', eta_s=0, finished_at=_now(), cars=cars,
                message=message, duration_s=round(data['frames'] / data['fps'], 2) if data.get('fps') else None,
                processing_s=round(time.monotonic() - started, 1))
    except Exception as exc:  # noqa: BLE001 - every failure becomes a readable job error
        _running.pop(job_id, None)
        if job_id in _jobs:
            message = str(exc) or exc.__class__.__name__
            _update(job_id, status='error', error=message.splitlines()[0][:300], eta_s=None, finished_at=_now())


def _friendly(tail):
    text = '\n'.join(tail)
    if 'Cannot decode video' in text or 'no readable frames' in text.lower():
        return UNREADABLE
    return 'Auswertung fehlgeschlagen: ' + (tail[-1] if tail else 'unbekannter Fehler')


def _frame_at(video, seconds):
    import imageio_ffmpeg
    done = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-v', 'error', '-ss', f'{max(seconds, 0):.3f}', '-i', str(video),
                           '-frames:v', '1', '-f', 'image2pipe', '-vcodec', 'png', '-'], capture_output=True)
    if done.returncode or not done.stdout:
        return None
    return cv2.imdecode(np.frombuffer(done.stdout, np.uint8), cv2.IMREAD_COLOR)


def _crop(frame, box, scale, top_room):
    x1, y1, x2, y2 = (v * scale for v in box)
    pad_x, pad_y = (x2 - x1) * 0.25, (y2 - y1) * 0.25
    h, w = frame.shape[:2]
    return frame[int(max(0, y1 - pad_y - top_room)):int(min(h, y2 + pad_y)), int(max(0, x1 - pad_x)):int(min(w, x2 + pad_x))]


def _blitz_photo(crop, kmh, limit, seconds):
    """Full-resolution crop with a red info bar below, like a speed camera photo."""
    width = max(crop.shape[1], 480)
    if crop.shape[1] < width:
        crop = cv2.resize(crop, (width, round(crop.shape[0] * width / crop.shape[1])), interpolation=cv2.INTER_CUBIC)
    if crop.shape[1] > 1600:
        crop = cv2.resize(crop, (1600, round(crop.shape[0] * 1600 / crop.shape[1])), interpolation=cv2.INTER_AREA)
    width = crop.shape[1]
    bar_h = max(44, width // 14)
    bar = np.full((bar_h, width, 3), (32, 32, 200), np.uint8)
    scale = bar_h / 52
    minutes, rest = divmod(max(seconds, 0.0), 60)
    text = f'{kmh:.0f} km/h   Limit {limit:g}   {int(minutes)}:{rest:04.1f}'
    cv2.putText(bar, text, (round(14 * scale), round(bar_h * 0.68)), cv2.FONT_HERSHEY_SIMPLEX, 0.9 * scale,
                (255, 255, 255), max(1, round(2 * scale)), cv2.LINE_AA)
    return np.vstack([crop, bar])


def _snapshots(folder, video, data, source=None, limit=None):
    """Blitzerfoto per car and a thumbnail for the history.

    Too fast cars (pass km/h above `limit`) get their photo from the original
    upload at full resolution, in the frame where their box is largest while
    they are above the limit, so the licence plate is readable; the stretch
    above the limit is stored for the red frame in the frontend. Other cars get
    a crop of the result video as before.
    """
    shots = folder / 'snapshots'
    shots.mkdir(exist_ok=True)
    cars = []
    for number, car in enumerate(sorted(data['cars'], key=lambda c: c['t_s']), 1):
        samples = car.pop('samples', None) or []
        stretch = over_stretch(samples, car['kmh'], limit) if limit is not None else None
        name = None
        if stretch is not None:
            moment = blitz_sample(samples, stretch, (data['width'], data['height']))
            car.update(over_from_s=stretch[0], over_to_s=stretch[1], blitz_s=moment[0])
            frame = _frame_at(source, moment[0]) if source is not None else None
            scale = frame.shape[1] / data['width'] if frame is not None else 1.0
            if frame is None or abs(frame.shape[0] / scale - data['height']) > 2:
                frame, scale = _frame_at(video, moment[0]), 1.0  # orientation differs: use the result video
            if frame is not None:
                crop = _crop(frame, moment[2:6], scale, 0)
                if crop.size:
                    name = f'blitz_{number}.jpg'
                    cv2.imwrite(str(shots / name), _blitz_photo(crop, car['kmh'], limit, moment[0]),
                                [cv2.IMWRITE_JPEG_QUALITY, 92])
        frame = _frame_at(video, car['t_s'])
        if frame is not None:
            h, w = frame.shape[:2]
            if name is None:
                # extra room on top for the km/h tag drawn above the car
                crop = _crop(frame, car['box'], 1.0, 50)
                if crop.size:
                    name = f'car_{number}.jpg'
                    cv2.imwrite(str(shots / name), crop, [cv2.IMWRITE_JPEG_QUALITY, 88])
            if number == 1 or car['kmh'] == max(c['kmh'] for c in data['cars']):
                thumb = cv2.resize(frame, (480, round(h * 480 / w)))
                cv2.imwrite(str(folder / 'thumb.jpg'), thumb, [cv2.IMWRITE_JPEG_QUALITY, 80])
        cars.append(dict(car, number=number, snapshot=f'snapshots/{name}' if name else None))
    if not cars:
        frame = _frame_at(video, 0)
        if frame is not None:
            h, w = frame.shape[:2]
            cv2.imwrite(str(folder / 'thumb.jpg'), cv2.resize(frame, (480, round(h * 480 / w))), [cv2.IMWRITE_JPEG_QUALITY, 80])
    return cars


def _worker():
    while True:
        job_id = _queue.get()
        if _jobs.get(job_id, {}).get('status') == 'queued':
            _run(job_id)
        _queue.task_done()


# ---------------------------------------------------------------- helpers for the endpoints

def _calib_presets():
    return {p.relative_to(CALIB).with_suffix('').as_posix(): p for p in sorted(CALIB.rglob('*.json')) if not p.stem.endswith('_lens')}


def _flag(value):
    return str(value).strip().lower() in ('1', 'true', 'on', 'yes', 'ja')


def _base(request: Request):
    public = os.environ.get('PUBLIC_URL')
    return (public.rstrip('/') if public else str(request.base_url).rstrip('/'))


def _file_url(request, job_id, name):
    return f'{_base(request)}/files/{job_id}/{name}' if name else None


def _get(job_id):
    job = _jobs.get(job_id)
    if job is None:
        raise HTTPException(404, 'Auswertung nicht gefunden')
    return job


def _status(job):
    return {k: job.get(k) for k in ('id', 'status', 'progress', 'step', 'eta_s', 'error', 'message', 'filename', 'created_at', 'finished_at')} | {
        'position': _position(job['id']) if job['status'] == 'queued' else None}


def _position(job_id):
    waiting = sorted((j for j in list(_jobs.values()) if j['status'] == 'queued'), key=lambda j: j['created_at'])
    return next((i + 1 for i, j in enumerate(waiting) if j['id'] == job_id), None)


# ---------------------------------------------------------------- endpoints



@app.get('/api/health')
def health():
    return dict(ok=True, queued=sum(j['status'] == 'queued' for j in _jobs.values()), running=len(_running))


@app.get('/api/calibrations')
def calibrations():
    return dict(default=None, calibrations=list(_calib_presets()))


@app.post('/api/jobs', status_code=201)
async def create_job(video: UploadFile = File(...), limit: float = Form(50), show_points: str = Form('false'),
                     show_standing: str = Form('false'), camera_height: float | None = Form(None),
                     calib: str | None = Form(None), stabilize: str = Form('true'), stride: int = Form(DEFAULT_STRIDE)):
    suffix = Path(video.filename or '').suffix.lower()
    if suffix not in EXTENSIONS:
        raise HTTPException(415, f'Dateiformat nicht unterstützt ({suffix or "ohne Endung"}). Erlaubt: mp4, mov, m4v, avi, mkv, webm.')
    if not 5 <= limit <= 300:
        raise HTTPException(422, 'Tempolimit muss zwischen 5 und 300 km/h liegen.')
    if camera_height is not None and not 0.2 <= camera_height <= 30:
        raise HTTPException(422, 'Kamerahöhe muss zwischen 0,2 und 30 m liegen.')
    if not 1 <= stride <= 4:
        raise HTTPException(422, 'stride muss zwischen 1 und 4 liegen.')
    if calib and calib not in _calib_presets():
        raise HTTPException(422, f'Kalibrierung "{calib}" gibt es nicht. Verfügbar: {", ".join(_calib_presets())}')
    job_id = uuid.uuid4().hex[:12]
    folder = JOBS / job_id
    folder.mkdir(parents=True)
    target = folder / f'input{suffix}'
    size = 0
    try:
        with target.open('wb') as out:
            while chunk := await video.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_BYTES:
                    raise HTTPException(413, f'Video ist größer als {MAX_BYTES // 1024 // 1024} MB.')
                out.write(chunk)
        if not size:
            raise HTTPException(422, 'Die hochgeladene Datei ist leer.')
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    job = dict(id=job_id, status='queued', progress=0, step=STEPS[0], eta_s=None, error=None, message=None,
               filename=Path(video.filename).name, input=target.name, size_bytes=size, created_at=_now(), finished_at=None,
               params=dict(limit=limit, show_points=_flag(show_points), show_standing=_flag(show_standing),
                           camera_height=camera_height or DEFAULT_HEIGHT_M, calib=calib or None, stabilize=_flag(stabilize), stride=stride),
               cars=None)
    with _lock:
        _jobs[job_id] = job
        _save(job)
    _queue.put(job_id)
    return {'id': job_id}


@app.get('/api/jobs')
def list_jobs(request: Request):
    items = []
    for job in sorted(list(_jobs.values()), key=lambda j: j['created_at'], reverse=True):
        cars = job.get('cars') or []
        limit = job['params']['limit']
        thumb = (JOBS / job['id'] / 'thumb.jpg').exists()
        items.append(dict(id=job['id'], status=job['status'], filename=job['filename'], created_at=job['created_at'],
                          cars_count=len(cars) if job['status'] == 'done' else None, limit=limit,
                          max_kmh=max((c['kmh'] for c in cars), default=None),
                          over_limit=sum(c['kmh'] > limit for c in cars),
                          thumbnail_url=_file_url(request, job['id'], 'thumb.jpg') if thumb else None))
    return items


@app.get('/api/jobs/{job_id}')
def job_status(job_id: str):
    return _status(_get(job_id))


@app.get('/api/jobs/{job_id}/result')
def job_result(job_id: str, request: Request):
    job = _get(job_id)
    if job['status'] == 'error':
        raise HTTPException(422, job.get('error') or 'Auswertung fehlgeschlagen')
    if job['status'] != 'done':
        raise HTTPException(409, 'Auswertung läuft noch')
    limit = job['params']['limit']
    cars = [dict(id=c['id'], kmh=c['kmh'], t_s=c['t_s'], snapshot_url=_file_url(request, job_id, c.get('snapshot')),
                 over_limit=c['kmh'] > limit, kmh_last=c.get('kmh_last'), kmh_max=c.get('kmh_max'),
                 first_s=c.get('first_s'), last_s=c.get('last_s'),
                 over_from_s=c.get('over_from_s'), over_to_s=c.get('over_to_s'), blitz_s=c.get('blitz_s'))
            for c in job['cars']]
    speeds = [c['kmh'] for c in cars]
    return dict(id=job_id, video_url=_file_url(request, job_id, 'result.mp4'), cars=cars, limit=limit,
                message=job.get('message'), filename=job['filename'], created_at=job['created_at'],
                duration_s=job.get('duration_s'), processing_s=job.get('processing_s'),
                stats=dict(count=len(cars), max_kmh=max(speeds, default=None),
                           avg_kmh=round(sum(speeds) / len(speeds), 1) if speeds else None,
                           over_limit=sum(c['over_limit'] for c in cars)),
                calibration=job['params'].get('calib') or f"Schätzung (Kamerahöhe {job['params']['camera_height']:g} m)")


@app.delete('/api/jobs/{job_id}')
def delete_job(job_id: str):
    _get(job_id)
    with _lock:
        _jobs.pop(job_id, None)
    process = _running.get(job_id)
    if process is not None and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
    shutil.rmtree(JOBS / job_id, ignore_errors=True)
    return dict(deleted=job_id)


@app.get('/files/{job_id}/{name:path}')
def job_file(job_id: str, name: str):
    _get(job_id)
    folder = (JOBS / job_id).resolve()
    path = (folder / name).resolve()
    if folder not in path.parents or not path.is_file() or path.name.startswith('input') or path.suffix not in ('.mp4', '.jpg'):
        raise HTTPException(404, 'Datei nicht gefunden')
    return FileResponse(path, media_type='video/mp4' if path.suffix == '.mp4' else 'image/jpeg')


def main():
    import uvicorn
    host = os.environ.get('HOST', '127.0.0.1')
    port = int(os.environ.get('PORT', 8000))
    print(f'Blitzer-API auf http://{host}:{port}  (Doku: http://{host}:{port}/docs, Daten: {DATA})', flush=True)
    uvicorn.run(app, host=host, port=port, proxy_headers=True, forwarded_allow_ips='*')


if __name__ == '__main__':
    main()
