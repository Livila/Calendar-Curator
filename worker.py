from platform_paths import data_base
import prompts
import project_store
import hashlib
import base64
from contextlib import closing
import http.client
import io
import json
import sqlite3
import os
import sys
import time
from quick_review import quality_score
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
    key = hashlib.sha256((str(path)+signature).encode("utf-8")).hexdigest()
    folder = DATA / "thumbnails"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / (key+".jpg")

def stamp(path):
    s = path.stat()
    return f"{s.st_size}:{s.st_mtime_ns}"

DEFAULT_MODEL = "qwen3-vl:4b"
# Local inference can take several minutes on CPU or during model loading.
INFERENCE_TIMEOUT = 900
MODEL_KEEP_ALIVE = "15m"

def emit(**event):
    print(json.dumps(event), flush=True)

def fingerprint(image):
    small = ImageOps.exif_transpose(image).convert("L").resize((9, 8))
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

def quick_review(folder, year, model=DEFAULT_MODEL):
    # Scan first so dates, thumbnails and file signatures are available.
    run(folder, year, "scan", model)
    root = project_store.local_path(folder)
    db = connect()
    rows = db.execute("SELECT path,stamp FROM photos WHERE missing=0 AND month LIKE ? AND choice != -1 AND quick_score IS NULL",
                      (str(year) + "-%",)).fetchall()
    rows = [(Path(p), sig) for p, sig in rows if project_store.photo_path(p).is_relative_to(root) and Path(p).resolve().is_relative_to(root) and Path(p).is_file()
            and stamp(Path(p)) == sig]
    emit(phase="count", processed=0, failed=0, total=len(rows), remaining=len(rows), percent=0,
         pending=len(rows), pass_type="quick")
    failed = 0
    for i, (path, sig) in enumerate(rows, 1):
        try:
            started = time.monotonic()
            with Image.open(path) as image:
                score = quality_score(image)
            db.execute("UPDATE photos SET quick_score=? WHERE path=? AND stamp=?", (score,str(path),sig))
            db.commit()
            emit(phase="quick_analyzed", seconds=time.monotonic()-started)
        except Exception as exc:
            failed += 1
            emit(error=f"Quick review failed: {path.name}: {exc}")
        emit(phase="count", processed=i-failed, failed=failed, total=len(rows),
             remaining=len(rows)-i, percent=round(100*i/len(rows)),
             pending=len(rows)-i, pass_type="quick")
    db.close()
    emit(phase="quick_finished")

