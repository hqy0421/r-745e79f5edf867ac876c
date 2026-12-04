"""Inspect editorial predictions and completed deliveries from the desktop."""

from pathlib import Path
from tkinter import filedialog, ttk

from ..model.project import read_json
from ..release.inspection import inspect_release
from ..release.tables import text_csv
from ..timing.conform_report import compare_cut
from .reporting import Report, Table, describe, entry, note, select, subsection


def choose_cut(work):
    path = filedialog.askopenfilename(parent=work.root, title="Compare an edit decision",
                                      filetypes=[("JSON edit decisions", "*.json")])
    if path:
        return CutComparison(work, read_json(path))


class CutComparison(Report):
    def __init__(self, work, decision):
        self.work = work
        self.project = work.project
        self.proposal, self.result, self.changes, self.counts = compare_cut(self.project, decision)
        super().__init__(work.root, "Conform impact")
        row = subsection(self.filters)
        self.kind = select(row, "Item", ["All items", "Caption", "Marker"], self.refresh, 12)
        self.change = select(row, "Effect", ["Any effect", *sorted(self.counts)], self.refresh, 15)
        self.query = entry(row, "Search by ID", width=16)
        ttk.Button(row, text="Apply", command=self.refresh).pack(side="left")
        self.grid = Table(self.data, [
            ("Type", 83), ("ID", 105), ("Language", 80), ("Old frames", 115),
            ("New frames", 120), ("Effect", 100), ("Lost frames", 160),
        ], select=self.detail, activate=self.seek)
        self.text = note(self.data, 4)
        self.jump = self.button("Seek in base cut", self.seek)
        self.button("Export impact CSV…", self.export)
        self.refresh()

    @staticmethod
    def row_values(row):
        return (row.kind, row.identifier, row.language, intervals(row.before), intervals(row.after), row.state,
                ", ".join(map(str, row.removed_frames)))

    def refresh(self):
        kind = self.kind.get() if self.kind.current() > 0 else None
        effect = self.change.get() if self.change.current() > 0 else None
        query = self.query.get().strip().casefold()
        rows = tuple(row for row in self.changes if (not kind or row.kind == kind)
                     and (not effect or row.state == effect) and query in row.identifier.casefold())
        rendered = ", ".join(f"{key} {count}" for key, count in sorted(self.counts.items()))
        self.summary.set(f"{self.project.version} → {self.result.version} · {len(rows)} shown · {rendered}")
        self.grid.replace(rows, self.row_values)
        self.detail(None)

    def detail(self, row):
        self.jump.configure(state="normal" if row and self.project is self.work.project else "disabled")
        line = (f"Actual ticks {intervals(row.old_ticks)} → {intervals(row.new_ticks)}\n"
                f"Removed program frames: {', '.join(map(str, row.removed_frames)) or 'none'}") if row else ""
        describe(self.text, line)

    def seek(self):
        row = self.grid.selection()
        if row and self.project is self.work.project:
            self.work.pause()
            self.work.seek(row.before[0][0])

    def export(self):
        columns = ("kind", "caption_or_marker", "language", "before", "after", "effect", "removed_frames",
                   "before_ticks", "after_ticks")
        rows = ((*self.row_values(row), intervals(row.old_ticks), intervals(row.new_ticks)) for row in self.grid.rows)
        self.save("conform-impact.csv", text_csv(columns, rows))


def intervals(segments):
    return ", ".join(f"[{a}, {b})" for a, b in segments) or "—"


def choose_delivery(work):
    path = filedialog.askdirectory(parent=work.root, title="Inspect subtitle delivery", mustexist=True)
    if path:
        return DeliveryInspection(work, path)


class DeliveryInspection(Report):
    def __init__(self, work, path):
        self.path = Path(path)
        self.record = inspect_release(self.path)
        super().__init__(work.root, "Inspect subtitle delivery")
        row = subsection(self.filters)
        self.problems = select(row, "Result", ["All tracks", "Issues only"], self.refresh, 13)
        self.grid = Table(self.data, [
            ("Language", 86), ("Filename", 115), ("Verification", 120), ("Expected cues", 108),
            ("Read cues", 90), ("First time", 148), ("Last time", 140),
        ], select=self.detail)
        self.text = note(self.data, 5)
        self.button("Save results CSV…", self.export)
        self.button("Recheck folder", self.recheck)
        self.refresh()

    def recheck(self):
        try:
            self.record = inspect_release(self.path)
        except (OSError, ValueError, TypeError, KeyError) as error:
            self.message(error)
            return
        self.status.set("")
        self.refresh()

    def refresh(self):
        only_issues = self.problems.current() == 1
        record = self.record
        results = [row for row in record.tracks if not only_issues or row.result != "valid"]
        self.grid.replace(results, self.values)
        state = "verified" if record.valid else "needs review"
        self.summary.set(f"{record.title} · {record.version} · {state} · {len(record.tracks)} tracks")
        self.detail(None)

    @staticmethod
    def values(row):
        return (row.language, row.file, row.result, row.expected, row.observed, row.first, row.last)

    def detail(self, row):
        unlisted = ", ".join(self.record.unlisted) or "none"
        name = f"Selected: {row.file} · {row.result}\n" if row else ""
        describe(self.text, f"{name}Unlisted files: {unlisted}\nProject evidence: {self.record.project_sha256}")

    def export(self):
        self.save("release-verification.csv", text_csv(
            ("language", "filename", "result", "expected", "observed", "first_time", "last_time"),
            map(self.values, self.grid.rows),
        ))
