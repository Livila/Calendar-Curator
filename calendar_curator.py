import argparse
import base64
import csv
import io
import json
import logging
from logging.handlers import RotatingFileHandler
import shutil
import http.client
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageOps

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:
    pass


def photo_date(path, image):
    exif = image.getexif()
    try:
        nested = exif.get_ifd(34665)
    except (AttributeError, KeyError, TypeError):
        nested = {}
    for value in (nested.get(36867), exif.get(36867), exif.get(306)):
        if value:
            try:
                return datetime.strptime(str(value)[:19], '%Y:%m:%d %H:%M:%S'), 'EXIF'
            except ValueError:
                pass
    return datetime.fromtimestamp(path.stat().st_mtime), 'file modified'


def preview_and_hash(image):
    image = ImageOps.exif_transpose(image).convert('RGB')
    small = image.convert('L').resize((9, 8))
    pixels = list(small.getdata())
    bits = 0
    for y in range(8):
        for x in range(8):
            bits = (bits << 1) | (pixels[y * 9 + x] > pixels[y * 9 + x + 1])
    image.thumbnail((1024, 1024))
    buf = io.BytesIO()
    image.save(buf, format='JPEG', quality=85)
    return base64.b64encode(buf.getvalue()).decode(), bits


def assess(preview, model):
    schema = {'type': 'object', 'properties': {
        'score': {'type': 'integer', 'minimum': 0, 'maximum': 10},
        'description': {'type': 'string'}, 'reason': {'type': 'string'}},
        'required': ['score', 'description', 'reason']}
    prompt = ('Evaluate this photo for a personal family memory calendar. '
              'Score 0-10 for calendar suitability using visible sharpness, exposure, '
              'composition and memorable moments. Attractive everyday moments, people, '
              'places and celebrations can all qualify. Penalize accidental shots, '
              'screenshots, documents and severe blur. Do not infer identities or '
              'personal significance. Give a brief description and reason.')
    body = {'model': model, 'stream': False, 'format': schema,
            'options': {'temperature': 0}, 'messages': [
                {'role': 'user', 'content': prompt, 'images': [preview]}]}
    # Only use models with local metadata on the loopback server.
    if 'cloud' in model.lower():
        raise ValueError('Cloud models are disabled')
    conn = http.client.HTTPConnection('127.0.0.1', 11434, timeout=300)
    try:
        conn.request('POST', '/api/show', json.dumps({'model': model}),
                     {'Content-Type': 'application/json'})
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError('Local model not available')
        info = json.loads(response.read())
        if info.get('remote_model') or info.get('remote_host') or not info.get('model_info'):
            raise RuntimeError('Refusing model without local metadata')
        conn.request('POST', '/api/chat', json.dumps(body),
                     {'Content-Type': 'application/json'})
        response = conn.getresponse()
        raw = response.read()
        if response.status != 200:
            raise RuntimeError(f'Ollama returned {response.status}')
        result = json.loads(raw)
    finally:
        conn.close()
    answer = json.loads(result['message']['content'])
    score = int(answer['score'])
    if not 0 <= score <= 10:
        raise ValueError('Invalid score')
    return score, answer['description'], answer['reason']


