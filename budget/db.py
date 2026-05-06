import sqlite3
import hashlib
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path("data/budget.db")


def _connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with _connect() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS transactions (
                id TEXT PRIMARY KEY,
                date TEXT NOT NULL,
                description TEXT NOT NULL,
                amount REAL NOT NULL,
                running_balance REAL,
                category TEXT,
                category_locked INTEGER DEFAULT 0,
                source_file TEXT,
                imported_at TEXT
            );

            CREATE TABLE IF NOT EXISTS category_rules (
                keyword TEXT PRIMARY KEY,
                category TEXT NOT NULL
            );
        """)
        _seed_category_rules(conn)


def _seed_category_rules(conn):
    """Insert default keyword->category rules if table is empty."""
    existing = conn.execute("SELECT COUNT(*) FROM category_rules").fetchone()[0]
    if existing > 0:
        return
    rules = [
        ("VENMO", "Transfers"),
        ("ZELLE", "Transfers"),
        ("PAYPAL", "Transfers"),
        ("MICROSOFT", "Subscriptions"),
        ("NETFLIX", "Subscriptions"),
        ("SPOTIFY", "Subscriptions"),
        ("APPLE.COM", "Subscriptions"),
        ("AMAZON", "Shopping"),
        ("AMZN", "Shopping"),
        ("WALMART", "Shopping"),
        ("TARGET", "Shopping"),
        ("COSTCO", "Shopping"),
        ("CON ED", "Utilities"),
        ("VERIZON", "Utilities"),
        ("AT&T", "Utilities"),
        ("COMCAST", "Utilities"),
        ("UBER", "Transportation"),
        ("LYFT", "Transportation"),
        ("METRO", "Transportation"),
        ("MTA", "Transportation"),
        ("DELTA", "Travel"),
        ("UNITED AIR", "Travel"),
        ("AMERICAN AIR", "Travel"),
        ("AIRBNB", "Travel"),
        ("HOTEL", "Travel"),
        ("MCDONALDS", "Dining"),
        ("STARBUCKS", "Dining"),
        ("CHIPOTLE", "Dining"),
        ("DOORDASH", "Dining"),
        ("GRUBHUB", "Dining"),
        ("SEAMLESS", "Dining"),
        ("INTEREST EARNED", "Income"),
        ("DIRECT DEP", "Income"),
        ("PAYROLL", "Income"),
        ("FID", "Investments"),
        ("VANGUARD", "Investments"),
        ("SCHWAB", "Investments"),
        ("BANK OF A", "Bank"),
        ("ATM", "Cash"),
    ]
    conn.executemany("INSERT OR IGNORE INTO category_rules VALUES (?, ?)", rules)


def make_transaction_id(date: str, description: str, amount: float) -> str:
    key = f"{date}|{description}|{amount:.2f}"
    return hashlib.sha256(key.encode()).hexdigest()[:16]


def transaction_exists(tx_id: str) -> bool:
    with _connect() as conn:
        row = conn.execute(
            "SELECT 1 FROM transactions WHERE id = ?", (tx_id,)
        ).fetchone()
        return row is not None


def insert_transactions(rows: list[dict]) -> int:
    """Insert new transactions; skip duplicates. Returns count inserted."""
    inserted = 0
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as conn:
        for row in rows:
            try:
                conn.execute(
                    """INSERT INTO transactions
                       (id, date, description, amount, running_balance,
                        category, category_locked, source_file, imported_at)
                       VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?)""",
                    (
                        row["id"],
                        row["date"],
                        row["description"],
                        row["amount"],
                        row.get("running_balance"),
                        row.get("category"),
                        row.get("source_file"),
                        now,
                    ),
                )
                inserted += 1
            except sqlite3.IntegrityError:
                pass  # duplicate
    return inserted


def get_all_transactions() -> list[dict]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM transactions ORDER BY date ASC, imported_at ASC"
        ).fetchall()
        return [dict(r) for r in rows]


def get_category_rules() -> dict[str, str]:
    with _connect() as conn:
        rows = conn.execute("SELECT keyword, category FROM category_rules").fetchall()
        return {r["keyword"]: r["category"] for r in rows}


def update_transaction_category(tx_id: str, category: str):
    """Mark category as locked so Sheets edits aren't overwritten."""
    with _connect() as conn:
        conn.execute(
            "UPDATE transactions SET category = ?, category_locked = 1 WHERE id = ?",
            (category, tx_id),
        )


def bulk_update_categories(updates: list[tuple[str, str]]):
    """updates: list of (tx_id, category) from Sheets edits."""
    with _connect() as conn:
        conn.executemany(
            "UPDATE transactions SET category = ?, category_locked = 1 WHERE id = ?",
            [(cat, tx_id) for tx_id, cat in updates],
        )
