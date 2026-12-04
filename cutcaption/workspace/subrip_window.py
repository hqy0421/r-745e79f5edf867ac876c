"""Desktop import of a SubRip file into a selected existing language track."""

from pathlib import Path
from tkinter import filedialog, ttk

from ..release.subrip import preview_subrip, read_subrip
from ..release.tables import text_csv
from .reporting import Report, Table, describe, entry, note, select, subsection


def choose_subrip(work):
    path = filedialog.askopenfilename(
        parent=work.root, title="Choose a SubRip subtitle file",
        filetypes=[("SubRip", "*.srt"), ("All files", "*.*")],
    )
    if path:
        source = Path(path)
        return SubtitleImport(work, source.name, read_subrip(source))


class SubtitleImport(Report):
    def __init__(self, work, title, records):
        self.work = work
        self.project = work.project
        self.records = records
        self.plan = None
        self.controls = None
        super().__init__(work.root, f"Import subtitles | {title}", "1000x665")
        row = subsection(self.filters)
        languages = [track.language for track in self.project.tracks]
        self.language = select(row, "Language", languages, self.invalidate, 10)
        self.language.set(work.language.get())
        self.speaker = select(row, "Speaker", [key for key, _ in self.project.speakers], self.invalidate, 13)
        self.lane = select(row, "Lane", ("bottom", "top"), self.invalidate, 11)
        self.offset = entry(row, "Offset (ms)", value="0", width=10)
        self.offset.trace_add("write", lambda *_: self.invalidate())
        ttk.Button(row, text="Update preview", command=self.preview).pack(side="left")
        self.table = Table(self.data, [
            ("Entry", 55), ("Start ms", 88), ("End ms", 88), ("First frame", 89),
            ("End boundary", 107), ("Overlap", 86), ("Import", 120), ("Subtitle", 250),
        ], select=self.show_row, activate=self.seek)
        self.details = note(self.data, 5)
        self.apply_button = self.button("Import ready subtitles", self.commit)
        self.button("Save preview CSV…", self.export)
        self.button("Seek to selected entry", self.seek)
        self.preview()

    def invalidate(self):
        self.plan = None
        self.apply_button.configure(state="disabled")
        self.message("Update the preview to use the new settings.")

    def settings(self):
        return self.language.get(), self.speaker.get(), self.lane.get(), int(self.offset.get())

    @staticmethod
    def values(row):
        return (row.subtitle.number, row.subtitle.start_ms, row.subtitle.end_ms,
                row.start if row.start is not None else "",
                row.end if row.end is not None else "",
                len(row.clashes), row.reason, " ".join(row.subtitle.text.splitlines()))

    def preview(self):
        try:
            if self.project is not self.work.project:
                raise ValueError("The project changed. Reopen the import window.")
            self.controls = self.settings()
            self.plan = preview_subrip(self.project, self.records, *self.controls)
        except ValueError as error:
            self.plan = None
            self.table.replace((), self.values)
            self.apply_button.configure(state="disabled")
            self.summary.set("No import preview")
            self.message(error)
            return
        rows = self.plan.rows
        accepted = sum(row.accepted for row in rows)
        clashes = sum(bool(row.clashes) for row in rows)
        self.table.replace(rows, self.values)
        self.summary.set(f"{self.project.version} · {accepted} ready · {len(rows) - accepted} skipped · {clashes} overlap existing captions")
        self.apply_button.configure(state="normal" if accepted else "disabled")
        self.status.set("")
        self.show_row(None)

    def show_row(self, row):
        if row:
            text = [row.subtitle.text, row.reason]
            if row.clashes:
                text.append("Already visible in this lane: " + ", ".join(row.clashes))
            describe(self.details, "\n".join(text))
        else:
            describe(self.details, "")

    def seek(self):
        row = self.table.selection()
        if self.project is self.work.project and row and row.start is not None:
            self.work.seek(row.start)

    def export(self):
        if self.plan is None:
            self.message("Update the preview before exporting.")
            return
        header = ("entry", "original_start_ms", "original_end_ms", "first_frame",
                  "end_boundary", "existing_overlaps", "import_status", "text")
        rows = ((*self.values(row)[:5], " ".join(row.clashes), row.reason, row.subtitle.text)
                for row in self.plan.rows)
        self.save("subtitle-import.csv", text_csv(header, rows))

    def commit(self):
        try:
            if self.plan is None or self.settings() != self.controls:
                raise ValueError("Update the preview before importing.")
            project = self.plan.apply(self.work.project)
        except ValueError as error:
            self.message(error)
            return
        self.work.language.set(self.plan.language)
        self.work.refresh(project)
        self.work.status.set(f"Imported {sum(row.accepted for row in self.plan.rows)} subtitles")
        self.window.destroy()
