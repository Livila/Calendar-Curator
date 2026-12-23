from platform_paths import data_base
import prompts
import hashlib
import base64
import csv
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

def connect():
    DATA.mkdir(exist_ok=True)
    db = sqlite3.connect(DATA / "calendar.db", timeout=15)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("CREATE TABLE IF NOT EXISTS photos (path TEXT PRIMARY KEY, stamp TEXT, month TEXT, date_source TEXT, score INTEGER, description TEXT, reason TEXT, choice INTEGER DEFAULT 0)")
    columns = {row[1] for row in db.execute("PRAGMA table_info(photos)")}
    for name in ("fingerprint", "model", "quick_score", "capture_date"):
        if name not in columns:
            db.execute(f"ALTER TABLE photos ADD COLUMN {name} " + ("REAL" if name == "quick_score" else "TEXT"))
    db.commit()
    return db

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

def verify_local_model(model=DEFAULT_MODEL):
    if not model or "cloud" in model.lower():
        raise RuntimeError("Cloud models are disabled")
    conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=15)
    try:
        conn.request("POST", "/api/show", json.dumps({"model":model}), {"Content-Type":"application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError("Local model not available")
        info = json.loads(response.read())
        if info.get("remote_model") or info.get("remote_host") or not info.get("model_info"):
            raise RuntimeError("Refusing model without local model metadata")
    finally:
        conn.close()

def matches_model(stored, model):
    # Preserve the prompt hash of the result while reusing previously reviewed scores.
    return bool(stored) and (stored == model or stored.startswith(model + "|"))

def local_score(image, model=DEFAULT_MODEL, prompt=None):
    buf = io.BytesIO()
    image.thumbnail((1024, 1024))
    image.convert("RGB").save(buf, "JPEG", quality=85)
    schema = {"type":"object","properties":{"score":{"type":"integer","minimum":0,"maximum":10},"description":{"type":"string"},"reason":{"type":"string"}},"required":["score","description","reason"]}
    body = {"model":model,"stream":False,"think":False,"keep_alive":MODEL_KEEP_ALIVE,"format":schema,"options":{"temperature":0},"messages":[{"role":"user","content":(prompt or prompts.read(DATA)) + " Return a score from 0 to 10, a brief description and a reason. Follow the required JSON schema.","images":[base64.b64encode(buf.getvalue()).decode()]}]}
    conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=INFERENCE_TIMEOUT)
    try:
        conn.request("POST", "/api/chat", json.dumps(body), {"Content-Type":"application/json"})
        response = conn.getresponse()
        raw = response.read()
        if response.status != 200:
            raise RuntimeError(f"Ollama returned {response.status}: {raw[:300]!r}")
        result = json.loads(json.loads(raw)["message"]["content"])
        score = int(result["score"])
        if not 0 <= score <= 10:
            raise ValueError("Invalid score")
        return score, str(result["description"]), str(result["reason"])
    finally:
        conn.close()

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
    root = Path(folder).resolve()
    db = connect()
    rows = db.execute("SELECT path,stamp FROM photos WHERE month LIKE ? AND quick_score IS NULL",
                      (str(year) + "-%",)).fetchall()
    rows = [(Path(p), sig) for p, sig in rows if Path(p).is_relative_to(root) and Path(p).is_file()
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
    root = Path(folder).resolve()
    extensions = {".jpg",".jpeg",".png",".webp",".heic",".heif",".tif",".tiff"}
    paths = []
    pending = 0
    emit(phase="counting")
    for path in root.rglob("*"):
        if path.suffix.lower() not in extensions or not path.is_file():
            continue
        if path.resolve().is_relative_to(DATA.resolve()):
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
        except (OSError, ValueError, TypeError):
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
            old = db.execute("SELECT stamp,score,model,fingerprint FROM photos WHERE path=?", (key,)).fetchone()
            # Avoid decoding large HEIC files again when the cached result is current.
            if old and old[0] == sig and old[3] and thumbnail_path(path, sig).exists() and db.execute(
                "SELECT capture_date FROM photos WHERE path=?", (key,)).fetchone()[0]:
                if mode == "scan" or (old[1] is not None and matches_model(old[2], model)):
                    db.execute("UPDATE photos SET capture_date=? WHERE path=? AND capture_date IS NULL",
                               (date.date().isoformat(),key))
                    db.commit()
                    continue
            with Image.open(path) as im:
                date, origin = image_date(im, path)
                if date.year != int(year):
                    continue
                month = date.strftime("%Y-%m")
                db.execute("UPDATE photos SET capture_date=? WHERE path=?", (date.date().isoformat(),key))
                db.commit()
                thumb = thumbnail_path(path, sig)
                if not thumb.exists():
                    small = ImageOps.exif_transpose(im)
                    small.thumbnail((240,180))
                    small.convert("RGB").save(thumb, "JPEG", quality=82)
                if old and old[0] == sig and not old[3]:
                    db.execute("UPDATE photos SET fingerprint=? WHERE path=?", (fingerprint(im),key))
                    db.commit()
                if old and old[0] == sig and (mode == "scan" or (old[1] is not None and matches_model(old[2], model))):
                    continue
                if not old or old[0] != sig:
                    db.execute("INSERT INTO photos(path,stamp,month,date_source) VALUES(?,?,?,?) ON CONFLICT(path) DO UPDATE SET stamp=excluded.stamp, month=excluded.month, date_source=excluded.date_source, score=NULL, description=NULL, reason=NULL, model=NULL, fingerprint=NULL, quick_score=NULL, choice=0", (key,sig,month,origin))
                    db.commit()
                db.execute("UPDATE photos SET capture_date=? WHERE path=?", (date.date().isoformat(),key))
                db.commit()
                current_hash = db.execute("SELECT fingerprint FROM photos WHERE path=?", (key,)).fetchone()[0]
                if not current_hash:
                    db.execute("UPDATE photos SET fingerprint=? WHERE path=?", (fingerprint(im),key))
                    db.commit()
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
    db.close()

def list_models():
    conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=10)
    try:
        conn.request("GET", "/api/tags")
        response = conn.getresponse()
        if response.status != 200: raise RuntimeError(f"Ollama returned {response.status}")
        models = json.loads(response.read()).get("models", [])
        names = [m["name"] for m in models if m.get("name") and
                 "cloud" not in m["name"].lower() and not m.get("remote_model") and not m.get("remote_host")]
        print(json.dumps({"models": names}), flush=True)
    except Exception as exc:
        print(json.dumps({"error": str(exc)}), flush=True)
    finally:
        conn.close()

def test_prompt(path, model, prompt):
    verify_local_model(model)
    with Image.open(path) as image:
        return local_score(ImageOps.exif_transpose(image), model, prompt)

def compare_month(paths, model=DEFAULT_MODEL):
    verify_local_model(model)
    if not 2 <= len(paths) <= 5:
        raise ValueError("Compare between 2 and 5 photos.")
    images = []
    for path in paths:
        with Image.open(path) as image:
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
    conn = http.client.HTTPConnection("127.0.0.1",11434,timeout=INFERENCE_TIMEOUT)
    try:
        conn.request("POST","/api/chat",json.dumps(body),{"Content-Type":"application/json"})
        response = conn.getresponse()
        if response.status != 200: raise RuntimeError(f"Ollama returned {response.status}")
        result = json.loads(json.loads(response.read())["message"]["content"])
        if sorted(result["ranking"]) != list(range(1,len(paths)+1)):
            raise ValueError("Invalid comparison ranking")
        return result
    finally:
        conn.close()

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



