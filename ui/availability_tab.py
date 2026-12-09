"""Faculty / room availability editor: tick the slots when the resource IS available."""
import tkinter as tk
from tkinter import messagebox, ttk

from database import Database
from models import Problem


class AvailabilityTab(ttk.Frame):
    def __init__(self, parent, db: Database, on_change=None):
        super().__init__(parent)
        self.db = db
        self.on_change = on_change
        self.kind = tk.StringVar(value="faculty")
        self.item = tk.StringVar()
        self.checks = {}  # slot_id -> IntVar (1 = available)

        top = ttk.Frame(self)
        top.pack(fill="x", padx=10, pady=8)
        ttk.Radiobutton(top, text="Faculty", variable=self.kind, value="faculty",
                        command=self._load_items).pack(side="left", padx=4)
        ttk.Radiobutton(top, text="Room", variable=self.kind, value="room",
                        command=self._load_items).pack(side="left", padx=4)
        self.combo = ttk.Combobox(top, textvariable=self.item, state="readonly", width=34)
        self.combo.pack(side="left", padx=10)
        self.combo.bind("<<ComboboxSelected>>", lambda _e: self._load_grid())
        ttk.Button(top, text="Select all", command=lambda: self._set_all(1)).pack(side="left", padx=3)
        ttk.Button(top, text="Clear all", command=lambda: self._set_all(0)).pack(side="left", padx=3)
        ttk.Button(top, text="Save availability", command=self.save).pack(side="left", padx=10)

        ttk.Label(
            self,
            text="Ticked = available. Unticked slots will never be used for the selected faculty/room.",
        ).pack(anchor="w", padx=12)
        self.grid_frame = ttk.Frame(self)
        self.grid_frame.pack(anchor="nw", padx=12, pady=10)
        self.owner_ids = []

    def refresh(self):
        self._load_items()

    def _load_items(self):
        if self.kind.get() == "faculty":
            rows = self.db.list_rows("faculty")
            self.owner_ids = [r["faculty_id"] for r in rows]
            names = [f"{r['faculty_id']} - {r['name']}" for r in rows]
        else:
            rows = self.db.list_rows("room")
            self.owner_ids = [r["room_id"] for r in rows]
            names = [f"{r['room_id']} - {r['room_name']}" for r in rows]
        self.combo["values"] = names
        if names:
            self.combo.current(0)
        else:
            self.item.set("")
        self._load_grid()

    def _owner(self):
        idx = self.combo.current()
        return self.owner_ids[idx] if 0 <= idx < len(self.owner_ids) else None

    def _load_grid(self):
        for child in self.grid_frame.winfo_children():
            child.destroy()
        self.checks = {}
        slots = self.db.list_rows("time_slot")
        owner = self._owner()
        if not slots or owner is None:
            ttk.Label(self.grid_frame, text="Add time slots and faculty/rooms first.").pack()
            return
        unavailable = self.db.get_unavailable(self.kind.get(), owner)
        days = sorted({s["day"] for s in slots}, key=Problem.day_index)
        periods = sorted({s["period_no"] for s in slots})
        time_of = {}
        for s in slots:
            time_of[s["period_no"]] = f"{s['start_time']}-{s['end_time']}"
        ttk.Label(self.grid_frame, text="Period").grid(row=0, column=0, padx=6, pady=2)
        for c, d in enumerate(days, 1):
            ttk.Label(self.grid_frame, text=d, font=("TkDefaultFont", 9, "bold")).grid(row=0, column=c, padx=8)
        for r, p in enumerate(periods, 1):
            ttk.Label(self.grid_frame, text=f"P{p}  {time_of[p]}").grid(row=r, column=0, sticky="w", padx=6)
        for s in slots:
            var = tk.IntVar(value=0 if s["slot_id"] in unavailable else 1)
            self.checks[s["slot_id"]] = var
            ttk.Checkbutton(self.grid_frame, variable=var).grid(
                row=periods.index(s["period_no"]) + 1, column=days.index(s["day"]) + 1
            )

    def _set_all(self, value):
        for var in self.checks.values():
            var.set(value)

    def save(self):
        owner = self._owner()
        if owner is None:
            return
        unavailable = [sid for sid, var in self.checks.items() if not var.get()]
        self.db.set_unavailable(self.kind.get(), owner, unavailable)
        messagebox.showinfo("Saved", f"Availability saved ({len(unavailable)} unavailable slot(s)).",
                            parent=self)
        if self.on_change:
            self.on_change()
