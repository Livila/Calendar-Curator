from duration_format import format_duration
from platform_paths import data_base
import argparse
import json
from contextlib import redirect_stdout
from collections import deque
import logging
from logging.handlers import RotatingFileHandler
from datetime import datetime
from pathlib import Path
import selection
import sys
import sqlite3
import time
from contextlib import closing

from app_version import __version__
import project_store
import worker

BASE = data_base(__file__)

class ProgressWriter:
    def __init__(self):
        self.buffer = ""
        self.timings = deque(maxlen=20)
        self.done = 0
        self.errors = 0

    def write(self, text):
        self.buffer += text
        while "\n" in self.buffer:
            line, self.buffer = self.buffer.split("\n", 1)
            try:
                event = json.loads(line)
            except ValueError:
                print(line, file=sys.__stdout__, flush=True)
                continue
            if event.get("phase") in ("analyzed", "quick_analyzed"):
                self.timings.append(event["seconds"])
                self.done += 1
            if event.get("phase") == "count":
                message = (f"Processed {event['processed']}/{event['total']} · "
                           f"Remaining {event['remaining']} · {event['percent']}%")
                if self.timings:
                    average = sum(self.timings)/len(self.timings)
                    pending = event.get("pending")
                    left = max(0, pending-self.done) if pending is not None and event.get("pass_type") != "quick" else event["remaining"]
                    message += f" · Average {format_duration(average)} · ETA {average*left:.0f}s"
                print(message, file=sys.__stdout__, flush=True)
            elif "unavailable" in event:
                print("Hidden unavailable originals:", event["unavailable"], file=sys.__stdout__, flush=True)
            elif "error" in event:
                self.errors += 1
                print("Error:", event["error"], file=sys.__stdout__, flush=True)
                logging.warning("Worker reported an error")
        return len(text)

    def flush(self):
        pass

