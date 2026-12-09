"""Hard-constraint checking (the "Conflict Validator" module).

Two entry points:

* ``hard_violation``     - used by the scheduler for every candidate
                           (room, block of slots) *before* it is accepted.
* ``validate_schedule``  - an independent re-check of a finished timetable
                           (algorithm step 5: "validate the final schedule again").
"""
from __future__ import annotations

from collections import defaultdict
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from models import Course, Entry, Problem, Room, TimeSlot, Violation

# Theory courses are kept out of lab rooms so labs stay free for lab courses.
THEORY_IN_LABS_ALLOWED = False


class Reservations:
    """Which rooms / faculty / groups are already busy in which slots."""

    def __init__(self) -> None:
        self.rooms: Set[Tuple[str, int]] = set()
        self.faculty: Set[Tuple[str, int]] = set()
        self.groups: Set[Tuple[str, int]] = set()

    def add(self, course: Course, room_id: str, slot_ids: Iterable[int]) -> None:
        for sid in slot_ids:
            self.rooms.add((room_id, sid))
            self.faculty.add((course.faculty_id, sid))
            self.groups.add((course.group_id, sid))

    def remove(self, course: Course, room_id: str, slot_ids: Iterable[int]) -> None:
        for sid in slot_ids:
            self.rooms.discard((room_id, sid))
            self.faculty.discard((course.faculty_id, sid))
            self.groups.discard((course.group_id, sid))

    @classmethod
    def from_entries(
        cls, problem: Problem, entries: Iterable[Entry], skip: Optional[Tuple[str, int]] = None
    ) -> "Reservations":
        """Build reservations from entries, optionally ignoring one (course, session_no)."""
        res = cls()
        for e in entries:
            if skip is not None and (e.course_id, e.session_no) == skip:
                continue
            course = problem.course_map.get(e.course_id)
            if course is not None:
                res.add(course, e.room_id, [e.slot_id])
        return res


def room_type_ok(course: Course, room: Room) -> bool:
    if course.needs_lab:
        return room.room_type == "Lab"
    return THEORY_IN_LABS_ALLOWED or room.room_type != "Lab"


def hard_violation(
    problem: Problem,
    res: Reservations,
    course: Course,
    room: Room,
    window: Sequence[TimeSlot],
) -> Optional[Violation]:
    """Return the first hard-constraint violation for this candidate, or None if valid."""
    if room.capacity < course.expected_students:
        return Violation(
            "CAPACITY",
            f"{room.room_name} seats {room.capacity} but {course.course_id} has "
            f"{course.expected_students} students",
        )
    if not room_type_ok(course, room):
        need = "a lab" if course.needs_lab else "a classroom"
        return Violation(
            "ROOM_TYPE", f"{course.course_id} needs {need}; {room.room_name} is a {room.room_type}"
        )
    for s in window:
        if (room.room_id, s.slot_id) in problem.room_unavailable:
            return Violation("ROOM_UNAVAILABLE", f"{room.room_name} is unavailable at {s.label}")
        if (course.faculty_id, s.slot_id) in problem.faculty_unavailable:
            name = problem.faculty_map[course.faculty_id].name
            return Violation("FACULTY_UNAVAILABLE", f"{name} is unavailable at {s.label}")
    for s in window:
        if (room.room_id, s.slot_id) in res.rooms:
            return Violation("ROOM_CLASH", f"{room.room_name} is already booked at {s.label}")
        if (course.faculty_id, s.slot_id) in res.faculty:
            name = problem.faculty_map[course.faculty_id].name
            return Violation("FACULTY_CLASH", f"{name} already teaches at {s.label}")
        if (course.group_id, s.slot_id) in res.groups:
            return Violation(
                "GROUP_CLASH", f"Group {course.group_id} already has a class at {s.label}"
            )
    return None


def validate_schedule(problem: Problem, entries: Iterable[Entry]) -> List[Violation]:
    """Check a finished timetable from scratch. An empty list means it is valid."""
    out: List[Violation] = []
    entries = list(entries)
    room_seen: Dict[Tuple[str, int], Entry] = {}
    fac_seen: Dict[Tuple[str, int], Entry] = {}
    grp_seen: Dict[Tuple[str, int], Entry] = {}
    sessions: Dict[Tuple[str, int], List[Entry]] = defaultdict(list)

    for e in entries:
        course = problem.course_map.get(e.course_id)
        room = problem.room_map.get(e.room_id)
        slot = problem.slot_map.get(e.slot_id)
        if course is None or room is None or slot is None:
            out.append(Violation("REFERENCE", f"Entry {e} refers to an unknown course/room/slot"))
            continue
        sessions[(e.course_id, e.session_no)].append(e)

        if (e.room_id, e.slot_id) in room_seen:
            out.append(Violation("ROOM_CLASH", f"{room.room_name} double-booked at {slot.label}"))
        room_seen[(e.room_id, e.slot_id)] = e

        key = (course.faculty_id, e.slot_id)
        if key in fac_seen:
            name = problem.faculty_map[course.faculty_id].name
            out.append(Violation("FACULTY_CLASH", f"{name} double-booked at {slot.label}"))
        fac_seen[key] = e

        key = (course.group_id, e.slot_id)
        if key in grp_seen:
            out.append(Violation("GROUP_CLASH", f"Group {course.group_id} double-booked at {slot.label}"))
        grp_seen[key] = e

        if room.capacity < course.expected_students:
            out.append(
                Violation(
                    "CAPACITY",
                    f"{course.course_id} ({course.expected_students}) exceeds {room.room_name} "
                    f"capacity {room.capacity}",
                )
            )
        if not room_type_ok(course, room):
            out.append(
                Violation("ROOM_TYPE", f"{course.course_id} is in unsuitable room {room.room_name}")
            )
        if (e.room_id, e.slot_id) in problem.room_unavailable:
            out.append(Violation("ROOM_UNAVAILABLE", f"{room.room_name} unavailable at {slot.label}"))
        if key_fac_unavailable(problem, course, e.slot_id):
            out.append(
                Violation("FACULTY_UNAVAILABLE", f"{course.faculty_id} unavailable at {slot.label}")
            )

    per_course: Dict[str, Set[int]] = defaultdict(set)
    for (cid, sno), es in sessions.items():
        course = problem.course_map[cid]
        per_course[cid].add(sno)
        slots = sorted((problem.slot_map[x.slot_id] for x in es), key=lambda s: s.period_no)
        same_room = len({x.room_id for x in es}) == 1
        same_day = len({s.day for s in slots}) == 1
        contiguous = all(
            slots[i + 1].period_no == slots[i].period_no + 1 for i in range(len(slots) - 1)
        )
        if len(es) != course.duration or not (same_room and same_day and contiguous):
            out.append(
                Violation(
                    "DURATION",
                    f"{cid} session {sno} must occupy {course.duration} contiguous period(s) "
                    f"in one room on one day",
                )
            )
    for cid, nums in per_course.items():
        if len(nums) > problem.course_map[cid].sessions_per_week:
            out.append(Violation("EXTRA_SESSION", f"{cid} has more sessions than required per week"))
    return out


def key_fac_unavailable(problem: Problem, course: Course, slot_id: int) -> bool:
    return (course.faculty_id, slot_id) in problem.faculty_unavailable
