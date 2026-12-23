import hashlib
import base64
import csv
import http.client
import io
import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from PIL import Image, ImageOps
import pillow_heif
pillow_heif.register_heif_opener()

DATA = Path(__file__).resolve().parent / "data"

def connect():
    DATA.mkdir(exist_ok=True)
    db = sqlite3.connect(DATA / "calendar.db", timeout=15)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("CREATE TABLE IF NOT EXISTS photos (path TEXT PRIMARY KEY, stamp TEXT, month TEXT, date_source TEXT, score INTEGER, description TEXT, reason TEXT, choice INTEGER DEFAULT 0)")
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

def verify_local_model():
    conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=15)
    try:
        conn.request("POST", "/api/show", json.dumps({"model":"qwen3-vl:4b"}), {"Content-Type":"application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError("Local model not available")
        info = json.loads(response.read())
        if info.get("remote_model") or info.get("remote_host") or not info.get("model_info"):
            raise RuntimeError("Refusing model without local model metadata")
    finally:
        conn.close()

def local_score(image):
    buf = io.BytesIO()
    image.thumbnail((1024, 1024))
    image.convert("RGB").save(buf, "JPEG", quality=85)
    schema = {"type":"object","properties":{"score":{"type":"integer","minimum":0,"maximum":10},"description":{"type":"string"},"reason":{"type":"string"}},"required":["score","description","reason"]}
    body = {"model":"qwen3-vl:4b","stream":False,"format":schema,"options":{"temperature":0},"messages":[{"role":"user","content":"Rate this photo 0-10 for a personal memory calendar using visible composition, clarity and memorable moments. Describe briefly and explain the score. Do not infer identities.","images":[base64.b64encode(buf.getvalue()).decode()]}]}
    conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=300)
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

def run(folder, year, mode):
    if mode == "analyze":
        try:
            verify_local_model()
        except Exception as e:
            print(json.dumps({"error":"Local model check failed: "+str(e)}), flush=True)
            return
    db = connect()
    root = Path(folder).resolve()
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in {".jpg",".jpeg",".png",".webp",".heic",".heif",".tif",".tiff"}:
            continue
        try:
            key, sig = str(path), stamp(path)
            old = db.execute("SELECT stamp,score FROM photos WHERE path=?", (key,)).fetchone()
            with Image.open(path) as im:
                exif = im.getexif()
                try:
                    nested = exif.get_ifd(34665)
                except (AttributeError, KeyError, TypeError):
                    nested = {}
                date = None
                for value in (nested.get(36867), exif.get(36867), exif.get(306)):
                    try:
                        date = datetime.strptime(str(value)[:19], "%Y:%m:%d %H:%M:%S")
                        break
                    except ValueError:
                        pass
                origin = "EXIF" if date else "Modified"
                date = date or datetime.fromtimestamp(path.stat().st_mtime)
                if date.year != int(year):
                    continue
                month = date.strftime("%Y-%m")
                thumb = thumbnail_path(path, sig)
                if not thumb.exists():
                    small = ImageOps.exif_transpose(im)
                    small.thumbnail((240,180))
                    small.convert("RGB").save(thumb, "JPEG", quality=82)
                if old and old[0] == sig and (mode == "scan" or old[1] is not None):
                    continue
                if not old or old[0] != sig:
                    db.execute("INSERT INTO photos(path,stamp,month,date_source) VALUES(?,?,?,?) ON CONFLICT(path) DO UPDATE SET stamp=excluded.stamp, month=excluded.month, date_source=excluded.date_source, score=NULL, description=NULL, reason=NULL, choice=0", (key,sig,month,origin))
                    db.commit()
                if mode == "analyze":
                    im.thumbnail((1400,1400))
                    preview = ImageOps.exif_transpose(im)
                    score, desc, reason = local_score(preview)
                    db.execute("UPDATE photos SET score=?,description=?,reason=? WHERE path=?", (score,desc,reason,key))
                    db.commit()
            print(json.dumps({"progress":str(path)}), flush=True)
        except (ConnectionError, TimeoutError, OSError, RuntimeError) as e:
            print(json.dumps({"error":str(path)+": "+str(e)}), flush=True)
        except Exception as e:
            print(json.dumps({"error":str(path)+": "+str(e)}), flush=True)
    db.close()

if __name__ == "__main__":
    run(*sys.argv[1:4])



