"""Tests for the v0.1 citizen aging system."""

import sqlite3
import sys
import tempfile
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))

import database.database as dbmod
from database.database import connection, transaction
from simulation import engine
from simulation.calendar import format_date
from simulation.clock import initialize_clock
from simulation.demographics import collect_statistics, format_report

RESULTS = []


def check(name, condition, detail=""):
    RESULTS.append((name, bool(condition)))
    print(("PASS " if condition else "FAIL ") + name + (f"  [{detail}]" if detail else ""))


def temp_db(name):
    path = Path(tempfile.gettempdir()) / f"mccntry-aging-{name}.db"
    if path.exists():
        path.unlink()
    return path


def insert_citizen(db, first_name, birth_date):
    db.execute("""
        INSERT INTO citizens (
            first_name, last_name, birth_date, gender, occupation,
            education, monthly_income, wealth, happiness, party_id, is_alive
        ) VALUES (?, ?, ?, 'female', 'unemployed', 'none', 0, 0, 50, NULL, 1)
    """, (first_name, "Test", birth_date))


def run():
    original_path = dbmod.DATABASE_PATH
    db_path = temp_db("main")

    try:
        # --- life-stage boundaries -----------------------------------------
        expected = {
            0: "child", 12: "child",
            13: "teen", 17: "teen",
            18: "adult", 39: "adult",
            40: "middle_aged", 59: "middle_aged",
            60: "senior", 74: "senior",
            75: "old", 100: "old", 150: "old",
        }
        wrong = {
            age: (engine.life_stage_for_age(age), stage)
            for age, stage in expected.items()
            if engine.life_stage_for_age(age) != stage
        }
        check("life-stage boundaries are exact", not wrong, str(wrong))

        try:
            engine.life_stage_for_age(-1)
            negative_blocked = False
        except ValueError:
            negative_blocked = True
        check("negative ages rejected", negative_blocked)

        reference = datetime(1, 1, 1)
        check("age uses birth date and reference date",
              engine.citizen_age("-0089-03-14", reference) == 89,
              str(engine.citizen_age("-0089-03-14", reference)))
        check("life stage follows the computed age",
              engine.citizen_life_stage("-0089-03-14", reference) == "old")

        # --- controlled advancement ----------------------------------------
        dbmod.DATABASE_PATH = db_path
        initialize_clock()

        # Jan 1, year 1; citizens turn a year older on March 1, which is
        # inside the ~61 simulated days produced by one real day of elapsed
        # time when one real day equals two simulated months.
        simulation_start = datetime(1, 1, 1)
        last_real_time = datetime.now(timezone.utc) - timedelta(days=1)
        with transaction() as db:
            db.execute(
                "UPDATE clock SET simulation_date = ?, last_real_time = ? "
                "WHERE id = 1",
                (simulation_start.isoformat(), last_real_time.isoformat()),
            )

        ages_before = (12, 17, 39, 59, 74)
        stages_before = ("child", "teen", "adult", "middle_aged", "senior")
        stages_after = ("teen", "adult", "middle_aged", "senior", "old")

        with transaction() as db:
            for age in ages_before:
                birth_year = 1 - age - 1  # birthday on March 1
                insert_citizen(
                    db,
                    f"Age{age}",
                    format_date(birth_year, 3, 1),
                )

        with connection() as db:
            birth_dates_before = [
                row[0] for row in db.execute(
                    "SELECT birth_date FROM citizens ORDER BY id"
                )
            ]

        actual_before = [
            engine.citizen_life_stage(birth_date)
            for birth_date in birth_dates_before
        ]
        check("citizens start in the expected stages",
              tuple(actual_before) == stages_before, str(actual_before))

        distribution_before = engine.life_stage_distribution()
        check("pre-tick stage distribution is correct",
              distribution_before == {
                  "child": 1, "teen": 1, "adult": 1,
                  "middle_aged": 1, "senior": 1, "old": 0,
              }, str(distribution_before))

        new_date = engine.tick()

        with connection() as db:
            birth_dates_after = [
                row[0] for row in db.execute(
                    "SELECT birth_date FROM citizens ORDER BY id"
                )
            ]

        check("tick advances the simulation clock",
              new_date > simulation_start, new_date.isoformat())
        check("birth dates never change",
              birth_dates_before == birth_dates_after)

        ages_after = [
            engine.citizen_age(birth_date) for birth_date in birth_dates_after
        ]
        check("citizens age by one year across their birthday",
              ages_after == [age + 1 for age in ages_before], str(ages_after))

        actual_after = [
            engine.citizen_life_stage(birth_date)
            for birth_date in birth_dates_after
        ]
        check("life stages update after the birthday",
              tuple(actual_after) == stages_after, str(actual_after))

        distribution_after = engine.life_stage_distribution()
        check("post-tick stage distribution is correct",
              distribution_after == {
                  "child": 0, "teen": 1, "adult": 1,
                  "middle_aged": 1, "senior": 1, "old": 1,
              }, str(distribution_after))

        # --- restart ---------------------------------------------------------
        initialize_clock()
        ages_restart = [
            engine.citizen_age(birth_date) for birth_date in birth_dates_after
        ]
        check("ages survive a restart",
              ages_restart == ages_after, str(ages_restart))
        check("stages survive a restart",
              engine.life_stage_distribution() == distribution_after)

        # --- report integration ---------------------------------------------
        stats = collect_statistics()
        check("report includes life stages",
              sum(count for _, count in stats["life_stages"]) == 5)
        check("report stage counts match the engine",
              dict(stats["life_stages"]) == {
                  "Child": 0, "Teen": 1, "Adult": 1,
                  "Middle-aged": 1, "Senior": 1, "Old": 1,
              }, str(stats["life_stages"]))
        check("report text shows life-stage section",
              "Life stage distribution" in format_report(stats))

        check("citizens are not duplicated or removed",
              len(birth_dates_after) == 5)

    finally:
        dbmod.DATABASE_PATH = original_path
        if db_path.exists():
            try:
                db_path.unlink()
            except PermissionError:
                pass

    failed = [name for name, ok in RESULTS if not ok]
    print()
    print(f"{len(RESULTS) - len(failed)}/{len(RESULTS)} checks passed")
    return not failed


if __name__ == "__main__":
    try:
        success = run()
    except Exception:
        traceback.print_exc()
        success = False
    sys.exit(0 if success else 1)
