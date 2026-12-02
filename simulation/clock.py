from datetime import datetime, timezone, timedelta

from database.database import connection, initialize_database, transaction

# Configuration
START_DATE = datetime(1, 1, 1)

# Simulation speed.
#
# advance_clock() multiplies elapsed real seconds by SIMULATION_SPEED, and
# the result is added as simulated seconds. SIMULATION_SPEED therefore also
# equals the number of simulated days per real day.
#
# Target: one real day = two simulated months. Calendar months vary in
# length, so this uses the average Gregorian month (365.2425 / 12 days).
AVERAGE_MONTH_DAYS = 365.2425 / 12.0
SIMULATED_MONTHS_PER_REAL_DAY = 2
SIMULATION_SPEED = SIMULATED_MONTHS_PER_REAL_DAY * AVERAGE_MONTH_DAYS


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
