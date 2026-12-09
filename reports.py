"""Timetable rows, metrics, unscheduled-session report and CSV export."""
from __future__ import annotations

import csv
import os
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from models import Entry, Problem, Unscheduled
from scheduler import diagnose
from validator import Reservations, validate_schedule

CSV_COLUMNS = ["Day", "Period", "Start", "End", "Course", "Title", "Faculty", "Room", "Group"]


def timetable_rows(problem: Problem, entries: Iterable[Entry]) -> List[Dict[str, Any]]:
    """One row per occupied (room, slot), sorted by day and period."""
    rows = []
    for e in entries:
        course = problem.course_map.get(e.course_id)
        slot = problem.slot_map.get(e.slot_id)
        room = problem.room_map.get(e.room_id)
        if not (course and slot and room):
            continue
        rows.append(
            {
                "Day": slot.day,
                "Period": slot.period_no,
                "Start": slot.start_time,
                "End": slot.end_time,
                "Course": course.course_id,
                "Title": course.title,
                "Faculty": problem.faculty_map[course.faculty_id].name,
                "FacultyID": course.faculty_id,
                "Room": room.room_name,
                "RoomID": room.room_id,
                "Group": course.group_id,
                "Session": e.session_no,
                "SlotID": e.slot_id,
            }
        )
    rows.sort(key=lambda r: (Problem.day_index(r["Day"]), r["Period"], r["Room"]))
    return rows


def filter_rows(rows: Sequence[Dict[str, Any]], by: str, value: str) -> List[Dict[str, Any]]:
    """Filter by 'Faculty' (id), 'Group' (id), 'Room' (id) or 'Day'. 'All' returns everything."""
    column = {"Faculty": "FacultyID", "Group": "Group", "Room": "RoomID", "Day": "Day"}.get(by)
    if column is None or not value:
        return list(rows)
    return [r for r in rows if r[column] == value]


def export_csv(rows: Iterable[Dict[str, Any]], path: str) -> int:
    """Write the timetable to CSV and return the number of rows written."""
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    count = 0
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for r in rows:
            writer.writerow(r)
            count += 1
    return count


def scheduled_sessions(entries: Iterable[Entry]) -> Set[Tuple[str, int]]:
    return {(e.course_id, e.session_no) for e in entries}


def required_sessions(problem: Problem) -> int:
    return sum(c.sessions_per_week for c in problem.courses)


def unscheduled_sessions(problem: Problem, entries: Sequence[Entry]) -> List[Unscheduled]:
    """Sessions that are required but not in the timetable, each with a reason."""
    done = scheduled_sessions(entries)
    state = Reservations.from_entries(problem, entries)
    out = []
    for c in problem.courses:
        for n in range(1, c.sessions_per_week + 1):
            if (c.course_id, n) not in done:
                out.append(Unscheduled(c.course_id, n, diagnose(problem, state, c)))
    return out


def faculty_gaps(problem: Problem, entries: Iterable[Entry]) -> int:
    """Total idle periods between a faculty member's first and last class each day."""
    periods: Dict[Tuple[str, str], Set[int]] = defaultdict(set)
    for e in entries:
        course = problem.course_map.get(e.course_id)
        slot = problem.slot_map.get(e.slot_id)
        if course and slot:
            periods[(course.faculty_id, slot.day)].add(slot.period_no)
    return sum(max(p) - min(p) + 1 - len(p) for p in periods.values() if len(p) > 1)


def compute_metrics(
    problem: Problem, entries: Sequence[Entry], elapsed: Optional[float] = None
) -> Dict[str, Any]:
    """The validation metrics from report section 7.3."""
    violations = validate_schedule(problem, entries)
    required = required_sessions(problem)
    scheduled = len(scheduled_sessions(entries))
    available_room_periods = len(problem.rooms) * len(problem.slots) - len(problem.room_unavailable)
    occupied = len(entries)
    per_room = {}
    for room in problem.rooms:
        avail = len(problem.slots) - sum(1 for (rid, _) in problem.room_unavailable if rid == room.room_id)
        used = sum(1 for e in entries if e.room_id == room.room_id)
        per_room[room.room_name] = (used, avail, 100.0 * used / avail if avail else 0.0)
    return {
        "violations": violations,
        "sessions_scheduled": scheduled,
        "sessions_required": required,
        "scheduled_ratio": scheduled / required if required else 0.0,
        "room_utilization": 100.0 * occupied / available_room_periods if available_room_periods else 0.0,
        "per_room": per_room,
        "faculty_gaps": faculty_gaps(problem, entries),
        "unscheduled": required - scheduled,
        "elapsed": elapsed,
    }


def format_metrics(m: Dict[str, Any]) -> str:
    lines = [
        "VALIDATION METRICS",
        "------------------",
        f"Hard-constraint violations : {len(m['violations'])}",
        f"Sessions scheduled/required: {m['sessions_scheduled']} / {m['sessions_required']}"
        f"  ({100 * m['scheduled_ratio']:.1f}%)",
        f"Unscheduled sessions       : {m['unscheduled']}",
        f"Room utilization           : {m['room_utilization']:.1f}%",
        f"Faculty gaps (idle periods): {m['faculty_gaps']}",
    ]
    if m.get("elapsed") is not None:
        lines.append(f"Generation time            : {m['elapsed']:.4f} seconds")
    lines.append("")
    lines.append("Per-room utilization:")
    for name, (used, avail, pct) in m["per_room"].items():
        lines.append(f"  {name:<18} {used:>3}/{avail:<3} periods  {pct:5.1f}%")
    if m["violations"]:
        lines.append("")
        lines.append("VIOLATIONS:")
        lines.extend(f"  [{v.code}] {v.message}" for v in m["violations"])
    return "\n".join(lines)


def format_unscheduled(items: Sequence[Unscheduled]) -> str:
    if not items:
        return "All required sessions are scheduled."
    lines = ["UNSCHEDULED SESSIONS", "--------------------"]
    lines.extend(f"{u.course_id} session {u.session_no}: {u.reason}" for u in items)
    return "\n".join(lines)
