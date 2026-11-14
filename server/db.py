import aiosqlite

SCHEMA = """
CREATE TABLE IF NOT EXISTS devices (
    agent_id TEXT PRIMARY KEY,
    last_seen TEXT NOT NULL,
    last_ip TEXT,
    last_interface_status TEXT
);
CREATE TABLE IF NOT EXISTS metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_id TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    report_json TEXT NOT NULL,
    FOREIGN KEY(agent_id) REFERENCES devices(agent_id)
);
CREATE INDEX IF NOT EXISTS idx_metrics_agent_timestamp ON metrics(agent_id, timestamp);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_id TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    severity TEXT NOT NULL,
    code TEXT NOT NULL,
    title TEXT NOT NULL,
    recommendation TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active', 'resolved')),
    resolved_at TEXT,
    FOREIGN KEY(agent_id) REFERENCES devices(agent_id)
);
CREATE INDEX IF NOT EXISTS idx_events_timestamp ON events(timestamp);
"""


async def initialize(db_path: str) -> None:
    async with aiosqlite.connect(db_path) as db:
        await db.executescript(SCHEMA)
        # Backward-compatible migration for databases created by older NetPulse versions.
        cursor = await db.execute("PRAGMA table_info(events)")
        columns = {row[1] for row in await cursor.fetchall()}
        if "status" not in columns:
            await db.execute(
                "ALTER TABLE events ADD COLUMN status TEXT NOT NULL DEFAULT 'active'"
            )
        if "resolved_at" not in columns:
            await db.execute("ALTER TABLE events ADD COLUMN resolved_at TEXT")
        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_events_agent_status_code "
            "ON events(agent_id, status, code)"
        )
        await db.commit()
