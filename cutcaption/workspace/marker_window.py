"""Create, navigate and remove review points on the open program."""

from tkinter import messagebox, ttk

from ..model.markers import adjacent_marker, marker_rows, place_marker, remove_marker
from ..release.tables import text_csv
from .reporting import Report, Table, describe, entry, note, subsection


class TimelineMarkers(Report):
    def __init__(self, work):
        self.work = work
        self.project = work.project
        self.prior = None
        super().__init__(work.root, "Timeline markers", "980x670")
        search = subsection(self.filters)
        self.query = entry(search, "Find marker", width=28)
        ttk.Button(search, text="Search", command=self.refresh).pack(side="left")

        inputs = subsection(self.filters)
        self.id = entry(inputs, "ID", width=17)
        self.frame = entry(inputs, "Frame", width=7)
        ttk.Button(inputs, text="Use playhead", command=self.use_playhead).pack(side="left")
        description = subsection(self.filters)
        self.description = entry(description, "Description", width=51)
        ttk.Button(description, text="Apply marker", command=self.apply).pack(side="left")
        self.delete_button = ttk.Button(description, text="Remove", command=self.delete)
        self.delete_button.pack(side="left", padx=(6, 0))
        self.table = Table(self.data, [
            ("Marker", 130), ("Program frame", 110), ("Shot", 115), ("Source", 115),
            ("Source frame", 105), ("Program tick", 115), ("Description", 220),
        ], select=self.pick, activate=self.seek)
        self.details = note(self.data, 4)
        self.button("Save marker register CSV…", self.export)
        self.button("Next marker", lambda: self.step(True))
        self.button("Previous marker", lambda: self.step(False))
        self.seek_button = self.button("Seek to marker", self.seek)
        self.button("New marker", self.new_marker)
        self.refresh()

    @staticmethod
    def values(point):
        return (point.marker.id, point.marker.frame, point.shot, point.source,
                point.source_frame, point.tick, point.marker.text)

    def current(self):
        if self.project is not self.work.project:
            self.message("The project changed. Reopen the marker editor.")
            return False
        return True

    def use_playhead(self):
        if self.current():
            self.frame.set(str(self.work.frame))

    def refresh(self):
        rows = marker_rows(self.project, self.query.get())
        self.table.replace(rows, self.values)
        self.summary.set(f"{len(rows)} of {len(self.project.markers)} markers · {self.project.version}")
        self.pick(None)

    def new_marker(self):
        selected = self.table.tree.selection()
        if selected:
            self.table.tree.selection_remove(*selected)
        self.pick(None)

    def pick(self, point):
        marker = point.marker if point else None
        self.prior = marker.id if marker else None
        self.id.set(marker.id if marker else "")
        self.description.set(marker.text if marker else "")
        self.frame.set(str(marker.frame if marker else self.work.frame))
        self.delete_button.configure(state="normal" if marker else "disabled")
        self.seek_button.configure(state="normal" if marker else "disabled")
        details = ""
        if point:
            details = (f"{marker.text}\n{point.shot} · source {point.source} at frame {point.source_frame}\n"
                       f"Program frame {marker.frame} begins at tick {point.tick}.")
        describe(self.details, details)

    def seek(self):
        point = self.table.selection()
        if point and self.current():
            self.work.pause()
            self.work.seek(point.marker.frame)

    def step(self, forward):
        if not self.current():
            return
        point = adjacent_marker(self.project, self.work.frame, forward)
        if point is None:
            self.message("No marker in that direction.")
            return
        self.work.pause()
        self.work.seek(point.marker.frame)
        for position, row in enumerate(self.table.rows):
            if row.marker.id == point.marker.id:
                self.table.tree.selection_set(str(position))
                self.table.tree.see(str(position))
                break
        self.status.set(point.marker.text)

    def apply(self):
        if not self.current():
            return
        try:
            project = place_marker(self.project, self.id.get(), int(self.frame.get()),
                                   self.description.get(), prior=self.prior)
        except ValueError as error:
            self.message(error)
            return
        self.publish(project, "Marker saved in the project.")

    def delete(self):
        if not self.prior or not self.current():
            return
        if not messagebox.askyesno("Remove marker", f"Remove the marker {self.prior}?",
                                   parent=self.window):
            return
        try:
            project = remove_marker(self.project, self.prior)
        except ValueError as error:
            self.message(error)
            return
        self.publish(project, "Marker removed from the project.")

    def publish(self, project, status):
        self.work.refresh(project)
        self.project = project
        self.refresh()
        self.message(status)

    def export(self):
        columns = ("id", "frame", "shot", "source", "source_frame", "program_tick", "description")
        self.save("review-markers.csv", text_csv(columns, map(self.values, self.table.rows)))
