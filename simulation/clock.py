from datetime import datetime, timezone, timedelta

from database.database import connection, initialize_database, transaction

# Configuration
START_DATE = datetime(1, 1, 1)

# 60 simulated days per real day.
# This means 1 real second = 1 simulated minute.
SIMULATION_SPEED = 60


def initialize_clock():
    # Create saves/, the database and any missing tables. Idempotent, so
    # an existing clock row is never reset or overwritten.
    initialize_database()

    with transaction() as db:
        result = db.execute(
            "SELECT id FROM clock WHERE id = 1"
        ).fetchone()

        if result is None:
            now = datetime.now(timezone.utc)

            db.execute("""
                INSERT INTO clock
                (id, simulation_date, last_real_time)
                VALUES (1, ?, ?)
            """, (
                START_DATE.isoformat(),
                now.isoformat()
            ))


def advance_clock():
    with transaction() as db:
        result = db.execute("""
            SELECT simulation_date, last_real_time
            FROM clock WHERE id = 1
        """).fetchone()

        if result is None:
            raise RuntimeError("Clock has not been initialized")

        simulation_date = datetime.fromisoformat(result[0])
        last_real_time = datetime.fromisoformat(result[1])

        now = datetime.now(timezone.utc)

        elapsed = (now - last_real_time).total_seconds()

        # Ignore negative elapsed time if system clock moves backwards.
        elapsed = max(0, elapsed)

        # Convert real seconds into simulated seconds.
        simulated_seconds = elapsed * SIMULATION_SPEED

        simulation_date += timedelta(seconds=simulated_seconds)

        db.execute("""
            UPDATE clock
            SET simulation_date = ?,
                last_real_time = ?
            WHERE id = 1
        """, (
            simulation_date.isoformat(),
            now.isoformat()
        ))

        return simulation_date


def get_simulation_date():
    return advance_clock()


def peek_simulation_date():
    """Read the current simulation date without advancing the clock."""
    with connection() as db:
        result = db.execute(
            "SELECT simulation_date FROM clock WHERE id = 1"
        ).fetchone()

    if result is None:
        raise RuntimeError("Clock has not been initialized")

    return datetime.fromisoformat(result[0])
