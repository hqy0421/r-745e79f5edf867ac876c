"""Display a read-only snapshot comparison alongside the working cut."""

from pathlib import Path
from tkinter import filedialog, ttk

from ..model.comparison import compare_projects, filter_captions
from ..model.project import load_project
from ..release.tables import text_csv
from .reporting import Report, Table, describe, entry, note, select, subsection


def choose_comparison(work):
    path = filedialog.askopenfilename(parent=work.root, title="Choose an earlier project",
                                      filetypes=[("CutCaption project", "*.json")])
    if path:
        previous = Path(path)
        return ComparisonWindow(work, previous.name, load_project(previous))


class ComparisonWindow(Report):
    def __init__(self, work, filename, previous):
        self.work = work
        self.current = work.project
        self.result = compare_projects(previous, self.current)
        super().__init__(work.root, f"Compare projects | {filename}", "1080x700")
        filters = subsection(self.filters)
        languages = sorted({track.language for project in (previous, self.current) for track in project.tracks})
        self.language = select(filters, "Caption language", ("All", *languages), self.refresh, 9)
        self.state = select(filters, "Caption change", ("All", "Added", "Removed", "Modified"), self.refresh, 11)
        self.query = entry(filters, "Find", width=22)
        ttk.Button(filters, text="Filter captions", command=self.refresh).pack(side="left")
        self.summary.set(f"{self.result.previous} → {self.result.current} · Changes relative to the open cut")

        self.tabs = ttk.Notebook(self.data)
        self.tabs.pack(fill="both", expand=True)
        caption_tab = self.tab("Captions")
        self.captions = Table(caption_tab, [
            ("State", 78), ("ID", 140), ("Language", 78), ("Previous time", 190),
            ("Open time", 190), ("Changed", 190),
        ], select=self.show_caption, activate=self.seek)
        self.caption_text = note(caption_tab, 6)
        marker_tab = self.tab("Markers")
        self.markers = Table(marker_tab, [
            ("State", 82), ("ID", 140), ("Previous frame", 100), ("Open frame", 100),
            ("Previous time", 135), ("Open time", 135), ("Marker", 190),
        ], select=self.show_marker, activate=self.seek)
        self.marker_text = note(marker_tab, 5)
        program_tab = self.tab("Program")
        self.programs = Table(program_tab, [("Property", 160), ("Previous project", 340), ("Open cut", 340)])
        self.button("Save table CSV…", self.export)
        self.seek_button = self.button("Seek in open cut", self.seek)
        self.tabs.bind("<<NotebookTabChanged>>", lambda _: self.update_seek())
        self.markers.replace(self.result.markers, self.marker_values)
        self.programs.replace(self.result.program, self.program_values)
        self.refresh()

    def tab(self, title):
        frame = ttk.Frame(self.tabs, padding=5)
        self.tabs.add(frame, text=title)
        return frame

    @staticmethod
    def caption_values(row):
        return row.status, row.id, row.language, row.old_time, row.new_time, ", ".join(row.fields)

    @staticmethod
    def marker_values(row):
        return (row.status, row.id, row.old.frame if row.old else "",
                row.new.frame if row.new else "", row.old_time, row.new_time, (row.new or row.old).text)

    @staticmethod
    def program_values(row):
        return row.property, row.old, row.new

    def refresh(self):
        options = (None if self.language.get() == "All" else self.language.get(),
                   None if self.state.get() == "All" else self.state.get())
        rows = filter_captions(self.result.cues, *options, self.query.get())
        self.captions.replace(rows, self.caption_values)
        describe(self.caption_text, "")
        self.message(f"{len(rows)} caption changes · {len(self.result.markers)} marker changes")
        self.update_seek()

    def show_caption(self, row):
        if row:
            before = f"{row.old_speaker} · {row.old.lane}\n{row.old.text}" if row.old else "Absent"
            after = f"{row.new_speaker} · {row.new.lane}\n{row.new.text}" if row.new else "Absent"
            describe(self.caption_text, f"Previous\n{before}\n\nOpen cut\n{after}")
        else:
            describe(self.caption_text, "")
        self.update_seek()

    def show_marker(self, row):
        if row:
            before = row.old.text if row.old else "Absent"
            after = row.new.text if row.new else "Absent"
            describe(self.marker_text, f"Previous\n{before}\n\nOpen cut\n{after}")
        else:
            describe(self.marker_text, "")
        self.update_seek()

    def selected_frame(self):
        if self.current is not self.work.project:
            return None
        index = self.tabs.index("current")
        if index == 0:
            row = self.captions.selection()
            if row and row.new:
                return row.new.start
        elif index == 1:
            row = self.markers.selection()
            if row and row.new:
                return row.new.frame
        return None

    def update_seek(self):
        frame = self.selected_frame()
        self.seek_button.configure(state="disabled" if frame is None else "normal")

    def seek(self):
        frame = self.selected_frame()
        if frame is not None:
            if self.tabs.index("current") == 0:
                cue = self.captions.selection().new
                if self.work.language.get() != cue.language:
                    self.work.language.set(cue.language)
                    self.work.refresh_track()
            self.work.seek(frame)

    def export(self):
        page = self.tabs.index("current")
        if page == 0:
            fields = ("state", "id", "language", "previous_time", "open_time", "fields",
                      "previous_speaker", "current_speaker", "previous_text", "open_text")
            rows = ((*self.caption_values(row), row.old_speaker, row.new_speaker,
                     row.old.text if row.old else "", row.new.text if row.new else "")
                    for row in self.captions.rows)
            self.save("caption-comparison.csv", text_csv(fields, rows))
        elif page == 1:
            fields = ("state", "id", "previous_frame", "open_frame", "previous_time",
                      "open_time", "text", "previous_text", "open_text")
            rows = ((*self.marker_values(row), row.old.text if row.old else "", row.new.text if row.new else "")
                    for row in self.markers.rows)
            self.save("marker-comparison.csv", text_csv(fields, rows))
        else:
            rows = (self.program_values(row) for row in self.programs.rows)
            self.save("program-comparison.csv", text_csv(("setting", "previous", "open"), rows))