def setup_logging():
    log_dir = Path(__file__).resolve().parent / "logs"
    log_dir.mkdir(exist_ok=True)
    logger = logging.getLogger("calendar_curator")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = RotatingFileHandler(log_dir / "calendar_curator.log",
                                      maxBytes=2 * 1024 * 1024, backupCount=3,
                                      encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", datefmt="%Y-%m-%d %H:%M:%S"))
        logger.addHandler(handler)
    return logger

def main():
    parser = argparse.ArgumentParser(
        description='Create monthly photo shortlists using local Ollama. Originals stay unchanged.',
        epilog=r'Example: py calendar_curator.py "D:\Photos" "D:\CalendarSelections" --year 2026 --per-month 3')
    parser.add_argument('source', type=Path, help='Photo folder to scan, including subfolders.')
    parser.add_argument('output', nargs='?', type=Path, help='New folder for selected copies and review.csv. Defaults to a timestamped folder in the current directory.')
    parser.add_argument('--year', type=int, default=datetime.now().year, help='Capture year to include. Defaults to the current year.')
    parser.add_argument('--per-month', type=int, default=5, help='Maximum number of selected photos per month. Default: 5.')
    parser.add_argument('--model', nargs='?', const='qwen3-vl:4b', default='qwen3-vl:4b', help='Locally installed Ollama vision model. Default: qwen3-vl:4b.')
    args = parser.parse_args()
    args.model = (args.model or '').strip() or 'qwen3-vl:4b'
    source = args.source.resolve()
    if args.output is None:
        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        output = Path.cwd() / ("CalendarSelections_" + stamp)
        suffix = 1
        while output.exists():
            output = Path.cwd() / f"CalendarSelections_{stamp}_{suffix}"
            suffix += 1
        output = output.resolve()
    else:
        output = args.output.resolve()
    if not source.is_dir() or output == source or source in output.parents:
        parser.error('Choose an existing source and an output outside it.')
    if output.exists() or args.per_month < 1:
        parser.error('Output must be new and per-month must be positive.')
    output.mkdir(parents=True)
    print("Output folder:", output, flush=True)
    rows = []
    log = logging.getLogger("calendar_curator")
    log.info("Analysis started year=%s per_month=%s model=%s", args.year, args.per_month, args.model)
    extensions = {'.jpg', '.jpeg', '.png', '.webp', '.heic', '.heif', '.tif', '.tiff'}
    for path in sorted(source.rglob('*')):
        if not path.is_file() or path.suffix.lower() not in extensions:
            continue
        try:
            with Image.open(path) as image:
                date, date_source = photo_date(path, image)
                if date.year != args.year:
                    continue
                preview, fingerprint = preview_and_hash(image)
            print('Reviewing', path, flush=True)
            score, description, reason = assess(preview, args.model)
            log.info('Photo %d analyzed month=%s score=%d', len(rows)+1, date.strftime('%Y-%m'), score)
            rows.append(dict(path=str(path), month=date.strftime('%Y-%m'),
                date=date.isoformat(), date_source=date_source, score=score,
                description=description, reason=reason, fingerprint=fingerprint,
                status='not selected', copy=''))
        except Exception as exc:
            log.warning('Photo skipped index=%d error_type=%s', len(rows)+1, type(exc).__name__)
            print('Skipped', path, str(exc), flush=True)
            rows.append(dict(path=str(path), status='error', reason=str(exc)))
    chosen = {}
    for row in sorted((r for r in rows if 'score' in r),
                      key=lambda r: (-r['score'], r['date'], r['path'])):
        month = row['month']
        selected = chosen.setdefault(month, [])
        if any((row['fingerprint'] ^ other).bit_count() <= 5 for other in selected):
            row['status'] = 'possible duplicate'
        elif len(selected) < args.per_month:
            folder = output / month
            folder.mkdir(exist_ok=True)
            original = Path(row['path'])
            destination = folder / (str(len(selected) + 1).zfill(2) + '_' + original.name)
            shutil.copy2(original, destination)
            selected.append(row['fingerprint'])
            row['status'] = 'selected'
            row['copy'] = str(destination)
    fields = ['month', 'date', 'date_source', 'score', 'status', 'description',
              'reason', 'path', 'copy']
    with (output / 'review.csv').open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)
    log.info('Review complete processed=%d selected=%d errors=%d', len(rows), sum(r.get('status') == 'selected' for r in rows), sum(r.get('status') == 'error' for r in rows))
    print('Finished. Review', output / 'review.csv')


if __name__ == '__main__':
    import time

    started = datetime.now().astimezone()
    log = setup_logging()
    log.info("Run started")
    timer = time.perf_counter()
    print(f"Start time: {started:%Y-%m-%d %H:%M:%S %Z}", flush=True)
    try:
        main()
    except KeyboardInterrupt:
        log.warning("Interrupted by user")
        raise
    except Exception as exc:
        log.error("Run failed error_type=%s", type(exc).__name__)
        raise
    finally:
        elapsed = time.perf_counter() - timer
        hours, remainder = divmod(int(elapsed), 3600)
        minutes, seconds = divmod(remainder, 60)
        log.info("Run ended duration_seconds=%.2f", elapsed)
        print(f"Duration: {hours:02d}:{minutes:02d}:{seconds:02d}", flush=True)