def main():
    parser = argparse.ArgumentParser(description="Local Calendar Curator processing and project review.")
    parser.add_argument("--version", action="version", version=f"Calendar Curator {__version__}")
    parser.add_argument("source", nargs="?", type=Path, help="Photo folder, or destination for project copies and exports.")
    parser.add_argument("output", nargs="?", type=Path, help="New export folder. Defaults to a timestamped folder.")
    parser.add_argument("--project", type=Path, help="Project folder containing project.json. Defaults to the active project.")
    parser.add_argument("--action", choices=["scan","quick","analyze","export","favorites","reset","save-as","new","import","review","settings","prompt","test-prompt","compare","list"],
                        default="analyze", help="Operation to perform. Analyze resumes cached results.")
    parser.add_argument("--year", type=int, help="Capture year. Defaults to the saved year or current year.")
    parser.add_argument("--per-month", type=int, help="Shortlist size per selected period, default 5.")
    parser.add_argument("--model", default=None, help="Installed local vision model, default qwen3-vl:4b.")
    parser.add_argument("--quick-limit", type=int, default=None, help="Deep candidates per month after quick review. Zero analyzes all.")
    parser.add_argument("--prompt-file", type=Path, help="Local text file containing prompt instructions.")
    parser.add_argument("--reanalyze", action="store_true", help="Clear AI scores when saving a prompt.")
    parser.add_argument("--photos", nargs="+", type=Path, help="Two to five local photos for comparison.")
    parser.add_argument("--period", choices=["month","week","range"], default="month")
    parser.add_argument("--start-date", help="Inclusive start date YYYY-MM-DD for range listing or export.")
    parser.add_argument("--end-date", help="Inclusive end date YYYY-MM-DD for range listing or export.")
    parser.add_argument("--photo", type=Path, help="Photo path for the review action.")
    parser.add_argument("--choice", choices=["favorite","exclude","clear"], help="Review decision.")
    parser.add_argument("--yes", action="store_true", help="Confirm clearing AI results for reset.")
    args = parser.parse_args()
    if args.year is not None and not 1900 <= args.year <= 2100:
        parser.error("Choose a year between 1900 and 2100.")
    if args.prompt_file:
        args.prompt_file = project_store.local_path(args.prompt_file)
    if args.photo:
        args.photo = project_store.local_path(args.photo)
    if args.per_month is not None and args.per_month < 1 or (args.quick_limit is not None and args.quick_limit < 0):
        parser.error("Limits must be positive, or zero for unlimited deep analysis.")
    if args.action in ("new", "save-as", "import", "export", "favorites") and args.output is None:
        args.output, args.source = args.source, None
    if args.output:
        args.output = project_store.local_path(args.output)
    if args.source:
        args.source = project_store.local_path(args.source)
    if args.action == "new":
        if not args.output: parser.error("new requires an output project folder.")
        if args.output.exists(): parser.error("Project folder already exists.")
        print(project_store.initialize(args.output, args.output.name))
        return
    folder = project_store.validate(args.project) if args.project else project_store.active_project(BASE)
    worker.DATA = folder
    from PySide6.QtCore import QSettings
    saved = QSettings(str(folder/"settings.ini"), QSettings.IniFormat)
    settings = {key: saved.value(key) for key in
                ("folder","year","limit","model","use_quick","quick_limit") if saved.contains(key)}
    if args.quick_limit is None:
        enabled = str(settings.get("use_quick", "false")).lower() in ("true", "1")
        args.quick_limit = int(settings.get("quick_limit", 30)) if enabled else 0
    year = args.year or int(settings.get("year", datetime.now().year))
    limit = args.per_month or int(settings.get("limit", 5))
    model = args.model or settings.get("model") or worker.DEFAULT_MODEL
    source = args.source or (Path(settings["folder"]) if settings.get("folder") else None)
    if args.action in ("save-as", "import"):
        if not args.output: parser.error(f"{args.action} requires an output project folder.")
        print(project_store.copy_project(folder, args.output, args.output.name))
        return
    if args.action in ("list", "export", "favorites"):
        try:
            scope = selection.Scope(year, args.period, args.start_date or "", args.end_date or "")
        except ValueError as exc:
            parser.error(str(exc))
        with closing(worker.connect()) as db:
            rows = list(scope.select(db, 0 if args.action == "favorites" else limit,
                                     favorites=args.action != "list"))
        if args.action == "list":
            for photo in rows:
                print(photo.period, photo.score, photo.path)
            return
        output = args.output or Path.cwd()/datetime.now().strftime("CalendarSelections_%Y-%m-%d_%H-%M-%S")
        if output.exists(): parser.error("Export folder must be new.")
        output.mkdir(parents=True)
        print(selection.export(rows, output))
        print("Export folder:", output.resolve())
        return
    if args.action in ("prompt","test-prompt","compare"):
        import prompts
        if args.action == "prompt":
            if not args.prompt_file: parser.error("prompt requires --prompt-file.")
            text = args.prompt_file.read_text(encoding="utf-8-sig").strip()
            if not text: parser.error("Prompt cannot be empty.")
            if args.reanalyze and not args.yes: parser.error("--reanalyze requires --yes.")
            prompts.save(folder,text)
            if args.reanalyze:
                with closing(worker.connect()) as db:
                    db.execute("UPDATE photos SET score=NULL,description=NULL,reason=NULL,model=NULL")
                    db.commit()
        elif args.action == "test-prompt":
            if not args.photo: parser.error("test-prompt requires --photo.")
            text = args.prompt_file.read_text(encoding="utf-8-sig") if args.prompt_file else prompts.read(folder)
            print(worker.test_prompt(args.photo,model,text))
        else:
            if not args.photos: parser.error("compare requires --photos.")
            print(worker.compare_month(args.photos,model))
        return
    if args.action == "settings":
        from PySide6.QtCore import QSettings
        store = QSettings(str(folder/"settings.ini"), QSettings.IniFormat)
        for key, value in {"year":year, "model":model, "limit":limit,
                           "use_quick":args.quick_limit > 0,
                           "quick_limit":args.quick_limit or 30,
                           "folder":str(source) if source else ""}.items():
            store.setValue(key,value)
        store.sync()
        if store.status() != QSettings.NoError: raise RuntimeError("Could not save settings")
        return
    if args.action == "review":
        if not args.photo or not args.choice: parser.error("review requires --photo and --choice.")
        with closing(worker.connect()) as db:
            cursor = db.execute("UPDATE photos SET choice=? WHERE path=?",
                                ({"favorite":1,"exclude":-1,"clear":0}[args.choice], str(args.photo.resolve())))
            db.commit()
            if not cursor.rowcount: parser.error("Photo is not in this project. Scan first.")
        return
    if args.action == "reset":
        if not args.yes: parser.error("Reset clears AI results. Supply --yes to confirm.")
        with closing(worker.connect()) as db:
            db.execute("UPDATE photos SET score=NULL,description=NULL,reason=NULL,model=NULL")
            db.commit()
        print("Analysis reset. Favorites and quick scores preserved.")
        return
    if args.action in ("scan","quick","analyze"):
        if source is None or not source.is_dir(): parser.error("Choose an existing photo folder.")
        progress = ProgressWriter()
        with redirect_stdout(progress):
            worker.run(str(source), year, args.action, model, args.quick_limit)
        if progress.errors:
            raise SystemExit(1)
        return

def entry():
    logdir = BASE/"logs"
    logdir.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(logdir/"calendar_curator.log",maxBytes=2*1024*1024,backupCount=3,encoding="utf-8")
    logging.basicConfig(level=logging.INFO, handlers=[handler], format="%(asctime)s %(levelname)s %(message)s")
    start = time.perf_counter()
    print("Start time:", datetime.now().astimezone().isoformat(timespec="seconds"), flush=True)
    logging.info("CLI started")
    try:
        main()
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
        raise SystemExit(f"Calendar Curator: {exc}") from None
    finally:
        elapsed = time.perf_counter()-start
        logging.info("CLI ended duration_seconds=%.2f", elapsed)
        print(f"Duration: {elapsed:.1f}s", flush=True)
        handler.close()

if __name__ == "__main__":
    entry()
