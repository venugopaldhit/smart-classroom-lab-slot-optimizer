"""Main window: one notebook tab per screen in report section 6.16."""
import tkinter as tk
from tkinter import ttk

from database import Database
from ui.availability_tab import AvailabilityTab
from ui.dashboard_tab import DashboardTab
from ui.generate_tab import GenerateTab
from ui.reports_tab import ReportsTab
from ui.timetable_tab import TimetableTab
from ui.widgets import EntityTab, build_specs


class App(tk.Tk):
    def __init__(self, db: Database):
        super().__init__()
        self.db = db
        self.title("Smart Classroom & Lab Slot Optimizer")
        self.geometry("1150x720")
        self.minsize(900, 600)

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True)
        specs = build_specs(db)

        self.tabs = []

        def add(frame, title):
            self.notebook.add(frame, text=title)
            self.tabs.append(frame)
            return frame

        add(DashboardTab(self.notebook, db, on_change=self.refresh_current), "Dashboard")
        add(EntityTab(self.notebook, db, specs["course"]), "Courses")
        add(EntityTab(self.notebook, db, specs["faculty"]), "Faculty")
        add(EntityTab(self.notebook, db, specs["room"]), "Rooms")
        add(EntityTab(self.notebook, db, specs["group"]), "Student groups")
        add(EntityTab(self.notebook, db, specs["slot"]), "Time slots")
        add(AvailabilityTab(self.notebook, db), "Availability")
        add(GenerateTab(self.notebook, db), "Generate")
        add(TimetableTab(self.notebook, db, on_change=None), "Timetable")
        add(ReportsTab(self.notebook, db), "Reports")

        self.notebook.bind("<<NotebookTabChanged>>", lambda _e: self.refresh_current())
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.refresh_current()

    def refresh_current(self):
        """Reload the visible tab from the database (so it never shows stale data)."""
        idx = self.notebook.index(self.notebook.select())
        self.tabs[idx].refresh()

    def _close(self):
        self.db.close()
        self.destroy()
