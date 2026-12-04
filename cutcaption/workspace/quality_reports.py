"""Reading checks, dialogue coverage and between-track timing in the desktop."""

from tkinter import ttk

from ..model.speaker_report import dialogue_totals, speaking_workload
from ..quality.alignment import alignment_view, compare_tracks
from ..quality.summary import choose_findings, summarize_tracks
from ..release.tables import finding_report, summary_report, text_csv
from .reporting import Report, Table, describe, entry, note, select, subsection


class CheckRegister(Report):
    def __init__(self, work):
        super().__init__(work.root, "Subtitle checks")
        self.work = work
        self.project = work.project
        self.rows, self.findings = summarize_tracks(self.project)
        row = subsection(self.filters)
        self.language = select(row, "Track", ["All tracks", *[item.language for item in self.project.tracks]], self.refresh, 10)
        self.rule = select(row, "Check", ["All checks", *sorted({item.rule for item in self.findings})], self.refresh, 18)
        self.query = entry(row, "Text", width=23)
        ttk.Button(row, text="Apply filter", command=self.refresh).pack(side="left")
        self.overview = Table(self.data, [
            ("Track", 73), ("Captions", 78), ("Characters", 85), ("Occupied tick", 98),
            ("Empty ticks", 90), ("Worst gap", 85), ("Average CPS", 95), ("Findings", 105),
        ], height=4)
        self.details = Table(self.data, [
            ("Track", 70), ("Frame", 65), ("Caption", 117), ("Rule", 120), ("Related", 105), ("Evidence", 320),
        ], height=12, select=self.selected, activate=self.seek)
        self.text = note(self.data, 3)
        self.jump = self.button("Seek to issue", self.seek)
        self.button("Save findings CSV…", self.export)
        self.button("Save coverage CSV…", self.export_summary)
        self.refresh()

    def refresh(self):
        language = self.language.get() if self.language.current() > 0 else None
        rule = self.rule.get() if self.rule.current() > 0 else None
        filtered = choose_findings(self.findings, language, rule, self.query.get())
        tracks = tuple(row for row in self.rows if not language or row.language == language)
        self.overview.replace(tracks, lambda row: (
            row.language, row.captions, row.characters, row.occupied_ticks,
            row.empty_ticks, row.longest_gap_ticks, f"{float(row.weighted_cps):.1f}",
            ", ".join(f"{key}: {value}" for key, value in row.finding_counts),
        ))
        self.details.replace(filtered, lambda row: (
            row.language, row.frame, row.cue, row.rule, row.related, row.detail,
        ))
        self.summary.set(f"{len(filtered)} of {len(self.findings)} findings · {self.project.version}")
        self.selected(None)

    def selected(self, row):
        self.jump.configure(state="normal" if row and self.work.project is self.project else "disabled")
        describe(self.text, f"{row.rule} · {row.cue} · {row.detail}" if row else "")

    def seek(self):
        row = self.details.selection()
        if row and self.work.project is self.project:
            self.work.pause()
            self.work.seek(row.frame)

    def export(self):
        self.save("caption-findings.csv", finding_report(self.project, self.details.rows))

    def export_summary(self):
        self.save("caption-coverage.csv", summary_report(self.project, self.overview.rows))


