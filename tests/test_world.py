"""Tests for world generation, persistence and reproducibility."""

import sqlite3
import sys
import tempfile
import traceback
from pathlib import Path

import numpy as np

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))

import database.database as dbmod
from database.database import connection
from simulation.clock import initialize_clock, peek_simulation_date
from world.generator import generate_world
from world.storage import (
    WorldExistsError,
    WorldNotFoundError,
    create_world,
    ensure_world,
    get_world,
    load_world,
    world_exists,
)

RESULTS = []


def check(name, condition, detail=""):
    RESULTS.append((name, bool(condition)))
    print(("PASS " if condition else "FAIL ") + name + (f"  [{detail}]" if detail else ""))


def temp_db(name):
    path = Path(tempfile.gettempdir()) / f"mccntry-world-{name}.db"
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


def run():
    original_path = dbmod.DATABASE_PATH
    db_a = temp_db("a")
    db_b = temp_db("b")
    db_c = temp_db("c")

    try:
        dbmod.DATABASE_PATH = db_a
        initialize_clock()
        clock_before = clock_row(db_a)
        simulation_before = peek_simulation_date()

        check("no world initially", not world_exists())
        check("metadata is empty initially", get_world() is None)
        try:
            load_world()
            missing_raises = False
        except WorldNotFoundError:
            missing_raises = True
        check("loading a missing world raises", missing_raises)

        record = create_world(seed=1234, width=96, height=96)

        check("world is recorded", world_exists())
        check("stored seed is the reproducible seed", record["seed"] == 1234)
        check("terrain seed is recorded",
              isinstance(record["terrain_seed"], int)
              and record["terrain_seed"] >= 0)
        check("dimensions are stored",
              (record["width"], record["height"]) == (96, 96))
        check("summary is stored",
              record["summary"].get("land_ratio") is not None)
        check("clock not advanced by generation",
              clock_row(db_a) == clock_before)
        check("generation date uses simulation clock",
              record["simulation_date"] == simulation_before.isoformat())

        with connection() as db:
            event = db.execute("""
                SELECT description, data_json FROM events
                WHERE event_type = 'world_generated'
            """).fetchone()
            check("world generation event recorded", event is not None)
            check("event stores the seed",
                  event is not None and "1234" in event["data_json"])

        tiles, info, loaded = load_world()
        expected, _ = generate_world(96, 96, seed=1234)

        check("reloaded tiles match the generated world",
              np.array_equal(tiles, expected))
        check("tiles are int16 with the stored shape",
              tiles.dtype == np.int16 and tiles.shape == (96, 96))
        check("terrain seed matches on reload",
              info["seed"] == record["terrain_seed"])
        check("tile values are valid",
              tiles.min() >= 0 and tiles.max() <= 6)

        summary = record["summary"]
        check("summary counts cover every tile",
              sum(summary["tile_counts"].values()) == 96 * 96)
        check("land ratio is plausible",
              0.0 <= summary["land_ratio"] <= 1.0,
              f"{summary['land_ratio']:.3f}")

        try:
            create_world(seed=999, width=96, height=96)
            duplicate_blocked = False
        except WorldExistsError:
            duplicate_blocked = True
        check("second world generation refused", duplicate_blocked)
        check("ensure_world is a no-op when a world exists",
              ensure_world(seed=555) is None)

        try:
            create_world(seed=-1, width=96, height=96)
            negative_blocked = False
        except ValueError:
            negative_blocked = True
        check("negative seeds rejected", negative_blocked)

        try:
            create_world(seed=1, width=0, height=96)
            size_blocked = False
        except ValueError:
            size_blocked = True
        check("invalid dimensions rejected", size_blocked)

        # Restart: metadata and terrain survive.
        initialize_clock()
        check("world survives restart", world_exists())
        check("world metadata survives restart",
              get_world()["seed"] == 1234)

        # Reproducibility across databases.
        dbmod.DATABASE_PATH = db_b
        initialize_clock()
        create_world(seed=1234, width=96, height=96)
        tiles_b, _, _ = load_world()
        check("same seed reproduces the same world",
              np.array_equal(tiles_b, expected))

        dbmod.DATABASE_PATH = db_c
        initialize_clock()
        create_world(seed=4321, width=96, height=96)
        tiles_c, _, _ = load_world()
        check("different seed produces a different world",
              not np.array_equal(tiles_c, expected))

        # A world generated without an explicit seed is still reproducible.
        dbmod.DATABASE_PATH = temp_db("random")
        initialize_clock()
        random_record = create_world(width=64, height=64)
        random_tiles, _, _ = load_world()
        rebuilt, _ = generate_world(64, 64, seed=random_record["seed"])
        check("randomly seeded world is reproducible",
              np.array_equal(random_tiles, rebuilt))

    finally:
        dbmod.DATABASE_PATH = original_path
        for path in (
            db_a,
            db_b,
            db_c,
            Path(tempfile.gettempdir()) / "mccntry-world-random.db",
        ):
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
