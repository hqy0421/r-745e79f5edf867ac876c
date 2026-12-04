"""Search captions or visit another use of the same source frames."""

from tkinter import ttk

from ..model.search import Search, alignment_clusters, search_captions
from ..release.tables import caption_search_report, text_csv, timeline_report
from ..timing.locators import locate_marker, source_uses, timeline_index
from .reporting import Report, Table, describe, entry, note, select, subsection


class CaptionSearch(Report):
    def __init__(self, work):
        super().__init__(work.root, "Find captions")
        self.work = work
        self.project = work.project
        first = subsection(self.filters)
        self.query = entry(first, "Find", width=45)
        self.language = select(first, "Track", ["All tracks", *[row.language for row in self.project.tracks]], self.refresh, 12)
        second = subsection(self.filters)
        self.names = list(self.project.speakers)
        self.speaker = select(second, "Speaker", ["All speakers", *[name for _, name in self.names]], self.refresh, 18)
        self.shot = select(second, "Shot", ["All shots", *[row.id for row in self.project.timeline.shots]], self.refresh, 18)
        ttk.Button(second, text="Apply search", command=self.refresh).pack(side="left")
        self.table = Table(self.data, [
            ("Caption", 106), ("Language", 74), ("In", 64), ("Out", 64), ("Speaker", 110),
            ("CPS", 66), ("Line width", 77), ("Text", 230),
        ], select=self.detail, activate=self.jump)
        self.text = note(self.data)
        self.jump_button = self.button("Locate caption", self.jump)
        self.button("Save matches CSV…", self.export)
        self.refresh()

    def refresh(self):
        speaker = self.names[self.speaker.current() - 1][0] if self.speaker.current() > 0 else None
        language = self.language.get() if self.language.current() > 0 else None
        shot = self.shot.get() if self.shot.current() > 0 else None
        try:
            hits = search_captions(self.project, Search(self.query.get(), language, speaker, shot))
        except ValueError as error:
            self.message(error)
            return
        self.status.set("")
        self.table.replace(hits, lambda row: (
            row.cue.id, row.cue.language, row.cue.start, row.cue.end,
            row.speaker, f"{row.speed:.1f}", row.width, " ".join(row.cue.text.splitlines()),
        ))
        clusters = alignment_clusters(hits)
        self.summary.set(f"{len(hits)} captions · {len(clusters)} groups of overlapping time · {self.project.version}")
        self.detail(None)

    def detail(self, row):
        if row:
            describe(self.text, f"{row.cue.text}\n\nShots {', '.join(row.shots)} · ticks {row.start_tick} to {row.end_tick}")
        else:
            describe(self.text, "")
        self.jump_button.configure(state="normal" if row and self.work.project is self.project else "disabled")

    def jump(self):
        row = self.table.selection()
        if row and self.work.project is self.project:
            self.work.pause()
            self.work.seek(row.cue.start)

    def export(self):
        self.save("caption-search.csv", caption_search_report(self.project, self.table.rows))


class TimelineRegister(Report):
    def __init__(self, work):
        super().__init__(work.root, "Timeline source register")
        self.work = work
        self.project = work.project
        self.shots = timeline_index(self.project)
        row = subsection(self.filters)
        self.mode = select(row, "View", ["Shot uses", "Source frames", "Markers"], self.refresh, 16)
        self.media = select(row, "Media", [item.id for item in self.project.timeline.media], self.refresh, 14)
        self.query = entry(row, "Frame or marker")
        ttk.Button(row, text="Apply", command=self.refresh).pack(side="left")
        self.sections = ttk.Notebook(self.data)
        self.sections.pack(fill="both", expand=True)
        self.tables = tuple(self.make_view(i, columns) for i, columns in enumerate([
            [("Shot", 85), ("Source", 98), ("In", 65), ("Out", 65), ("Source start", 100),
             ("Captions", 86), ("Markers", 85)],
            [("Source", 95), ("Frame", 72), ("PTS", 98), ("Shot", 92), ("Program", 89),
             ("Start tick", 100), ("End tick", 100)],
            [("Marker", 150), ("Frame", 84), ("Text", 300)],
        ]))
        self.sections.bind("<<NotebookTabChanged>>", self.tab_changed)
        self.description = note(self.data, 4)
        self.jump_button = self.button("Seek to recorded position", self.seek)
        self.button("Save current view CSV…", self.export)
        self.refresh()

    def make_view(self, index, columns):
        view = ttk.Frame(self.sections, padding=5)
        self.sections.add(view, text=("Shots", "Source frames", "Markers")[index])
        return Table(view, columns, select=self.selected, activate=self.seek)

    def tab_changed(self, _):
        index = self.sections.index(self.sections.select())
        if self.mode.current() != index:
            self.mode.current(index)
            self.refresh()

    def refresh(self):
        index = self.mode.current()
        view = self.tables[index]
        self.sections.select(index)
        query = self.query.get().strip()
        try:
            if index == 0:
                rows = self.shots
                display = lambda row: (row.id, row.medium, row.start, row.stop, row.source_start, row.captions, row.markers)
            elif index == 1:
                rows = source_uses(self.project.timeline, self.media.get(), int(query) if query else None)
                display = lambda row: (row.medium, row.source, row.source_tick, row.shot, row.program, row.render_start, row.render_end)
            else:
                rows = locate_marker(self.project, query)
                display = lambda row: (row.id, row.frame, row.text)
        except (ValueError, KeyError) as error:
            view.replace((), lambda _: ())
            self.message(error)
            return
        view.replace(rows, display)
        self.summary.set(f"{len(rows)} rows in {self.project.version} · {len(self.project.timeline.frames)} rendered frames")
        self.status.set("")
        self.selected(None)

    def current(self):
        return self.tables[self.mode.current()]

    def selected(self, row):
        self.jump_button.configure(state="normal" if row and self.work.project is self.project else "disabled")
        if not row:
            describe(self.description, "")
        elif self.mode.current() == 0:
            describe(self.description, f"{row.title}\nActual tick range {row.first_tick} to {row.through_tick}")
        elif self.mode.current() == 1:
            describe(self.description, f"Source frame {row.source} appears as program frame {row.program} in {row.shot}.")
        else:
            describe(self.description, row.text)

    def seek(self):
        row = self.current().selection()
        if row and self.work.project is self.project:
            frame = (lambda: row.start, lambda: row.program, lambda: row.frame)[self.mode.current()]()
            self.work.pause()
            self.work.seek(frame)

    def export(self):
        rows = self.current().rows
        if self.mode.current() == 0:
            text = timeline_report(self.project, rows)
        elif self.mode.current() == 1:
            text = text_csv(("source", "frame", "source_tick", "shot", "program", "start_tick", "end_tick"),
                            ((r.medium, r.source, r.source_tick, r.shot, r.program, r.render_start, r.render_end) for r in rows))
        else:
            text = text_csv(("marker", "program_frame", "text"), ((r.id, r.frame, r.text) for r in rows))
        self.save("timeline-register.csv", text)
