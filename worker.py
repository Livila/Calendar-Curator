from platform_paths import data_base
import prompts
import project_store
import hashlib
from heapq import nsmallest
from itertools import islice
from typing import NamedTuple
import base64
from contextlib import closing
import http.client
import io
import json
import sqlite3
import os
import sys
import time
from quick_review import score_gray
from tempfile import NamedTemporaryFile
from datetime import datetime
from pathlib import Path
from PIL import Image, ImageOps
import pillow_heif
pillow_heif.register_heif_opener()

DEFAULT_DATA = data_base(__file__) / "data"
DATA = Path(os.environ.get("CALENDAR_CURATOR_DATA", str(DEFAULT_DATA)))

BASE_COLUMNS = {
    "path": "TEXT PRIMARY KEY", "stamp": "TEXT", "month": "TEXT", "date_source": "TEXT",
    "score": "INTEGER", "description": "TEXT", "reason": "TEXT", "choice": "INTEGER DEFAULT 0",
}
EXTRA_COLUMNS = {
    "fingerprint": "TEXT", "model": "TEXT", "quick_score": "REAL", "capture_date": "TEXT",
    "missing": "INTEGER NOT NULL DEFAULT 0",
}


PHOTO_INDEXES = {
    "photos_visible_month": "month, score DESC, path",
    "photos_visible_date": "capture_date",
}


def connect(folder=None):
    folder = Path(folder) if folder is not None else DATA
    folder = project_store.local_path(folder)
    project_store.check_files(folder)
    folder.mkdir(exist_ok=True)
    path = folder / "calendar.db"
    db = sqlite3.connect(path, timeout=15)
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        columns = {row[1] for row in db.execute("PRAGMA table_info(photos)")}
        indexes = {row[1] for row in db.execute("PRAGMA index_list(photos)")}
        upgrade = not EXTRA_COLUMNS.keys() <= columns or not PHOTO_INDEXES.keys() <= indexes
        if not columns:
            if db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
                raise ValueError("Unrecognized calendar database.")
            fields = ", ".join(f"{key} {spec}" for key, spec in (BASE_COLUMNS | EXTRA_COLUMNS).items())
            db.execute(f"CREATE TABLE photos ({fields})")
        elif not BASE_COLUMNS.keys() <= columns:
            raise ValueError("Incomplete photos table. Restore a project backup.")
        elif upgrade:
            # SQLite backup includes committed WAL data. A failed backup cancels the upgrade.
            backups = folder / "backups"
            backups.mkdir(exist_ok=True)
            backup = backups / datetime.now().strftime("calendar-%Y%m%d-%H%M%S-%f.db")
            backup.touch(exist_ok=False)
            with closing(sqlite3.connect(backup)) as target:
                db.backup(target)
        if upgrade:
            with db:
                db.execute("BEGIN IMMEDIATE")
                columns = {row[1] for row in db.execute("PRAGMA table_info(photos)")}
                for name, spec in EXTRA_COLUMNS.items():
                    if name not in columns:
                        db.execute(f"ALTER TABLE photos ADD COLUMN {name} {spec}")
                for name, fields in PHOTO_INDEXES.items():
                    db.execute(f"CREATE INDEX IF NOT EXISTS {name} ON photos ({fields}) WHERE missing=0")
        db.execute("PRAGMA journal_mode=WAL")
        return db
    except Exception:
        db.close()
        raise


def thumbnail_path(path, signature):
    (DATA / "thumbnails").mkdir(parents=True, exist_ok=True)
    return _thumbnail_file(path, signature)


def _thumbnail_file(path, signature, *, project=None):
    key = hashlib.sha256((str(path)+signature).encode("utf-8")).hexdigest()
    return (DATA if project is None else project) / "thumbnails" / (key+".jpg")

def stamp(path):
    return _signature(path.stat())


def _signature(info):
    return f"{info.st_size}:{info.st_mtime_ns}"

DEFAULT_MODEL = "qwen3-vl:4b"
# Local inference can take several minutes on CPU or during model loading.
INFERENCE_TIMEOUT = 900
MODEL_KEEP_ALIVE = "15m"

def emit(**event):
    print(json.dumps(event), flush=True)

def fingerprint(image):
    return _fingerprint_gray(ImageOps.exif_transpose(image).convert("L"))


def _fingerprint_gray(gray):
    small = gray.resize((9, 8))
    pixels = small.tobytes()
    value = 0
    for y in range(8):
        for x in range(8):
            value = (value << 1) | (pixels[y*9+x] > pixels[y*9+x+1])
    return f"{value:016x}"

