"""Constraint-based heuristic scheduler (report sections 6.12 - 6.14).

1. Expand each course into weekly sessions.
2. Sort sessions most-constrained first.
3. For each session: build candidate (room, slot-block) pairs, discard those
   that break a hard constraint, score the rest with the soft-constraint
   penalty and take the lowest score.
4. If no candidate exists, record the session as unscheduled with a reason.

This is plain algorithmic scheduling - no AI / machine learning.
"""
from __future__ import annotations

import time
from collections import Counter, defaultdict
from typing import Dict, List, Optional, Sequence, Set, Tuple

from models import (
    Course,
    Entry,
    Problem,
    Room,
    ScheduleResult,
    TimeSlot,
    Unscheduled,
    Violation,
    Weights,
)
from validator import Reservations, hard_violation


class State(Reservations):
    """Reservations plus the extra bookkeeping the soft-constraint score needs."""

    def __init__(self) -> None:
        super().__init__()
        self.fac_periods: Dict[Tuple[str, str], Set[int]] = defaultdict(set)
        self.course_days: Dict[str, Set[str]] = defaultdict(set)

    def commit(self, course: Course, room: Room, window: Sequence[TimeSlot]) -> None:
        self.add(course, room.room_id, [s.slot_id for s in window])
        for s in window:
            self.fac_periods[(course.faculty_id, s.day)].add(s.period_no)
            self.course_days[course.course_id].add(s.day)


# --------------------------------------------------------------------------
# Soft constraints
# --------------------------------------------------------------------------
def _gaps(periods: Set[int]) -> int:
    """Idle periods between the first and last class of a day."""
    if len(periods) < 2:
        return 0
    return max(periods) - min(periods) + 1 - len(periods)


def _longest_run(periods: Set[int]) -> int:
    best = run = 0
    prev = None
    for p in sorted(periods):
        run = run + 1 if prev is not None and p == prev + 1 else 1
        best = max(best, run)
        prev = p
    return best


def preference_penalty(
    state: State, course: Course, room: Room, window: Sequence[TimeSlot], w: Weights
) -> float:
    """Score = w1*FacultyGap + w2*RoomFit + w3*Consecutive + w4*PreferredSlot + w5*SameDay."""
    day = window[0].day
    before = state.fac_periods.get((course.faculty_id, day), set())
    after = before | {s.period_no for s in window}

    faculty_gap = _gaps(after) - _gaps(before)
    room_fit = (room.capacity - course.expected_students) / room.capacity
    consecutive = max(0, _longest_run(after) - w.max_consecutive) - max(
        0, _longest_run(before) - w.max_consecutive
    )
    preferred = w.lab_preferred_periods if course.needs_lab else w.theory_preferred_periods
    preferred_slot = sum(1 for s in window if s.period_no not in preferred)
    same_day = 1 if day in state.course_days.get(course.course_id, ()) else 0

    return (
        w.faculty_gap * faculty_gap
        + w.room_fit * room_fit
        + w.consecutive * consecutive
        + w.preferred_slot * preferred_slot
        + w.same_day * same_day
    )


# --------------------------------------------------------------------------
# Ordering and diagnosis
# --------------------------------------------------------------------------
def _candidate_count(problem: Problem, course: Course) -> int:
    """How many (room, block) options a course has when nothing else is booked."""
    empty = Reservations()
    return sum(
        1
        for room in problem.rooms
        for window in problem.windows(course.duration)
        if hard_violation(problem, empty, course, room, window) is None
    )


def _ordered_sessions(problem: Problem) -> List[Tuple[Course, int]]:
    """Most-constrained courses first (fewest options, then longest, then largest)."""
    difficulty = {c.course_id: _candidate_count(problem, c) for c in problem.courses}
    courses = sorted(
        problem.courses,
        key=lambda c: (difficulty[c.course_id], -c.duration, -c.expected_students, c.course_id),
    )
    return [(c, n) for c in courses for n in range(1, c.sessions_per_week + 1)]


_REASON_TEXT = {
    "CAPACITY": "no room is large enough",
    "ROOM_TYPE": "no room of the required type",
    "ROOM_UNAVAILABLE": "room unavailable",
    "FACULTY_UNAVAILABLE": "faculty unavailable",
    "ROOM_CLASH": "rooms already booked",
    "FACULTY_CLASH": "faculty already teaching",
    "GROUP_CLASH": "student group already busy",
}


def diagnose(problem: Problem, state: Reservations, course: Course) -> str:
    """Explain why a session of `course` has no feasible placement."""
    windows = problem.windows(course.duration)
    if not windows:
        return f"no block of {course.duration} consecutive periods exists in the time slots"
    if not problem.rooms:
        return "no rooms have been defined"
    counts: Counter = Counter()
    for room in problem.rooms:
        for window in windows:
            v = hard_violation(problem, state, course, room, window)
            if v is not None:
                counts[v.code] += 1
    if not counts:
        return "no feasible placement found"
    top = counts.most_common(3)
    return "; ".join(f"{_REASON_TEXT.get(code, code)} ({n} options)" for code, n in top)


# --------------------------------------------------------------------------
# Main algorithm
# --------------------------------------------------------------------------
def generate(problem: Problem, weights: Optional[Weights] = None) -> ScheduleResult:
    t0 = time.perf_counter()
    w = weights or Weights()
    state = State()
    entries: List[Entry] = []
    unscheduled: List[Unscheduled] = []

    for course, session_no in _ordered_sessions(problem):
        best = None  # (sort_key, room, window)
        for room in problem.rooms:
            for window in problem.windows(course.duration):
                if hard_violation(problem, state, course, room, window) is not None:
                    continue
                score = preference_penalty(state, course, room, window, w)
                key = (score, problem.day_index(window[0].day), window[0].period_no, room.room_id)
                if best is None or key < best[0]:
                    best = (key, room, window)
        if best is None:
            unscheduled.append(Unscheduled(course.course_id, session_no, diagnose(problem, state, course)))
            continue
        _, room, window = best
        state.commit(course, room, window)
        entries.extend(Entry(course.course_id, room.room_id, s.slot_id, session_no) for s in window)

    return ScheduleResult(entries, unscheduled, time.perf_counter() - t0)


# --------------------------------------------------------------------------
# Manual editing: move one session; the validator can block it
# --------------------------------------------------------------------------
def move_session(
    problem: Problem,
    entries: Sequence[Entry],
    course_id: str,
    session_no: int,
    room_id: str,
    start_slot_id: int,
) -> Tuple[List[Entry], List[Violation]]:
    """Try to move a session. Returns (new_entries, violations).

    If violations is non-empty the move is rejected and the original entries
    are returned unchanged.
    """
    entries = list(entries)
    course = problem.course_map[course_id]
    room = problem.room_map[room_id]
    window = next(
        (wd for wd in problem.windows(course.duration) if wd[0].slot_id == start_slot_id), None
    )
    if window is None:
        start = problem.slot_map[start_slot_id].label
        return entries, [
            Violation("DURATION", f"A {course.duration}-period session cannot start at {start}")
        ]
    others = Reservations.from_entries(problem, entries, skip=(course_id, session_no))
    v = hard_violation(problem, others, course, room, window)
    if v is not None:
        return entries, [v]
    kept = [e for e in entries if (e.course_id, e.session_no) != (course_id, session_no)]
    kept.extend(Entry(course_id, room_id, s.slot_id, session_no) for s in window)
    return kept, []
