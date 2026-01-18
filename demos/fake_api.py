from __future__ import annotations

import os
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path


DB_PATH = Path(os.environ.get("DEMO_DB_PATH", "/tmp/agent_ledger_demo.db"))


@dataclass
class ChargeResult:
    charge_id: str
    amount: int
    customer_id: str
    created_at: float


class FlakyPaymentAPI:
    def __init__(self, db_path: Path = DB_PATH, fail_rate: float = 0.8):
        self.db_path = db_path
        self.fail_rate = fail_rate
        self._init_db()

    def _init_db(self) -> None:
        with self._conn() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS charges (
                    charge_id TEXT PRIMARY KEY,
                    amount INTEGER NOT NULL,
                    customer_id TEXT NOT NULL,
                    idempotency_key TEXT,
                    created_at REAL NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS failure_flags (
                    idempotency_key TEXT PRIMARY KEY,
                    failed_once INTEGER DEFAULT 0
                )
            """)
            conn.commit()

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.db_path)
        try:
            yield conn
        finally:
            conn.close()

    def reset(self) -> None:
        if self.db_path.exists():
            self.db_path.unlink()
        self._init_db()

    def get_charge_count(self) -> int:
        with self._conn() as conn:
            cursor = conn.execute("SELECT COUNT(*) FROM charges")
            return cursor.fetchone()[0]

    def get_all_charges(self) -> list[ChargeResult]:
        with self._conn() as conn:
            cursor = conn.execute(
                "SELECT charge_id, amount, customer_id, created_at FROM charges ORDER BY created_at"
            )
            return [
                ChargeResult(
                    charge_id=row[0],
                    amount=row[1],
                    customer_id=row[2],
                    created_at=row[3],
                )
                for row in cursor.fetchall()
            ]

    def _should_fail(self, idempotency_key: str | None) -> bool:
        if idempotency_key is None:
            import random
            return random.random() < self.fail_rate

        with self._conn() as conn:
            cursor = conn.execute(
                "SELECT failed_once FROM failure_flags WHERE idempotency_key = ?",
                (idempotency_key,),
            )
            row = cursor.fetchone()

            if row is None:
                conn.execute(
                    "INSERT INTO failure_flags (idempotency_key, failed_once) VALUES (?, 1)",
                    (idempotency_key,),
                )
                conn.commit()
                return True

            return False

    def create_charge(
        self,
        amount: int,
        customer_id: str,
        idempotency_key: str | None = None,
    ) -> ChargeResult:
        charge_id = f"ch_{int(time.time() * 1000) % 1000000:06d}"
        created_at = time.time()

        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO charges (charge_id, amount, customer_id, idempotency_key, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (charge_id, amount, customer_id, idempotency_key, created_at),
            )
            conn.commit()

        if self._should_fail(idempotency_key):
            raise TimeoutError("Connection timed out (charge was created server-side)")

        return ChargeResult(
            charge_id=charge_id,
            amount=amount,
            customer_id=customer_id,
            created_at=created_at,
        )


api = FlakyPaymentAPI()
