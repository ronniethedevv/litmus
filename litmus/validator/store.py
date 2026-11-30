"""SQLite store for the validator (docs/03): EMA state, per-epoch commitments, reveals,
verdict batches and weights. Stdlib sqlite3 only."""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

from litmus.protocol import Commitment, Reveal


class Store:
    def __init__(self, path: str | Path = ":memory:") -> None:
        # read by the gateway's HTTP handlers too; sqlite3 serialises access itself
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS scores (hotkey TEXT PRIMARY KEY, ema REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS epochs (
                epoch INTEGER PRIMARY KEY, commitment TEXT NOT NULL, reveal TEXT,
                weights TEXT, created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS epoch_scores (
                epoch INTEGER NOT NULL, hotkey TEXT NOT NULL, skill REAL, ema REAL NOT NULL,
                weight REAL NOT NULL, PRIMARY KEY (epoch, hotkey));
            CREATE TABLE IF NOT EXISTS real_verdicts (
                epoch INTEGER NOT NULL, endpoint_id TEXT NOT NULL, hotkey TEXT NOT NULL,
                p REAL NOT NULL, n_queries INTEGER NOT NULL,
                PRIMARY KEY (epoch, endpoint_id, hotkey));
        """)
        self.db.commit()

    def scores(self) -> dict[str, float]:
        return dict(self.db.execute("SELECT hotkey, ema FROM scores").fetchall())

    def save_scores(self, scores: dict[str, float]) -> None:
        """Replaces the whole EMA table (departed hotkeys disappear)."""
        self.db.execute("DELETE FROM scores")
        self.db.executemany("INSERT INTO scores VALUES (?, ?)", scores.items())
        self.db.commit()

    def save_commitment(self, c: Commitment) -> None:
        """Insert-only: an epoch's commitment is never overwritten (Gate 2 C1); raises
        sqlite3.IntegrityError if this epoch was already committed."""
        self.db.execute(
            "INSERT INTO epochs (epoch, commitment, created) VALUES (?, ?, ?)",
            (c.epoch, c.model_dump_json(), time.time()),
        )
        self.db.commit()

    def has_epoch(self, epoch: int) -> bool:
        return (
            self.db.execute("SELECT 1 FROM epochs WHERE epoch = ?", (epoch,)).fetchone() is not None
        )

    def save_reveal(self, r: Reveal, weights: dict[str, float]) -> None:
        self.db.execute(
            "UPDATE epochs SET reveal = ?, weights = ? WHERE epoch = ?",
            (r.model_dump_json(), json.dumps(weights, sort_keys=True), r.epoch),
        )
        self.db.commit()

    def latest_epoch(self) -> int | None:
        row = self.db.execute("SELECT MAX(epoch) FROM epochs").fetchone()
        return int(row[0]) if row and row[0] is not None else None

    def save_epoch_scores(
        self,
        epoch: int,
        skills: dict[str, float],
        scores: dict[str, float],
        weights: dict[str, float],
    ) -> None:
        """Per-epoch history for the run export (P3-T04): raw skill (None if not audited),
        EMA after the update, and the weight set."""
        rows = [
            (epoch, hk, skills.get(hk), ema, weights.get(hk, 0.0)) for hk, ema in scores.items()
        ]
        self.db.executemany("INSERT OR REPLACE INTO epoch_scores VALUES (?, ?, ?, ?, ?)", rows)
        self.db.commit()

    def epoch_scores(self) -> list[tuple[int, str, float | None, float, float]]:
        return self.db.execute(
            "SELECT epoch, hotkey, skill, ema, weight FROM epoch_scores ORDER BY epoch, hotkey"
        ).fetchall()

    def save_real_verdicts(self, epoch: int, rows: list[tuple[str, str, float, int]]) -> None:
        """(endpoint_id, miner hotkey, p_substituted, n_queries) for one epoch (§7)."""
        self.db.executemany(
            "INSERT OR REPLACE INTO real_verdicts VALUES (?, ?, ?, ?, ?)",
            [(epoch, *r) for r in rows],
        )
        self.db.commit()

    def real_verdicts(self, since_epoch: int) -> list[tuple[int, str, str, float, int]]:
        return self.db.execute(
            "SELECT epoch, endpoint_id, hotkey, p, n_queries FROM real_verdicts"
            " WHERE epoch >= ? ORDER BY epoch",
            (since_epoch,),
        ).fetchall()

    def epoch_ids(self) -> list[int]:
        return [r[0] for r in self.db.execute("SELECT epoch FROM epochs ORDER BY epoch")]

    def epochs(self) -> list[tuple[int, str, str | None, str | None, float]]:
        return self.db.execute(
            "SELECT epoch, commitment, reveal, weights, created FROM epochs ORDER BY epoch"
        ).fetchall()

    def commitment(self, epoch: int) -> Commitment | None:
        row = self.db.execute("SELECT commitment FROM epochs WHERE epoch = ?", (epoch,)).fetchone()
        return Commitment.model_validate_json(row[0]) if row else None

    def reveal(self, epoch: int) -> Reveal | None:
        row = self.db.execute("SELECT reveal FROM epochs WHERE epoch = ?", (epoch,)).fetchone()
        return Reveal.model_validate_json(row[0]) if row and row[0] else None
