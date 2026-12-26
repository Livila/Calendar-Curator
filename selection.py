"""Shared gallery, shortlist and export rules."""
from dataclasses import dataclass
from datetime import date
from pathlib import Path
import shutil
from typing import NamedTuple

from worker import near_duplicate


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
        predicate = "missing=0 AND month LIKE ?"
        args = (f"{self.year:04d}-%",)
        if self.period == "week":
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
        query = (f"SELECT path,stamp,score,choice,fingerprint,month,{self.group} FROM photos "
                 f"WHERE {predicate} AND choice != -1 AND (score IS NOT NULL OR choice=1) "
                 "ORDER BY score DESC,path")
        groups = {}
        for record in db.execute(query, args):
            photo = Photo(*record)
            group = groups.setdefault(photo.period, [])
            if (photo.score is not None and len(group) < limit and
                    not any(near_duplicate(photo.fingerprint, fp) for fp in group)):
                group.append(photo.fingerprint)
                yield photo
            elif favorites and photo.choice == 1:
                yield photo


def export(photos, destination):
    copied = skipped = 0
    for photo in photos:
        source = Path(photo.path)
        if not source.is_file():
            skipped += 1
            continue
        folder = destination / photo.month
        folder.mkdir(exist_ok=True)
        target = folder / source.name
        index = 1
        while target.exists():
            target = folder / f"{source.stem}_{index}{source.suffix}"
            index += 1
        shutil.copy2(source, target)
        copied += 1
    message = f"Exported {copied} photos"
    if skipped:
        message += f" · Skipped {skipped} missing originals"
    return message