def near_duplicate(a, b, threshold=5):
    if not a or not b:
        return False
    return (int(a, 16) ^ int(b, 16)).bit_count() <= threshold

def _ollama_request(endpoint, payload=None, timeout=15):
    # Direct connection only. Never follow redirects or use proxy settings.
    conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=timeout)
    try:
        if payload is None:
            conn.request("GET", endpoint)
        else:
            conn.request("POST", endpoint, json.dumps(payload), {"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f"Local Ollama returned {response.status} for {endpoint}")
        result = json.loads(response.read())
        if not isinstance(result, dict):
            raise RuntimeError("Invalid local Ollama response")
        return result
    finally:
        conn.close()


def _local_candidate(model, info):
    return (isinstance(model, str) and bool(model.strip()) and "cloud" not in model.lower()
            and not info.get("remote_model") and not info.get("remote_host"))


def verify_local_model(model=DEFAULT_MODEL):
    if not _local_candidate(model, {}):
        raise RuntimeError("Cloud or unnamed models are disabled")
    info = _ollama_request("/api/show", {"model": model})
    metadata = info.get("model_info")
    if not _local_candidate(model, info) or not isinstance(metadata, dict) or not metadata:
        raise RuntimeError("Refusing model without local model metadata")


def _chat(body):
    # A model tag can be changed while a long analysis is in progress.
    verify_local_model(body["model"])
    response = _ollama_request("/api/chat", body, INFERENCE_TIMEOUT)
    return json.loads(response["message"]["content"])


def matches_model(stored, model):
    # Preserve the prompt hash of the result while reusing previously reviewed scores.
    return bool(stored) and (stored == model or stored.startswith(model + "|"))

def local_score(image, model=DEFAULT_MODEL, prompt=None):
    buf = io.BytesIO()
    image.thumbnail((1024, 1024))
    image.convert("RGB").save(buf, "JPEG", quality=85)
    schema = {"type":"object","properties":{"score":{"type":"integer","minimum":0,"maximum":10},"description":{"type":"string"},"reason":{"type":"string"}},"required":["score","description","reason"]}
    body = {"model":model,"stream":False,"think":False,"keep_alive":MODEL_KEEP_ALIVE,"format":schema,"options":{"temperature":0},"messages":[{"role":"user","content":(prompt or prompts.read(DATA)) + " Return a score from 0 to 10, a brief description and a reason. Follow the required JSON schema.","images":[base64.b64encode(buf.getvalue()).decode()]}]}
    result = _chat(body)
    score = int(result["score"])
    if not 0 <= score <= 10:
        raise ValueError("Invalid score")
    return score, str(result["description"]), str(result["reason"])


def image_date(image, path):
    exif = image.getexif()
    try:
        nested = exif.get_ifd(34665) or {}
    except (AttributeError, KeyError, TypeError):
        nested = {}
    for value in (nested.get(36867), exif.get(36867), exif.get(306)):
        try:
            return datetime.strptime(str(value)[:19], "%Y:%m:%d %H:%M:%S"), "EXIF"
        except ValueError:
            pass
    return datetime.fromtimestamp(path.stat().st_mtime), "Modified"


class CachedPhoto(NamedTuple):
    stamp: str
    month: str
    capture_date: str | None
    fingerprint: str | None
    choice: int
    score: int | None
    model: str | None
    quick_score: float | None
    missing: int


class Candidate(NamedTuple):
    path: Path
    signature: str
    cached: CachedPhoto | None
    choice: int

    def complete(self):
        return bool(self.cached and self.cached.fingerprint and self.cached.capture_date)

    def needs_quick(self):
        return self.choice != -1 and (not self.cached or self.cached.quick_score is None)

    def needs_analysis(self, model):
        return not (self.cached and self.cached.score is not None
                    and matches_model(self.cached.model, model))

    def rank(self):
        score = self.cached.quick_score if self.cached else None
        return (self.choice == 1, -(score or 0), str(self.path))


def photo_files(root):
    # Reuse directory entry metadata, especially on Windows. Do not descend into
    # project caches, symbolic links or redirected directories such as junctions.
    project = DATA.resolve()
    folders = [root]
    while folders:
        folder = folders.pop()
        try:
            if folder.is_relative_to(project) or folder.resolve() != folder:
                continue
            with os.scandir(folder) as entries:
                for entry in entries:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            folders.append(Path(entry.path))
                        elif (os.path.splitext(entry.name)[1].lower() in project_store.PHOTO_EXTENSIONS
                              and entry.is_file(follow_symlinks=False)):
                            info = entry.stat(follow_symlinks=False)
                            yield Path(entry.path), _signature(info)
                    except OSError as exc:
                        emit(error=f"Cannot scan {entry.name}: {exc}")
        except (OSError, RuntimeError) as exc:
            emit(error=f"Cannot scan folder {folder}: {exc}")


def inventory(db, root, year, mode):
    files = photo_files(root)
    while batch := list(islice(files, 400)):
        keys = [str(path) for path, _ in batch]
        placeholders = ",".join("?" for _ in keys)
        rows = db.execute(
            "SELECT path,stamp,month,capture_date,fingerprint,choice,score,model,quick_score,missing "
            f"FROM photos WHERE path IN ({placeholders})", keys)
        records = {key: CachedPhoto(*values) for key, *values in rows}
        for (path, signature), key in zip(batch, keys):
            old = records.get(key)
            choice = old.choice if old else 0
            if mode == "analyze" and choice == -1:
                continue
            try:
                cached = old if old and old.stamp == signature else None
                if cached:
                    if not cached.month.startswith(f"{year}-"):
                        continue
                elif mode == "analyze":
                    # Ranked analysis needs year membership before limiting candidates.
                    with _open_original(Candidate(path, signature, None, choice)) as image:
                        if image_date(image, path)[0].year != year:
                            continue
                yield Candidate(path, signature, cached, choice)
            except (OSError, ValueError, TypeError, Image.DecompressionBombError) as exc:
                emit(error=f"Cannot scan {path.name}: {exc}")


def analysis_queue(candidates, limit):
    if not limit:
        return sorted(candidates, key=Candidate.rank)
    # Keep only the best N non-favorites per month. Favorites don't use a slot.
    months = {}
    favorites = []
    for item in candidates:
        if not item.cached or item.cached.quick_score is None:
            raise ValueError("Run Quick review first for all photos before limiting deep analysis.")
        if item.choice == 1:
            favorites.append(item)
        else:
            months.setdefault(item.cached.month, []).append(item)
    for group in months.values():
        favorites.extend(nsmallest(limit, group, key=Candidate.rank))
    return sorted(favorites, key=Candidate.rank)


def _open_original(item):
    path = item.path
    if path.is_symlink() or path.resolve() != path or stamp(path) != item.signature:
        raise ValueError("Photo changed during processing. Rescan to update.")
    return Image.open(path)


def _save_thumbnail(image, thumb):
    image.thumbnail((240, 180))
    # A stopped worker must never leave a partial JPEG at a valid cache key.
    handle = NamedTemporaryFile(dir=thumb.parent, delete=False)
    temp = Path(handle.name)
    try:
        with handle:
            image.convert("RGB").save(handle, "JPEG", quality=82)
        temp.replace(thumb)
    finally:
        temp.unlink(missing_ok=True)


def _metadata(item, image, captured, origin, thumb, score_quick):
    """Reuse the same oriented pixels for thumbnail, dHash and quick review."""
    cached = item.cached
    fp = cached.fingerprint if cached else None
    quick = cached.quick_score if cached else None
    needs_thumb = not thumb.is_file()
    if not fp or score_quick or needs_thumb:
        oriented = ImageOps.exif_transpose(image)
        if not fp or score_quick:
            gray = oriented.convert("L")
            if not fp:
                fp = _fingerprint_gray(gray)
            if score_quick:
                quick = score_gray(gray)
        if needs_thumb:
            _save_thumbnail(oriented, thumb)
    if cached and cached.capture_date and cached.fingerprint and not score_quick and not cached.missing:
        return None
    return (str(item.path), item.signature, captured.strftime("%Y-%m"), origin,
            captured.date().isoformat(), fp, quick)


def _save_metadata(db, rows):
    if not rows:
        return
    # Keep manual choices, and invalidate derived scores only on a changed file.
    with db:
        db.executemany("""
            INSERT INTO photos(path,stamp,month,date_source,capture_date,fingerprint,quick_score)
            VALUES(?,?,?,?,?,?,?)
            ON CONFLICT(path) DO UPDATE SET stamp=excluded.stamp, month=excluded.month,
                date_source=excluded.date_source, capture_date=excluded.capture_date,
                fingerprint=excluded.fingerprint, quick_score=excluded.quick_score, missing=0,
                score=CASE WHEN photos.stamp=excluded.stamp THEN photos.score END,
                description=CASE WHEN photos.stamp=excluded.stamp THEN photos.description END,
                reason=CASE WHEN photos.stamp=excluded.stamp THEN photos.reason END,
                model=CASE WHEN photos.stamp=excluded.stamp THEN photos.model END
        """, rows)


def _reconcile(db, root, year, available):
    # Reconcile only the completed scan's folder and year. Keep decisions for returning files.
    changes = []
    unavailable = 0
    for key, missing in db.execute("SELECT path,missing FROM photos WHERE month BETWEEN ? AND ?",
                                   (f"{year}-01", f"{year}-12")):
        if not Path(key).is_relative_to(root):
            continue
        absent = int(key not in available)
        unavailable += absent
        if absent != missing:
            changes.append((absent, key))
    if changes:
        with db:
            db.executemany("UPDATE photos SET missing=? WHERE path=?", changes)
    if unavailable:
        emit(unavailable=unavailable)


def progress_text(event):
    """Show file checks separately from year matches when dates are still being read."""
    total, remaining = event["total"], event["remaining"]
    outside = event.get("outside", 0)
    if outside:
        message = f"Checked {total - remaining}/{total} \u00b7 Other years {outside}"
    else:
        message = f"Processed {event['processed']}/{total}"
    if event.get("failed"):
        message += f" \u00b7 Failed {event['failed']}"
    return message + f" \u00b7 Remaining {remaining} \u00b7 {event['percent']}%"


def _scan(db, root, year, candidates, quick):
    items = list(candidates)
    total = len(items)
    pending = sum(item.needs_quick() for item in items) if quick else None
    available = set()
    rows = []
    timings = []
    failed = outside = 0

    def checkpoint(checked):
        # Do not hold a SQLite writer lock while decoding photos. Only report
        # completed progress after the corresponding scores have been committed.
        _save_metadata(db, rows)
        rows.clear()
        for seconds in timings:
            emit(phase="quick_analyzed", seconds=seconds)
        timings.clear()
        emit(phase="count", processed=checked-failed-outside, failed=failed, outside=outside,
             total=total, remaining=total-checked, percent=round(100*checked/total) if total else 100,
             pending=pending, pass_type="quick" if quick else "scan")

    checkpoint(0)
    last_flush = time.monotonic()
    for checked, item in enumerate(items, 1):
        started = time.monotonic()
        score_quick = quick and item.needs_quick()
        if score_quick:
            pending -= 1
        thumb = _thumbnail_file(item.path, item.signature)
        try:
            if not score_quick and item.complete() and thumb.is_file():
                available.add(str(item.path))
            else:
                with _open_original(item) as image:
                    captured, origin = image_date(image, item.path)
                    if captured.year != year:
                        outside += 1
                    else:
                        row = _metadata(item, image, captured, origin, thumb, score_quick)
                        if row:
                            rows.append(row)
                        available.add(str(item.path))
                        if score_quick:
                            timings.append(time.monotonic() - started)
        except Exception as exc:
            failed += 1
            emit(error=f"Cannot scan {item.path.name}: {exc}")
        if checked == total or checked % 32 == 0 or time.monotonic() - last_flush >= 0.25:
            checkpoint(checked)
            last_flush = time.monotonic()
    _reconcile(db, root, year, available)
    if quick:
        emit(phase="quick_finished")


def _analyze_photo(db, item, year, model, cache_model):
    key = str(item.path)
    thumb = _thumbnail_file(item.path, item.signature)
    needs_analysis = item.needs_analysis(model)
    if not needs_analysis and item.complete() and thumb.is_file():
        if item.cached.missing:
            with db:
                db.execute("UPDATE photos SET missing=0 WHERE path=?", (key,))
        return
    with _open_original(item) as image:
        if not item.complete() or item.cached.missing or not thumb.is_file():
            captured, origin = image_date(image, item.path)
            if captured.year != year:
                return
            row = _metadata(item, image, captured, origin, thumb, False)
            if row:
                _save_metadata(db, [row])
        if not needs_analysis:
            return
        emit(phase="analyzing", file=item.path.name)
        started = time.monotonic()
        image.thumbnail((1400, 1400))
        preview = ImageOps.exif_transpose(image)
    score, desc, reason = local_score(preview, model)
    with db:
        db.execute("UPDATE photos SET score=?,description=?,reason=?,model=? WHERE path=? AND stamp=?",
                   (score, desc, reason, cache_model, key, item.signature))
    emit(phase="analyzed", seconds=time.monotonic()-started)
    emit(progress=key)


def _analyze(db, year, candidates, model, quick_limit):
    try:
        paths = analysis_queue(candidates, quick_limit)
    except ValueError as exc:
        emit(error=str(exc))
        return
    cache_model = model + "|" + prompts.version(prompts.read(DATA))
    total = len(paths)
    pending = sum(item.needs_analysis(model) for item in paths)
    emit(phase="count", processed=0, total=total, remaining=total,
         percent=0 if total else 100, pending=pending)
    failed = 0
    last_flush = time.monotonic()
    for handled, item in enumerate(paths, 1):
        try:
            _analyze_photo(db, item, year, model, cache_model)
        except TimeoutError:
            emit(error=f"Local Ollama request timed out after {INFERENCE_TIMEOUT}s. Analysis stopped; completed results are saved. Check Ollama and resume.")
            return
        except ConnectionError as exc:
            emit(error="Local Ollama connection failed. Analysis stopped; check Ollama and resume. " + str(exc))
            return
        except Exception as exc:
            failed += 1
            emit(error=f"{item.path}: {exc}")
        if (handled == total or item.needs_analysis(model) or handled % 32 == 0
                or time.monotonic() - last_flush >= 0.25):
            emit(phase="count", processed=handled-failed, failed=failed, total=total,
                 remaining=total-handled, percent=round(100*handled/total), pending=pending)
            last_flush = time.monotonic()


def run(folder, year, mode, model=DEFAULT_MODEL, quick_limit=0):
    year = int(year)
    root = project_store.local_path(folder)
    if not root.is_dir():
        raise ValueError("Choose an existing photo folder.")
    if mode == "analyze":
        try:
            verify_local_model(model)
        except Exception as exc:
            emit(error=f"Local model check failed: {exc}")
            return
    emit(phase="counting")
    with closing(connect()) as db:
        (DATA / "thumbnails").mkdir(exist_ok=True)
        candidates = inventory(db, root, year, mode)
        if mode == "analyze":
            _analyze(db, year, candidates, model, int(quick_limit))
        else:
            _scan(db, root, year, candidates, mode == "quick")


def list_models():
    try:
        models = _ollama_request("/api/tags", timeout=10).get("models", [])
        emit(models=[m["name"] for m in models if _local_candidate(m.get("name"), m)])
    except Exception as exc:
        emit(error=str(exc))


def test_prompt(path, model, prompt):
    with Image.open(project_store.local_path(path)) as image:
        return local_score(ImageOps.exif_transpose(image), model, prompt)

def compare_month(paths, model=DEFAULT_MODEL):
    if not 2 <= len(paths) <= 5:
        raise ValueError("Compare between 2 and 5 photos.")
    images = []
    for path in paths:
        with Image.open(project_store.local_path(path)) as image:
            preview = ImageOps.exif_transpose(image).convert("RGB")
            preview.thumbnail((768,768))
            buf = io.BytesIO()
            preview.save(buf, "JPEG", quality=85)
            images.append(base64.b64encode(buf.getvalue()).decode())
    schema = {"type":"object","properties":{
        "ranking":{"type":"array","items":{"type":"integer"}},
        "reason":{"type":"string"}},"required":["ranking","reason"]}
    body = {"model":model,"stream":False,"think":False,"format":schema,
            "messages":[{"role":"user","content":prompts.read(DATA) +
            " Compare these images in order, numbered from 1. Rank all image numbers from best to worst for a varied calendar. Explain your choices briefly.",
            "images":images}]}
    result = _chat(body)
    if sorted(result["ranking"]) != list(range(1, len(paths)+1)):
        raise ValueError("Invalid comparison ranking")
    return result


if __name__ == "__main__":
    if sys.argv[1:2] == ["--prompt-test"]:
        try:
            print(json.dumps({"result":test_prompt(sys.argv[2],sys.argv[3],sys.argv[4])}),flush=True)
        except Exception as exc: print(json.dumps({"error":str(exc)}),flush=True)
    elif sys.argv[1:2] == ["--compare"]:
        try:
            print(json.dumps({"result":compare_month(sys.argv[3:],sys.argv[2])}),flush=True)
        except Exception as exc: print(json.dumps({"error":str(exc)}),flush=True)
    elif sys.argv[1:] == ["--models"]:
        list_models()
    else:
        run(*sys.argv[1:6])



