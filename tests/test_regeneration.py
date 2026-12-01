"""Tests for full civilization regeneration (world + citizens + parties)."""

import sqlite3
import sys
import tempfile
import traceback
from pathlib import Path

import numpy as np

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))

import database.database as dbmod
from database.database import connection, transaction
from simulation.citizens import generate_population, population_count
from simulation.clock import initialize_clock
from simulation.demographics import collect_statistics
from simulation.regeneration import regenerate_civilization
from world.generator import generate_world
from world.storage import create_world, get_world, load_world, world_exists

RESULTS = []


def check(name, condition, detail=""):
    RESULTS.append((name, bool(condition)))
    print(("PASS " if condition else "FAIL ") + name + (f"  [{detail}]" if detail else ""))


def temp_db(name):
    path = Path(tempfile.gettempdir()) / f"mccntry-regen-{name}.db"
    if path.exists():
        path.unlink()
    return path


def clock_row(path):
    conn = sqlite3.connect(path)
    try:
        return conn.execute(
            "SELECT simulation_date, last_real_time FROM clock"
        ).fetchone()
    finally:
        conn.close()


def citizen_rows(path):
    conn = sqlite3.connect(path)
    try:
        return conn.execute("""
            SELECT first_name, last_name, birth_date, gender, occupation,
                   education, monthly_income, wealth, happiness, party_id,
                   is_alive
            FROM citizens ORDER BY id
        """).fetchall()
    finally:
        conn.close()


def run():
    original_path = dbmod.DATABASE_PATH
    db_a = temp_db("a")
    db_b = temp_db("b")
    db_empty = temp_db("empty")

    try:
        # --- baseline civilization ------------------------------------------
        dbmod.DATABASE_PATH = db_a
        initialize_clock()
        clock_before = clock_row(db_a)

        create_world(seed=111, width=64, height=64)
        generate_population(seed=222)

        with connection() as db:
            old_max_id = db.execute("SELECT MAX(id) FROM citizens").fetchone()[0]
            db.execute("INSERT INTO parties (name) VALUES ('Old Party')")
            party_id = db.execute(
                "SELECT id FROM parties WHERE name = 'Old Party'"
            ).fetchone()[0]
            db.execute(
                "UPDATE citizens SET party_id = ? WHERE id = 1",
                (party_id,),
            )

        result = regenerate_civilization(
            world_seed=333,
            population_seed=444,
            width=64,
            height=64,
        )

        check("regeneration reports the new world seed",
              result["world"]["seed"] == 333)
        check("regeneration reports the new population seed",
              result["population"]["seed"] == 444)
        check("population is regenerated", population_count() == 1000)
        check("world exists after regeneration", world_exists())
        check("exactly one world remains",
              get_world()["seed"] == 333)

        with connection() as db:
            old_rows = db.execute(
                "SELECT COUNT(*) FROM citizens WHERE id <= ?",
                (old_max_id,),
            ).fetchone()[0]
            new_min_id = db.execute(
                "SELECT MIN(id) FROM citizens"
            ).fetchone()[0]
            party_count = db.execute(
                "SELECT COUNT(*) FROM parties"
            ).fetchone()[0]
            affiliated = db.execute(
                "SELECT COUNT(*) FROM citizens WHERE party_id IS NOT NULL"
            ).fetchone()[0]
            event_types = {
                row[0]: row[1]
                for row in db.execute("""
                    SELECT event_type, COUNT(*) FROM events
                    GROUP BY event_type
                """)
            }
            regen_event = db.execute("""
                SELECT data_json FROM events
                WHERE event_type = 'civilization_regenerated'
            """).fetchone()

        check("old citizens removed", old_rows == 0)
        check("citizen IDs are not reused", new_min_id > old_max_id,
              f"new min {new_min_id} > old max {old_max_id}")
        check("parties are cleared", party_count == 0)
        check("no citizen keeps a party", affiliated == 0)
        check("clock preserved by regeneration",
              clock_row(db_a) == clock_before)

        check("old population event kept",
              event_types.get("population_generated") == 1)
        check("old world event kept",
              event_types.get("world_generated") == 1)
        check("regeneration event recorded",
              event_types.get("civilization_regenerated") == 1)
        check("regeneration event stores both seeds",
              regen_event is not None
              and "333" in regen_event[0] and "444" in regen_event[0])

        tiles, info, record = load_world()
        expected, _ = generate_world(64, 64, seed=333)
        check("regenerated world matches its seed",
              np.array_equal(tiles, expected))
        check("terrain seed stored on regeneration",
              info["seed"] == record["terrain_seed"])

        stats = collect_statistics()
        with connection() as db:
            sql_avg = db.execute("""
                SELECT AVG(monthly_income), AVG(wealth), AVG(happiness)
                FROM citizens WHERE is_alive = 1
            """).fetchone()
        check("statistics reflect the new population",
              stats["total"] == 1000
              and sum(count for _, count in stats["genders"]) == 1000)
        check("regenerated statistics match SQL",
              abs(stats["avg_income"] - sql_avg[0]) < 1e-9
              and abs(stats["avg_wealth"] - sql_avg[1]) < 1e-9)

        # --- failure must not delete the current civilization ----------------
        try:
            regenerate_civilization(
                world_seed=-1,
                population_seed=555,
                width=64,
                height=64,
            )
            invalid_blocked = False
        except ValueError:
            invalid_blocked = True
        check("invalid world seed rejected", invalid_blocked)
        check("failed regeneration leaves citizens intact",
              population_count() == 1000)
        check("failed regeneration leaves world intact",
              get_world()["seed"] == 333)

        # --- reproducibility -------------------------------------------------
        dbmod.DATABASE_PATH = db_b
        initialize_clock()
        regenerate_civilization(
            world_seed=333,
            population_seed=444,
            width=64,
            height=64,
        )
        check("same seeds reproduce the same citizens",
              citizen_rows(db_b) == citizen_rows(db_a))
        tiles_b, _, _ = load_world()
        check("same seeds reproduce the same world",
              np.array_equal(tiles_b, expected))

        # --- regeneration works from an empty database ----------------------
        dbmod.DATABASE_PATH = db_empty
        initialize_clock()
        empty_result = regenerate_civilization(
            world_seed=7,
            population_seed=8,
            width=32,
            height=32,
        )
        check("regeneration works with no existing civilization",
              population_count() == 1000 and world_exists())
        check("empty-start regeneration reports its seeds",
              empty_result["world"]["seed"] == 7
              and empty_result["population"]["seed"] == 8)

    finally:
        dbmod.DATABASE_PATH = original_path
        for path in (db_a, db_b, db_empty):
            if path.exists():
                try:
                    path.unlink()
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
