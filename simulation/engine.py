"""Simulation engine for Microcountry.

The engine owns simulated-time progression for citizens:

* age and life stage are derived from birth_date and the current clock;
* mortality and reproduction run once per completed simulated month;
* a persisted checkpoint (engine_state) prevents a month from being
  processed twice, including across restarts.

The existing clock remains the only source of time.
"""

import random
from datetime import datetime

from database.database import transaction
from simulation import config, mortality, reproduction
from simulation.clock import advance_clock, peek_simulation_date
from simulation.lifecycle import (
    LIFE_STAGES,
    LIFE_STAGE_LABELS,
    LIFE_STAGE_ORDER,
    citizen_age,
    citizen_life_stage,
    life_stage_distribution,
    life_stage_for_age,
)

__all__ = [
    "LIFE_STAGES",
    "LIFE_STAGE_LABELS",
    "LIFE_STAGE_ORDER",
    "citizen_age",
    "citizen_life_stage",
    "initialize_engine",
    "life_stage_distribution",
    "life_stage_for_age",
    "process_pending",
    "tick",
]


def _next_month_start(moment):
    if moment.month == 12:
        return datetime(moment.year + 1, 1, 1)

    return datetime(moment.year, moment.month + 1, 1)


def _ensure_state(db, now):
    """Return (seed, checkpoint), creating the engine state if needed."""
    row = db.execute("""
        SELECT seed, last_processed_date
        FROM engine_state
        WHERE id = 1
    """).fetchone()

    if row is None:
        seed = random.SystemRandom().randrange(1, 2**31)
        db.execute("""
            INSERT INTO engine_state (id, last_processed_date, seed)
            VALUES (1, ?, ?)
        """, (now.isoformat(), seed))
        return seed, now

    if row["last_processed_date"] is None:
        db.execute("""
            UPDATE engine_state
            SET last_processed_date = ?
            WHERE id = 1
        """, (now.isoformat(),))
        return row["seed"], now

    return row["seed"], datetime.fromisoformat(row["last_processed_date"])


def initialize_engine():
    """Prepare the lifecycle checkpoint without advancing the clock.

    Called once at startup. On an existing save the checkpoint starts at the
    current simulation date, so the population is never back-processed.
    """
    now = peek_simulation_date()
    with transaction() as db:
        _ensure_state(db, now)
    return now


def process_pending(simulation_date=None):
    """Process every completed simulated month up to simulation_date.

    Returns a summary dict. Safe to call repeatedly: a month is only
    processed once because the checkpoint advances with it.
    """
    if simulation_date is None:
        simulation_date = peek_simulation_date()

    summary = {
        "months": 0,
        "births": 0,
        "deaths": 0,
        "checkpoint": simulation_date,
    }

    with transaction() as db:
        seed, checkpoint = _ensure_state(db, simulation_date)

        while True:
            boundary = _next_month_start(checkpoint)
            if boundary > simulation_date:
                break

            rng = random.Random(
                f"{seed}:{boundary.year:06d}-{boundary.month:02d}"
            )

            summary["deaths"] += mortality.process_month(db, boundary, rng)
            summary["births"] += reproduction.process_month(db, boundary, rng)

            checkpoint = boundary
            summary["months"] += 1

        if summary["months"]:
            db.execute("""
                UPDATE engine_state
                SET last_processed_date = ?
                WHERE id = 1
            """, (checkpoint.isoformat(),))
            summary["checkpoint"] = checkpoint

    return summary


def tick():
    """Advance the simulation clock, process elapsed months, return the date."""
    new_date = advance_clock()
    process_pending(new_date)
    return new_date
