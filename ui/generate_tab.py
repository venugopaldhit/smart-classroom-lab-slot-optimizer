"""Generate Timetable screen: weights, run, progress / errors."""
import tkinter as tk
from tkinter import ttk

from database import Database
from models import Weights
from reports import compute_metrics, format_metrics, format_unscheduled, unscheduled_sessions
from scheduler import generate


class GenerateTab(ttk.Frame):
    def __init__(self, parent, db: Database, on_change=None):
        super().__init__(parent)
        self.db = db
        self.on_change = on_change
        defaults = Weights()
        self.vars = {
            "faculty_gap": tk.DoubleVar(value=defaults.faculty_gap),
            "room_fit": tk.DoubleVar(value=defaults.room_fit),
            "consecutive": tk.DoubleVar(value=defaults.consecutive),
            "preferred_slot": tk.DoubleVar(value=defaults.preferred_slot),
            "same_day": tk.DoubleVar(value=defaults.same_day),
        }
        box = ttk.LabelFrame(self, text="Soft-constraint weights  (Score = w1*FacultyGap + w2*RoomFit + w3*Consecutive + w4*PreferredSlot + w5*SameDay)")
        box.pack(fill="x", padx=12, pady=10)
        names = [
            ("faculty_gap", "w1 Faculty gap"), ("room_fit", "w2 Room fit"),
            ("consecutive", "w3 Consecutive"), ("preferred_slot", "w4 Preferred slot"),
            ("same_day", "w5 Same-day spread"),
        ]
        for i, (key, label) in enumerate(names):
            ttk.Label(box, text=label).grid(row=0, column=i, padx=10, pady=(6, 0))
            ttk.Spinbox(box, from_=0, to=20, increment=0.5, width=6, textvariable=self.vars[key]).grid(
                row=1, column=i, padx=10, pady=(0, 8)
            )
        ttk.Button(self, text="Generate timetable", command=self.run).pack(anchor="w", padx=12, pady=4)
        self.output = tk.Text(self, height=24, wrap="word", font=("Courier", 10))
        self.output.pack(fill="both", expand=True, padx=12, pady=8)
        self.output.insert("end", "Press 'Generate timetable' to run the scheduler.\n")
        self.output.config(state="disabled")

    def refresh(self):
        pass

    def _write(self, text):
        self.output.config(state="normal")
        self.output.delete("1.0", "end")
        self.output.insert("end", text)
        self.output.config(state="disabled")

    def run(self):
        try:
            w = Weights(**{k: float(v.get()) for k, v in self.vars.items()})
        except (tk.TclError, ValueError):
            self._write("Weights must be numbers.")
            return
        problem = self.db.load_problem()
        if not problem.courses or not problem.rooms or not problem.slots:
            self._write("Add at least one course, one room and one time slot before generating.")
            return
        result = generate(problem, w)
        self.db.save_schedule(result.entries)  # replaces the previous schedule
        metrics = compute_metrics(problem, result.entries, result.elapsed)
        text = format_metrics(metrics) + "\n\n" + format_unscheduled(
            unscheduled_sessions(problem, result.entries)
        )
        self._write(text)
        if self.on_change:
            self.on_change()
