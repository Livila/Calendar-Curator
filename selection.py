"""Shared gallery, shortlist and export rules."""
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
import shutil
from typing import NamedTuple

import project_store
from worker import near_duplicate, stamp


class Photo(NamedTuple):
    path: str
    stamp: str
    score: int | None
    choice: int
    fingerprint: str | None
    month: str
    period: str


@dataclass(frozen=True)
class Scope:
    year: int
    period: str = "month"
    start: str = ""
    end: str = ""

    def __post_init__(self):
        if self.period == "range":
            try:
                first, last = date.fromisoformat(self.start), date.fromisoformat(self.end)
                if first > last or first.isoformat() != self.start or last.isoformat() != self.end:
                    raise ValueError
            except ValueError:
                raise ValueError("Provide ordered start and end dates in YYYY-MM-DD format.") from None

    @property
    def group(self):
        return {"week": "date(capture_date,'weekday 0','-6 days')",
                "month": "month", "range": "'range'"}[self.period]

    def where(self, selected=None):
        if self.period == "range":
            return "missing=0 AND capture_date BETWEEN ? AND ?", (self.start, self.end)
        # Filter by the capture year before grouping by Monday, even on January 1.
        predicate = "missing=0 AND month BETWEEN ? AND ?"
        args = (f"{self.year:04d}-01", f"{self.year:04d}-12")
        if self.period == "week":
            if selected is not None:
                monday = date.fromisoformat(selected)
                sunday = monday + timedelta(days=6)
                return "missing=0 AND capture_date BETWEEN ? AND ?", (
                    max(selected, f"{self.year:04d}-01-01"),
                    min(sunday.isoformat(), f"{self.year:04d}-12-31"))
            predicate += " AND capture_date IS NOT NULL"
        if selected is not None:
            predicate += f" AND {self.group} = ?"
            args += (selected,)
        return predicate, args

    def periods(self, db):
        predicate, args = self.where()
        return [r[0] for r in db.execute(
            f"SELECT DISTINCT {self.group} FROM photos WHERE {predicate} ORDER BY 1", args) if r[0]]

    def select(self, db, limit, *, favorites=False, selected=None):
        predicate, args = self.where(selected)
        if limit <= 0 and not favorites:
            return
        eligible = "choice != -1 AND score IS NOT NULL"
        if favorites:
            eligible = f"({eligible} OR choice=1)" if limit > 0 else "choice=1"
        query = (f"SELECT path,stamp,score,choice,fingerprint,month,{self.group} FROM photos "
                 f"WHERE {predicate} AND {eligible} "
                 "ORDER BY score DESC,path")
        groups = {}
        for record in db.execute(query, args):
            photo = Photo(*record)
            group = groups.setdefault(photo.period, [])
            if (photo.score is not None and len(group) < limit and
                    not any(near_duplicate(photo.fingerprint, fp) for fp in group)):
                group.append(photo.fingerprint)
                yield photo
                if not favorites and len(group) == limit and (selected is not None or self.period == "range"):
                    return
            elif favorites and photo.choice == 1:
                yield photo


def _copy_original(source, folder):
    # Exclusive creation also protects existing files and dangling symbolic links.
    index = 0
    while True:
        target = folder / (source.name if not index else f"{source.stem}_{index}{source.suffix}")
        try:
            output = target.open("xb")
        except FileExistsError:
            index += 1
            continue
        break
    try:
        with output, source.open("rb") as original:
            shutil.copyfileobj(original, output)
        shutil.copystat(source, target)
    except OSError:
        target.unlink(missing_ok=True)
        raise


def export(photos, destination, project):
    destination = project_store.local_path(destination)
    if destination.is_relative_to(project.resolve()):
        raise ValueError("Choose an export destination outside the project data folder.")
    # Validate the entire selection before creating any monthly directories.
    plan = []
    skipped = 0
    for photo in photos:
        project_store.check_month(photo.month)
        folder = destination / photo.month
        if folder.is_symlink() or folder.resolve() != folder:
            raise ValueError("The monthly export folder must not be a link.")
        if folder.exists() and not folder.is_dir():
            raise ValueError(f"{photo.month} already exists as a file.")
        source = project_store.photo_path(photo.path)
        if source.is_symlink() or project_store.local_path(source) != source:
            raise ValueError("Export refused a linked original.")
        if not source.is_file() or stamp(source) != photo.stamp:
            skipped += 1
            continue
        plan.append((source, folder))
    destination.mkdir(parents=True, exist_ok=True)
    for source, folder in plan:
        folder.mkdir(exist_ok=True)
        _copy_original(source, folder)
    message = f"Exported {len(plan)} photos"
    if skipped:
        message += f" \u00b7 Skipped {skipped} missing or changed originals. Rescan to update."
    return message