def run(folder, year, mode, model=DEFAULT_MODEL, quick_limit=0):
    if mode == "quick":
        return quick_review(folder, year, model)
    quick_limit = int(quick_limit)
    cache_model = model + "|" + prompts.version(prompts.read(DATA))
    if mode == "analyze":
        try:
            verify_local_model(model)
        except Exception as e:
            print(json.dumps({"error":"Local model check failed: "+str(e)}), flush=True)
            return
    db = connect()
    root = project_store.local_path(folder)
    extensions = project_store.PHOTO_EXTENSIONS
    paths = []
    pending = 0
    available = set()
    emit(phase="counting")
    for path in root.rglob("*"):
        if path.suffix.lower() not in extensions or path.is_symlink() or not path.is_file():
            continue
        if not path.resolve().is_relative_to(root) or path.resolve().is_relative_to(DATA.resolve()):
            continue
        try:
            cached = db.execute("SELECT stamp,month,score,model FROM photos WHERE path=?", (str(path),)).fetchone()
            if cached and cached[0] == stamp(path):
                photo_year = int(cached[1][:4])
            else:
                with Image.open(path) as image:
                    captured = image_date(image, path)[0]
                    photo_year = captured.year
            if photo_year == int(year):
                paths.append(path)
                if mode == "analyze" and not (
                    cached and cached[0] == stamp(path) and
                    cached[2] is not None and matches_model(cached[3], model)
                ):
                    pending += 1
        except (OSError, ValueError, TypeError, Image.DecompressionBombError) as exc:
            emit(error=f"Cannot scan {path.name}: {exc}")
            continue
    if mode == "analyze":
        choices = {p: c for p,c in db.execute("SELECT path,choice FROM photos")}
        paths = [p for p in paths if choices.get(str(p), 0) != -1]
    if mode == "analyze" and quick_limit > 0:
        ranked = {}
        for path in paths:
            row = db.execute("SELECT month,stamp,quick_score FROM photos WHERE path=?", (str(path),)).fetchone()
            if not row or row[1] != stamp(path) or row[2] is None:
                emit(error="Run Quick review first for all photos before limiting deep analysis.")
                db.close()
                return
            ranked.setdefault(row[0], []).append((row[2], str(path), path))
        favorites = [p for p in paths if choices.get(str(p)) == 1]
        paths = []
        for month in sorted(ranked):
            entries = sorted(ranked[month], key=lambda x: (-x[0], x[1]))
            paths.extend(e[2] for e in [e for e in entries if choices.get(e[1], 0) != 1][:quick_limit])
        paths.extend(favorites)
    if mode == "analyze":
        quick_scores = dict(db.execute("SELECT path,quick_score FROM photos"))
        paths.sort(key=lambda p: (choices.get(str(p), 0) == 1,
                                  -(quick_scores.get(str(p)) or 0), str(p)))
    if mode == "analyze":
        pending = sum(1 for path in paths if not (
            (row := db.execute("SELECT stamp,score,model FROM photos WHERE path=?", (str(path),)).fetchone())
            and row[0] == stamp(path) and row[1] is not None and matches_model(row[2], model)))
    total = len(paths)
    emit(phase="count", processed=0, total=total, remaining=total, percent=0,
         pending=pending if mode == "analyze" else None)
    processed = failed = 0
    for index, path in enumerate(paths, 1):
        failure = False
        try:
            key, sig = str(path), stamp(path)
            old = db.execute("SELECT stamp,score,model,fingerprint,missing FROM photos WHERE path=?", (key,)).fetchone()
            if old and old[4] and mode == "analyze":
                with db:
                    db.execute("UPDATE photos SET missing=0 WHERE path=?", (key,))
            # Avoid decoding large HEIC files again when the cached result is current.
            if old and old[0] == sig and old[3] and thumbnail_path(path, sig).exists() and db.execute(
                "SELECT capture_date FROM photos WHERE path=?", (key,)).fetchone()[0]:
                if mode == "scan" or (old[1] is not None and matches_model(old[2], model)):
                    available.add(key)
                    continue
            with Image.open(path) as im:
                date, origin = image_date(im, path)
                if date.year != int(year):
                    continue
                month = date.strftime("%Y-%m")
                thumb = thumbnail_path(path, sig)
                if not thumb.exists():
                    small = ImageOps.exif_transpose(im)
                    small.thumbnail((240,180))
                    small.convert("RGB").save(thumb, "JPEG", quality=82)
                unchanged = old and old[0] == sig
                if unchanged:
                    db.execute("UPDATE photos SET capture_date=?, fingerprint=? WHERE path=?",
                               (date.date().isoformat(), old[3] or fingerprint(im), key))
                else:
                    # Manual choices belong to the path. Only derived data goes stale.
                    db.execute("""
                        INSERT INTO photos(path,stamp,month,date_source,capture_date,fingerprint)
                        VALUES(?,?,?,?,?,?)
                        ON CONFLICT(path) DO UPDATE SET stamp=excluded.stamp, month=excluded.month,
                            date_source=excluded.date_source, capture_date=excluded.capture_date,
                            fingerprint=excluded.fingerprint, score=NULL, description=NULL,
                            reason=NULL, model=NULL, quick_score=NULL
                    """, (key, sig, month, origin, date.date().isoformat(), fingerprint(im)))
                db.commit()
                available.add(key)
                if unchanged and (mode == "scan" or (old[1] is not None and matches_model(old[2], model))):
                    continue
                if mode == "analyze":
                    emit(phase="analyzing", file=path.name)
                    started = time.monotonic()
                    im.thumbnail((1400,1400))
                    preview = ImageOps.exif_transpose(im)
                    score, desc, reason = local_score(preview, model)
                    db.execute("UPDATE photos SET score=?,description=?,reason=?,model=? WHERE path=?", (score,desc,reason,cache_model,key))
                    db.commit()
                    emit(phase="analyzed", seconds=round(time.monotonic()-started, 1))
            print(json.dumps({"progress":str(path)}), flush=True)
        except TimeoutError:
            failure = True
            emit(error=f"Local Ollama request timed out after {INFERENCE_TIMEOUT}s. Analysis stopped; completed results are saved. Check Ollama and resume.")
            db.close()
            return
        except ConnectionError as e:
            failure = True
            emit(error="Local Ollama connection failed. Analysis stopped; check Ollama and resume. " + str(e))
            db.close()
            return
        except (OSError, RuntimeError) as e:
            failure = True
            print(json.dumps({"error":str(path)+": "+str(e)}), flush=True)
        except Exception as e:
            failure = True
            print(json.dumps({"error":str(path)+": "+str(e)}), flush=True)
        finally:
            if failure: failed += 1
            else: processed += 1
            handled = processed + failed
            emit(phase="count", processed=processed, failed=failed, total=total,
                 remaining=total-handled, percent=round(100*handled/total) if total else 0)
    if mode == "scan":
        # Reconcile only the completed scan's folder and year. Keep decisions for returning files.
        changes = []
        unavailable = 0
        for key, missing in db.execute("SELECT path,missing FROM photos WHERE month LIKE ?",
                                       (f"{year}-%",)):
            if not Path(key).is_relative_to(root):
                continue
            absent = int(key not in available)
            unavailable += absent
            if absent != missing:
                changes.append((absent, key))
        with db:
            db.executemany("UPDATE photos SET missing=? WHERE path=?", changes)
        if unavailable:
            emit(unavailable=unavailable)
    db.close()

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



