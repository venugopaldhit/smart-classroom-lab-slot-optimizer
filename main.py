"""Smart Classroom & Lab Slot Optimizer - entry point.

    python main.py                 open the desktop application
    python main.py --demo          headless run: load sample data, generate,
                                   print metrics and export exports/timetable.csv
    python main.py --db my.db      use a different database file
"""
from __future__ import annotations

import argparse
import sys

from database import DEFAULT_DB_PATH, Database
from reports import (
    compute_metrics,
    export_csv,
    format_metrics,
    format_unscheduled,
    timetable_rows,
    unscheduled_sessions,
)
from scheduler import generate


def run_demo(db_path: str, csv_path: str) -> int:
    db = Database(db_path)
    db.load_sample_data(replace=True)
    problem = db.load_problem()
    result = generate(problem)
    db.save_schedule(result.entries)

    metrics = compute_metrics(problem, result.entries, result.elapsed)
    print(format_metrics(metrics))
    print()
    print(format_unscheduled(unscheduled_sessions(problem, result.entries)))
    rows = timetable_rows(problem, result.entries)
    n = export_csv(rows, csv_path)
    print(f"\nExported {n} rows to {csv_path}")
    db.close()
    return 0 if not metrics["violations"] else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Smart Classroom & Lab Slot Optimizer")
    parser.add_argument("--db", default=DEFAULT_DB_PATH, help="SQLite database file")
    parser.add_argument("--demo", action="store_true", help="run headless with sample data")
    parser.add_argument("--csv", default="exports/timetable.csv", help="CSV path used by --demo")
    args = parser.parse_args(argv)

    if args.demo:
        return run_demo(":memory:" if args.db == DEFAULT_DB_PATH else args.db, args.csv)

    try:
        from ui.app import App
    except ImportError as exc:  # tkinter missing
        print(f"Could not start the GUI ({exc}).")
        print("On Debian/Ubuntu install Tkinter with:  sudo apt install python3-tk")
        return 1
    App(Database(args.db)).mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