class LanguageAlignment(Report):
    def __init__(self, work):
        project = work.project
        if len(project.tracks) < 2:
            raise ValueError("Add a second language track before comparing timing.")
        super().__init__(work.root, "Compare language coverage", "910x620")
        self.work = work
        self.project = project
        names = [row.language for row in project.tracks]
        row = subsection(self.filters)
        self.source = select(row, "Source", names, self.refresh, 12)
        self.target = select(row, "Translation", names, self.refresh, 12)
        self.target.current(1)
        self.scope = select(row, "Display", ["Source", "Translation"], self.refresh, 17)
        row = subsection(self.filters)
        self.kind = select(row, "Coverage", ["Any", "absent", "partial", "fully covered"], self.refresh, 16)
        self.query = entry(row, "Find cue")
        ttk.Button(row, text="Apply", command=self.refresh).pack(side="left")
        self.table = Table(self.data, [
            ("Track", 80), ("Cue", 105), ("Start", 76), ("End", 76), ("Coverage", 120),
            ("Shared ticks", 110), ("Duration", 110), ("Overlapping cues", 190),
        ], select=self.detail, activate=self.seek)
        self.text = note(self.data, 4)
        self.jump = self.button("Seek to caption", self.seek)
        self.button("Save coverage CSV…", self.export)
        self.refresh()

    def refresh(self):
        try:
            self.coverage = compare_tracks(self.project, self.source.get(), self.target.get())
        except ValueError as error:
            self.table.replace((), lambda _: ())
            self.summary.set("")
            self.detail(None)
            self.message(error)
            return
        which = "source" if self.scope.current() == 0 else "translation"
        kind = self.kind.get() if self.kind.current() > 0 else None
        rows = alignment_view(self.coverage, which, kind, self.query.get())
        self.table.replace(rows, self.row_values)
        c = self.coverage
        self.summary.set(f"{c['source']} {c['source_ticks']} ticks · {c['target']} {c['target_ticks']} ticks · "
                         f"{c['shared_ticks']} shared · {len(rows)} cues shown")
        self.status.set("")
        self.detail(None)

    @staticmethod
    def row_values(row):
        return (row.language, row.identifier, row.start, row.end, row.kind, row.shared_ticks,
                row.duration_ticks, ", ".join(row.intersected))

    def detail(self, row):
        self.jump.configure(state="normal" if row and self.work.project is self.project else "disabled")
        describe(self.text, f"{row.shared_ticks} of {row.duration_ticks} ticks covered across {len(row.intersected)} cues."
                 if row else "")

    def seek(self):
        row = self.table.selection()
        if row and self.work.project is self.project:
            self.work.pause()
            self.work.seek(row.start)

    def export(self):
        columns = ("language", "cue", "first_frame", "through_frame", "coverage", "shared_ticks", "duration", "related")
        self.save("track-alignment.csv", text_csv(columns, map(self.row_values, self.table.rows)))


class DialogueRegister(Report):
    def __init__(self, work):
        super().__init__(work.root, "Speaker workload")
        self.work = work
        self.project = work.project
        row = subsection(self.filters)
        self.language = select(row, "Track", ["All tracks", *[item.language for item in self.project.tracks]], self.refresh, 12)
        self.start = entry(row, "From frame", value="0", width=7)
        self.stop = entry(row, "Through boundary", value=str(len(self.project.timeline.frames)), width=7)
        ttk.Button(row, text="Apply interval", command=self.refresh).pack(side="left")
        self.table = Table(self.data, [
            ("Speaker", 135), ("Track", 70), ("Caption count", 100), ("Characters", 100),
            ("Unique occupied ticks", 155), ("First frame", 100), ("Shots", 180),
        ], select=self.detail, activate=self.seek)
        self.text = note(self.data, 3)
        self.jump = self.button("Seek to first included frame", self.seek)
        self.button("Save workload CSV…", self.export)
        self.refresh()

    def refresh(self):
        language = self.language.get() if self.language.current() > 0 else None
        try:
            rows = speaking_workload(self.project, from_frame=int(self.start.get()), through_frame=int(self.stop.get()),
                                     language=language)
        except ValueError as error:
            self.message(error)
            self.table.replace((), lambda _: ())
            self.detail(None)
            return
        self.status.set("")
        counts = dialogue_totals(rows)
        self.summary.set(" · ".join([f"{len(rows)} speaker and track combinations",
                                     *(f"{key} ({value} cues)" for key, value in counts.items())]))
        self.table.replace(rows, self.values)
        self.detail(None)

    @staticmethod
    def values(row):
        return (row.name, row.language, row.count, row.character_count, row.ticks, row.first, ", ".join(row.shots))

    def detail(self, row):
        self.jump.configure(state="normal" if row and self.work.project is self.project else "disabled")
        describe(self.text, f"Captions: {', '.join(row.cue_ids)}" if row else "")

    def seek(self):
        row = self.table.selection()
        if row and self.work.project is self.project:
            self.work.pause()
            self.work.seek(row.first)

    def export(self):
        columns = ("speaker", "language", "count", "characters", "unique_ticks", "first_frame", "shots")
        self.save("speaker-workload.csv", text_csv(columns, map(self.values, self.table.rows)))
