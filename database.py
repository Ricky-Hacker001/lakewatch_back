import sqlite3
import json

DB_PATH = "lakewatch.db"

SEED_LAKES = [
    {
        "id": "LAKE-ANK001",
        "name": "Anekal Lake (Dodda Kere)",
        "boundary_polygon": json.dumps({
            "type": "Polygon",
            "coordinates": [[[77.693, 12.705], [77.699, 12.705], [77.699, 12.701], [77.696, 12.699], [77.693, 12.701], [77.693, 12.705]]]
        }),
        "buffer_polygon": json.dumps({
            "type": "Polygon",
            "coordinates": [[[77.691, 12.710], [77.701, 12.710], [77.701, 12.699], [77.695, 12.697], [77.691, 12.699], [77.691, 12.710]]]
        }),
        "buffer_zone_meters": 100
    },
    {
        "id": "LAKE-CHP001",
        "name": "Chandapura Lake",
        "boundary_polygon": json.dumps({
            "type": "Polygon",
            "coordinates": [[[77.680, 12.822], [77.688, 12.822], [77.688, 12.815], [77.680, 12.815], [77.680, 12.822]]]
        }),
        "buffer_polygon": json.dumps({
            "type": "Polygon",
            "coordinates": [[[77.678, 12.833], [77.692, 12.833], [77.692, 12.812], [77.678, 12.812], [77.678, 12.833]]]
        }),
        "buffer_zone_meters": 100
    },
    {
        "id": "LAKE-JGN001",
        "name": "Jigani Lake",
        "boundary_polygon": json.dumps({
            "type": "Polygon",
            "coordinates": [[[77.627, 12.799], [77.635, 12.799], [77.635, 12.793], [77.627, 12.793], [77.627, 12.799]]]
        }),
        "buffer_polygon": json.dumps({
            "type": "Polygon",
            "coordinates": [[[77.625, 12.802], [77.637, 12.802], [77.637, 12.790], [77.625, 12.790], [77.625, 12.802]]]
        }),
        "buffer_zone_meters": 100
    },
    {
        "id": "LAKE-HNG001",
        "name": "Hennagara Lake",
        "boundary_polygon": json.dumps({
            "type": "Polygon",
            "coordinates": [[[77.657, 12.782], [77.667, 12.782], [77.667, 12.775], [77.657, 12.775], [77.657, 12.782]]]
        }),
        "buffer_polygon": json.dumps({
            "type": "Polygon",
            "coordinates": [[[77.655, 12.785], [77.669, 12.785], [77.669, 12.772], [77.655, 12.772], [77.655, 12.785]]]
        }),
        "buffer_zone_meters": 100
    },
    {
        "id": "LAKE-MSR001",
        "name": "Marsur Lake",
        "boundary_polygon": json.dumps({
            "type": "Polygon",
            "coordinates": [[[77.671, 12.749], [77.679, 12.749], [77.679, 12.742], [77.671, 12.742], [77.671, 12.749]]]
        }),
        "buffer_polygon": json.dumps({
            "type": "Polygon",
            "coordinates": [[[77.669, 12.752], [77.681, 12.752], [77.681, 12.739], [77.669, 12.739], [77.669, 12.752]]]
        }),
        "buffer_zone_meters": 100
    }
]

def init_db() -> None:
    """Create tables, run migrations, and populate seed lakes."""
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    
    # 1. Create lakes table
    c.execute(
        """
        CREATE TABLE IF NOT EXISTS lakes (
            id                 TEXT PRIMARY KEY,
            name               TEXT NOT NULL,
            boundary_polygon   TEXT NOT NULL,
            buffer_polygon     TEXT NOT NULL,
            buffer_zone_meters INTEGER DEFAULT 100
        )
        """
    )

    # Seed lakes if empty
    lake_count = c.execute("SELECT COUNT(*) FROM lakes").fetchone()[0]
    if lake_count == 0:
        for l in SEED_LAKES:
            c.execute(
                """
                INSERT INTO lakes (id, name, boundary_polygon, buffer_polygon, buffer_zone_meters)
                VALUES (?, ?, ?, ?, ?)
                """,
                (l["id"], l["name"], l["boundary_polygon"], l["buffer_polygon"], l["buffer_zone_meters"]),
            )

    # 2. Create reports table
    c.execute(
        """
        CREATE TABLE IF NOT EXISTS reports (
            id             TEXT PRIMARY KEY,
            photo_url      TEXT,
            latitude       REAL NOT NULL,
            longitude      REAL NOT NULL,
            violation_type TEXT NOT NULL,
            description    TEXT,
            timestamp      TEXT NOT NULL,
            status         TEXT DEFAULT 'New'
        )
        """
    )

    # Run safe migrations
    pragma = c.execute("PRAGMA table_info(reports)").fetchall()
    columns = [col[1] for col in pragma]
    
    if "buffer_zone_flag" not in columns:
        c.execute("ALTER TABLE reports ADD COLUMN buffer_zone_flag INTEGER DEFAULT 0")
    if "upvotes" not in columns:
        c.execute("ALTER TABLE reports ADD COLUMN upvotes INTEGER DEFAULT 0")
    if "admin_remarks" not in columns:
        c.execute("ALTER TABLE reports ADD COLUMN admin_remarks TEXT")

    conn.commit()
    conn.close()


def get_db() -> sqlite3.Connection:
    """Return a connection with row_factory set to sqlite3.Row."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

