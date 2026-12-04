"""Edit the review profiles and speaker list used by the active workbench."""

from tkinter import ttk

from ..model.catalog import field_counts, project_identity, remove_speaker, remove_track, store_speaker, store_track
from ..quality.checks import inspect
from .reporting import Report, Table, describe, entry, note, subsection


class ProjectCatalog(Report):
    def __init__(self, work):
        self.work = work
        self.project = work.project
        self.selected_track = None
        self.selected_speaker = None
        super().__init__(work.root, "Project settings", "980x640")
        title_row = subsection(self.filters)
        self.title = entry(title_row, "Project title", value=self.project.title, width=42)
        ttk.Button(title_row, text="Apply title", command=self.update_title).pack(side="left")

        tabs = ttk.Notebook(self.data)
        tabs.pack(fill="both", expand=True)
        track_tab = ttk.Frame(tabs, padding=7)
        speaker_tab = ttk.Frame(tabs, padding=7)
        tabs.add(track_tab, text="Languages")
        tabs.add(speaker_tab, text="Speakers")
        self.build_tracks(track_tab)
        self.build_speakers(speaker_tab)
        self.refresh()

    def build_tracks(self, panel):
        controls = subsection(panel)
        self.language = entry(controls, "Code", width=9)
        self.track_title = entry(controls, "Track title", width=24)
        self.cps = entry(controls, "Chars/s", value="20", width=5)
        self.cells = entry(controls, "Cells", value="42", width=5)
        self.lines = entry(controls, "Lines", value="2", width=5)
        buttons = subsection(panel)
        ttk.Button(buttons, text="New profile", command=self.new_track).pack(side="left", padx=(0, 6))
        ttk.Button(buttons, text="Apply profile", command=self.apply_track).pack(side="left", padx=(0, 6))
        self.discard_track = ttk.Button(buttons, text="Remove profile", command=self.delete_track)
        self.discard_track.pack(side="left", padx=(0, 6))
        ttk.Button(buttons, text="Preview check impact", command=self.preview_track).pack(side="left")
        self.tracks = Table(panel, [("Language", 100), ("Track title", 250), ("Chars/s", 78),
                                    ("Cells", 68), ("Lines", 68), ("Captions", 85)], select=self.pick_track)
        self.track_details = note(panel, 5)

    def build_speakers(self, panel):
        controls = subsection(panel)
        self.speaker = entry(controls, "Speaker ID", width=17)
        self.speaker_title = entry(controls, "Credited name", width=30)
        buttons = subsection(panel)
        ttk.Button(buttons, text="New speaker", command=self.new_speaker).pack(side="left", padx=(0, 6))
        ttk.Button(buttons, text="Apply speaker", command=self.apply_speaker).pack(side="left", padx=(0, 6))
        self.discard_speaker = ttk.Button(buttons, text="Remove speaker", command=self.delete_speaker)
        self.discard_speaker.pack(side="left")
        self.speakers = Table(panel, [("Speaker ID", 150), ("Credited name", 350), ("Captions", 90)],
                              select=self.pick_speaker)

    def ensure_current(self):
        if self.project is not self.work.project:
            raise ValueError("Project content changed. Reopen settings to edit the latest project.")

    def update(self, calculate, *, active=None):
        try:
            self.ensure_current()
            project = calculate()
        except ValueError as error:
            self.message(error)
            return
        if active:
            self.work.language.set(active)
        self.work.refresh(project)
        self.project = project
        self.refresh()
        self.message("Project settings applied. Save the project to keep the changes on disk.")

    def refresh(self):
        languages, speakers = field_counts(self.project)
        self.tracks.replace(self.project.tracks,
                            lambda item: (item.language, item.title, item.max_cps, item.max_cells,
                                          item.max_lines, languages[item.language]))
        self.speakers.replace(self.project.speakers, lambda pair: (*pair, speakers[pair[0]]))
        self.summary.set(f"{self.project.version} · {len(languages)} language tracks · {len(speakers)} speakers")
        self.new_track()
        self.new_speaker()

    def update_title(self):
        self.update(lambda: project_identity(self.project, self.title.get()))

    def new_track(self):
        chosen = self.tracks.tree.selection()
        if chosen:
            self.tracks.tree.selection_remove(*chosen)
        self.pick_track(None)

    def pick_track(self, row):
        self.selected_track = row.language if row else None
        for field, value in zip((self.language, self.track_title, self.cps, self.cells, self.lines),
                                (row.language, row.title, row.max_cps, row.max_cells, row.max_lines)
                                if row else ("", "", 20, 42, 2), strict=True):
            field.set(str(value))
        self.discard_track.configure(state="normal" if row else "disabled")
        describe(self.track_details, "")

    def pending_profile(self):
        try:
            limits = (int(self.cps.get()), int(self.cells.get()), int(self.lines.get()))
        except ValueError as error:
            raise ValueError("Enter whole-number limits for speed, width and lines.") from error
        return store_track(self.project, self.language.get(), self.track_title.get(), *limits,
                           prior=self.selected_track)

    def apply_track(self):
        active = self.language.get().strip().lower() if self.selected_track == self.work.language.get() else None
        self.update(self.pending_profile, active=active)

    def delete_track(self):
        self.update(lambda: remove_track(self.project, self.selected_track))

    def preview_track(self):
        try:
            self.ensure_current()
            trial = self.pending_profile()
            language = self.language.get().strip().lower()
            before = inspect(self.project, (self.selected_track,)) if self.selected_track else ()
            after = inspect(trial, (language,))
        except ValueError as error:
            self.message(error)
            return
        keys = {(item.cue, item.rule) for item in before}
        additions = [item for item in after if (item.cue, item.rule) not in keys]
        lines = [f"{len(before)} checks before · {len(after)} after · {len(additions)} newly reported"]
        lines.extend(f"{item.cue} at frame {item.frame}: {item.detail}" for item in additions[:15])
        if len(additions) > 15:
            lines.append(f"{len(additions) - 15} additional findings are in the ordinary check list after applying.")
        describe(self.track_details, "\n".join(lines))
        self.status.set("")

    def new_speaker(self):
        chosen = self.speakers.tree.selection()
        if chosen:
            self.speakers.tree.selection_remove(*chosen)
        self.pick_speaker(None)

    def pick_speaker(self, row):
        self.selected_speaker = row[0] if row else None
        key, name = row or ("", "")
        self.speaker.set(key)
        self.speaker_title.set(name)
        self.discard_speaker.configure(state="normal" if row else "disabled")

    def apply_speaker(self):
        self.update(lambda: store_speaker(self.project, self.speaker.get(), self.speaker_title.get(),
                                          prior=self.selected_speaker))

    def delete_speaker(self):
        self.update(lambda: remove_speaker(self.project, self.selected_speaker))
