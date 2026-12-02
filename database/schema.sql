-- Microcountry schema.
--
-- Applied by database.database.initialize_database(), which is idempotent.
-- The clock row itself is seeded by simulation.clock.initialize_clock() so
-- the simulation start date is defined in exactly one place.
--
-- All timestamps are stored as ISO 8601 text. Birth dates may use signed
-- expanded years (e.g. -0089-03-14) because the simulation starts in year 1.

-- Simulation clock (single row, preserved across restarts)
CREATE TABLE IF NOT EXISTS clock (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    simulation_date TEXT NOT NULL,
    last_real_time TEXT NOT NULL
);

-- Generated world (single persistent world; terrain is reproduced from seed)
CREATE TABLE IF NOT EXISTS worlds (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    seed INTEGER NOT NULL,
    terrain_seed INTEGER NOT NULL,
    width INTEGER NOT NULL CHECK (width > 0),
    height INTEGER NOT NULL CHECK (height > 0),
    simulation_date TEXT NOT NULL,
    generated_at TEXT NOT NULL
        DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    data_json TEXT
);

-- Political parties
CREATE TABLE IF NOT EXISTS parties (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    ideology TEXT,
    founded_date TEXT
);

-- Citizens (dead citizens are kept; ids are permanent via AUTOINCREMENT)
CREATE TABLE IF NOT EXISTS citizens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    first_name TEXT NOT NULL,
    last_name TEXT NOT NULL,
    birth_date TEXT NOT NULL,
    gender TEXT NOT NULL
        CHECK (gender IN ('male', 'female')),
    occupation TEXT NOT NULL,
    education TEXT NOT NULL
        CHECK (education IN ('none', 'primary', 'secondary', 'vocational', 'tertiary')),
    monthly_income INTEGER NOT NULL
        CHECK (monthly_income >= 0),
    wealth INTEGER NOT NULL
        CHECK (wealth >= 0),
    happiness INTEGER NOT NULL
        CHECK (happiness BETWEEN 0 AND 100),
    party_id INTEGER,
    is_alive INTEGER NOT NULL DEFAULT 1
        CHECK (is_alive IN (0, 1)),
    mother_id INTEGER,
    father_id INTEGER,
    death_date TEXT,
    created_at TEXT NOT NULL
        DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),

    FOREIGN KEY (party_id)
        REFERENCES parties(id)
        ON DELETE SET NULL,
    FOREIGN KEY (mother_id)
        REFERENCES citizens(id)
        ON DELETE SET NULL,
    FOREIGN KEY (father_id)
        REFERENCES citizens(id)
        ON DELETE SET NULL
);

-- Birth records (one row per newborn; child_id is unique)
CREATE TABLE IF NOT EXISTS births (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    child_id INTEGER NOT NULL UNIQUE,
    mother_id INTEGER,
    father_id INTEGER,
    simulation_date TEXT NOT NULL,

    UNIQUE (mother_id, simulation_date),

    FOREIGN KEY (child_id)
        REFERENCES citizens(id)
        ON DELETE CASCADE,
    FOREIGN KEY (mother_id)
        REFERENCES citizens(id)
        ON DELETE SET NULL,
    FOREIGN KEY (father_id)
        REFERENCES citizens(id)
        ON DELETE SET NULL
);

-- Engine checkpoint: the last simulated month fully processed
CREATE TABLE IF NOT EXISTS engine_state (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    last_processed_date TEXT,
    seed INTEGER NOT NULL
);

-- Historical events (append-only history; never overwritten)
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type TEXT NOT NULL,
    description TEXT NOT NULL,
    simulation_date TEXT NOT NULL,
    real_timestamp TEXT NOT NULL
        DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    data_json TEXT
);

-- Indexes for the queries the simulation will actually run
CREATE INDEX IF NOT EXISTS idx_citizens_party
ON citizens(party_id);

CREATE INDEX IF NOT EXISTS idx_citizens_alive
ON citizens(is_alive);

CREATE INDEX IF NOT EXISTS idx_citizens_gender
ON citizens(gender);

CREATE INDEX IF NOT EXISTS idx_citizens_occupation
ON citizens(occupation);

CREATE INDEX IF NOT EXISTS idx_citizens_education
ON citizens(education);

CREATE INDEX IF NOT EXISTS idx_citizens_birth_date
ON citizens(birth_date);

CREATE INDEX IF NOT EXISTS idx_citizens_death_date
ON citizens(death_date);

CREATE INDEX IF NOT EXISTS idx_births_simulation_date
ON births(simulation_date);

CREATE INDEX IF NOT EXISTS idx_births_mother
ON births(mother_id);

CREATE INDEX IF NOT EXISTS idx_events_date
ON events(simulation_date);

CREATE INDEX IF NOT EXISTS idx_events_type
ON events(event_type);

CREATE INDEX IF NOT EXISTS idx_events_real_timestamp
ON events(real_timestamp);
