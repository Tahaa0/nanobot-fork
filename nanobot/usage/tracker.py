"""SQLite-backed usage tracker with budget enforcement."""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

from loguru import logger

from nanobot.usage.prices import estimate_cost, load_workspace_prices


@dataclass
class UsageSummary:
    """Aggregated usage for a time period."""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0
    call_count: int = 0


class UsageTracker:
    """Tracks LLM usage in SQLite and enforces budgets."""

    def __init__(
        self,
        db_path: str | Path = "~/.nanobot/usage.db",
        daily_budget_usd: float | None = None,
        daily_token_limit: int | None = None,
        over_budget_action: str = "fallback",
        fallback_model: str = "claude-haiku-4-5",
        price_overrides: dict[str, dict[str, float]] | None = None,
        workspace: Path | None = None,
    ):
        self.db_path = Path(db_path).expanduser()
        self.daily_budget_usd = daily_budget_usd
        self.daily_token_limit = daily_token_limit
        self.over_budget_action = over_budget_action
        self.fallback_model = fallback_model
        self.price_overrides = price_overrides or {}
        self.workspace = workspace
        self._workspace_prices = load_workspace_prices(workspace)

        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path))
        self._init_db()

    def _init_db(self) -> None:
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS usage_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp REAL NOT NULL,
                date TEXT NOT NULL,
                model TEXT NOT NULL,
                provider TEXT,
                prompt_tokens INTEGER NOT NULL DEFAULT 0,
                completion_tokens INTEGER NOT NULL DEFAULT 0,
                estimated_cost_usd REAL,
                channel TEXT,
                user_id TEXT,
                session_key TEXT
            )
        """)
        self._conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_usage_date ON usage_log(date)
        """)
        self._conn.commit()

    def log(
        self,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        provider: str | None = None,
        channel: str | None = None,
        user_id: str | None = None,
        session_key: str | None = None,
    ) -> float | None:
        """Log a single LLM call. Returns estimated cost or None."""
        now = time.time()
        date = time.strftime("%Y-%m-%d", time.localtime(now))
        cost = estimate_cost(model, prompt_tokens, completion_tokens, self.price_overrides, self._workspace_prices)

        self._conn.execute(
            """INSERT INTO usage_log
               (timestamp, date, model, provider, prompt_tokens, completion_tokens,
                estimated_cost_usd, channel, user_id, session_key)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (now, date, model, provider, prompt_tokens, completion_tokens,
             cost, channel, user_id, session_key),
        )
        self._conn.commit()

        logger.debug(
            "Usage logged: {} | {}+{} tokens | ${:.4f}",
            model, prompt_tokens, completion_tokens, cost or 0,
        )
        return cost

    def _query_summary(self, where: str, params: tuple = ()) -> UsageSummary:
        """Run an aggregation query and return UsageSummary."""
        row = self._conn.execute(
            f"""SELECT
                COALESCE(SUM(prompt_tokens), 0),
                COALESCE(SUM(completion_tokens), 0),
                COALESCE(SUM(estimated_cost_usd), 0),
                COUNT(*)
            FROM usage_log WHERE {where}""",
            params,
        ).fetchone()
        prompt, completion, cost, count = row
        return UsageSummary(
            prompt_tokens=prompt,
            completion_tokens=completion,
            total_tokens=prompt + completion,
            estimated_cost_usd=cost,
            call_count=count,
        )

    def get_daily_usage(self, date: str | None = None) -> UsageSummary:
        """Get usage for a specific date (default: today)."""
        date = date or time.strftime("%Y-%m-%d")
        return self._query_summary("date = ?", (date,))

    def get_weekly_usage(self) -> UsageSummary:
        """Get usage for the last 7 days."""
        cutoff = time.time() - 7 * 86400
        return self._query_summary("timestamp >= ?", (cutoff,))

    def get_daily_by_model(self, date: str | None = None) -> list[tuple[str, UsageSummary]]:
        """Get today's usage broken down by model."""
        date = date or time.strftime("%Y-%m-%d")
        rows = self._conn.execute(
            """SELECT model,
                COALESCE(SUM(prompt_tokens), 0),
                COALESCE(SUM(completion_tokens), 0),
                COALESCE(SUM(estimated_cost_usd), 0),
                COUNT(*)
            FROM usage_log WHERE date = ?
            GROUP BY model ORDER BY SUM(estimated_cost_usd) DESC""",
            (date,),
        ).fetchall()
        result = []
        for model, prompt, completion, cost, count in rows:
            result.append((model, UsageSummary(
                prompt_tokens=prompt,
                completion_tokens=completion,
                total_tokens=prompt + completion,
                estimated_cost_usd=cost,
                call_count=count,
            )))
        return result

    def check_budget(self) -> tuple[bool, str | None]:
        """Check if daily budget/token limit is exceeded.

        Returns (is_over, reason) — is_over=True means limit hit.
        """
        daily = self.get_daily_usage()

        if self.daily_budget_usd is not None and daily.estimated_cost_usd >= self.daily_budget_usd:
            return True, (
                f"Daily budget of ${self.daily_budget_usd:.2f} reached "
                f"(spent ${daily.estimated_cost_usd:.2f})"
            )

        if self.daily_token_limit is not None and daily.total_tokens >= self.daily_token_limit:
            return True, (
                f"Daily token limit of {self.daily_token_limit:,} reached "
                f"({daily.total_tokens:,} used)"
            )

        return False, None

    def format_summary(self, summary: UsageSummary, title: str = "Usage") -> str:
        """Format a UsageSummary as a readable string."""
        lines = [
            f"{title}:",
            f"  Calls: {summary.call_count}",
            f"  Tokens: {summary.total_tokens:,} ({summary.prompt_tokens:,} in / {summary.completion_tokens:,} out)",
            f"  Est. cost: ${summary.estimated_cost_usd:.4f}",
        ]
        return "\n".join(lines)

    def format_daily_report(self) -> str:
        """Format a full daily usage report with per-model breakdown."""
        daily = self.get_daily_usage()
        lines = [self.format_summary(daily, title="Today's usage")]

        by_model = self.get_daily_by_model()
        if len(by_model) > 1:
            lines.append("\nBy model:")
            for model, s in by_model:
                lines.append(f"  {model}: {s.total_tokens:,} tokens, ${s.estimated_cost_usd:.4f}")

        if self.daily_budget_usd is not None:
            remaining = max(0, self.daily_budget_usd - daily.estimated_cost_usd)
            lines.append(f"\nBudget: ${daily.estimated_cost_usd:.4f} / ${self.daily_budget_usd:.2f} (${remaining:.4f} remaining)")

        if self.daily_token_limit is not None:
            remaining = max(0, self.daily_token_limit - daily.total_tokens)
            lines.append(f"Token limit: {daily.total_tokens:,} / {self.daily_token_limit:,} ({remaining:,} remaining)")

        return "\n".join(lines)

    def reload_prices(self) -> int:
        """Reload workspace prices.json. Returns number of prices loaded."""
        self._workspace_prices = load_workspace_prices(self.workspace)
        return len(self._workspace_prices)

    def close(self) -> None:
        """Close the database connection."""
        self._conn.close()
