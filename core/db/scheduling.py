# SPDX-License-Identifier: AGPL-3.0-or-later
"""Scheduled events: tempban unbans, reminders, and other timed jobs."""
import json
import logging
import time
from typing import Optional

logger = logging.getLogger("db")


class SchedulingMixin:

    # ---- scheduled events (generalized: tempban unbans + reminders both
    # live here, same shape as yagpdb's real ScheduledEvents table) ----

    def insert_scheduled_event(self, event_name: str, guild_id: int, run_at: int, data: dict) -> None:
        self.conn.execute(
            "INSERT INTO scheduled_events (event_name, guild_id, run_at, data) VALUES (?, ?, ?, ?)",
            (event_name, guild_id, run_at, json.dumps(data)),
        )

        self.conn.commit()

    def due_events(self, now: int) -> list[tuple[int, str, int, str, int]]:
        """Returns (id, event_name, guild_id, data, attempts) for every event
        that is due. `attempts` lets the scheduler apply a backoff and stop
        retrying an event that keeps failing instead of looping forever."""
        cur = self.conn.execute(
            "SELECT id, event_name, guild_id, data, attempts FROM scheduled_events WHERE run_at <= ?",
            (now,),
        )
        return cur.fetchall()

    def reschedule_scheduled_event(self, event_id: int, run_at: int, error: Optional[str] = None) -> bool:
        """Push a failed scheduled event into the future instead of deleting
        it, bumping its attempt counter. Keeping the same row (rather than
        delete + re-insert) is what makes the retry budget meaningful."""
        cur = self.conn.execute(
            "UPDATE scheduled_events SET run_at = ?, attempts = attempts + 1, last_error = ? WHERE id = ?",
            (int(run_at), (error or None) and str(error)[:500], event_id),
        )
        self.conn.commit()
        return cur.rowcount > 0

    def count_user_reminders(self, user_id: int) -> int:
        """Reminders one person has waiting, in every server and in DMs."""
        return self.conn.execute(
            "SELECT COUNT(*) FROM scheduled_events WHERE event_name = 'reminder' AND json_extract(data, '$.user_id') = ?",
            (user_id,),
        ).fetchone()[0]

    def list_scheduled_events(self, guild_id: int, event_name: Optional[str] = None) -> list[tuple[int, str, int, str]]:
        """Returns (id, event_name, run_at, data) for every scheduled event
        for this guild, regardless of whether it's due yet - used by the web
        dashboard to show pending tempbans/reminders. Pass event_name to
        filter to just one kind ('unban' or 'reminder')."""
        if event_name:
            cur = self.conn.execute(
                "SELECT id, event_name, run_at, data FROM scheduled_events WHERE guild_id = ? AND event_name = ? ORDER BY run_at",
                (guild_id, event_name),
            )
        else:
            cur = self.conn.execute(
                "SELECT id, event_name, run_at, data FROM scheduled_events WHERE guild_id = ? ORDER BY run_at",
                (guild_id,),
            )
        return cur.fetchall()

    def get_scheduled_event(self, event_id: int, guild_id: int, event_name: Optional[str] = None):
        query = "SELECT id, event_name, run_at, data FROM scheduled_events WHERE id = ? AND guild_id = ?"
        params = [event_id, guild_id]
        if event_name:
            query += " AND event_name = ?"
            params.append(event_name)
        return self.conn.execute(query, params).fetchone()

    def get_user_event(self, guild_id: int, event_name: str, user_id: int) -> Optional[tuple[int, dict]]:
        """(event id, data) of this member's soonest pending event of one
        kind ('unban', 'unmute_role', 'revert_nick'), or None."""
        for event_id, _name, _run_at, raw_data in self.list_scheduled_events(guild_id, event_name):
            try:
                data = json.loads(raw_data)
            except (TypeError, json.JSONDecodeError):
                continue
            if int(data.get("user_id", -1)) == int(user_id):
                return event_id, data
        return None

    def cancel_user_events(self, guild_id: int, event_name: str, user_id: int) -> int:
        """Drop every pending event of one kind for a member, e.g. the timed
        unban once somebody bans them for good. Returns how many there were."""
        cancelled = 0
        while (event := self.get_user_event(guild_id, event_name, user_id)) is not None:
            self.delete_scheduled_event(event[0], guild_id)
            cancelled += 1
        return cancelled

    def replace_role_unmute_event(self, guild_id: int, user_id: int, role_id: int, run_at: int) -> None:
        """Keep at most one pending unmute for a member/Muted-role pair.

        Re-muting an already muted member must extend/replace the expiry
        instead of leaving an older scheduled event that could unmute them
        early. JSON is decoded in Python rather than depending on SQLite's
        optional JSON1 extension.
        """
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            rows = self.conn.execute(
                "SELECT id, data FROM scheduled_events WHERE guild_id=? AND event_name='unmute_role'",
                (guild_id,),
            ).fetchall()
            for event_id, raw_data in rows:
                try:
                    data = json.loads(raw_data)
                except (TypeError, json.JSONDecodeError):
                    continue
                if int(data.get("user_id", -1)) == int(user_id) and int(data.get("role_id", -1)) == int(role_id):
                    self.conn.execute("DELETE FROM scheduled_events WHERE id=?", (event_id,))
            self.conn.execute(
                "INSERT INTO scheduled_events (event_name, guild_id, run_at, data) VALUES (?, ?, ?, ?)",
                ("unmute_role", guild_id, run_at, json.dumps({"user_id": user_id, "role_id": role_id})),
            )
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

    def delete_scheduled_event(self, event_id: int, guild_id: Optional[int] = None) -> bool:
        if guild_id is None:
            cur = self.conn.execute("DELETE FROM scheduled_events WHERE id = ?", (event_id,))
        else:
            cur = self.conn.execute("DELETE FROM scheduled_events WHERE id = ? AND guild_id = ?", (event_id, guild_id))
        self.conn.commit()
        return cur.rowcount > 0

    # ---- dashboard job status (dashboard_jobs) ----
    # The dashboard queues work for the bot; these rows say what happened.
    # Lifecycle: queued -> (retrying ->) completed | partial | failed.

    JOB_STATUSES = ("queued", "retrying", "completed", "partial", "failed")

    def queue_dashboard_job(self, event_name: str, guild_id: int, kind: str, summary: str, data: dict,
                            requested_by: int | None = None) -> int:
        """Create a dashboard_jobs row and the scheduled event that does the
        work, linked by ``data["job_id"]``. Runs as soon as the scheduler
        next looks (the dashboard also wakes it through Redis)."""
        now = int(time.time())
        cur = self.conn.execute(
            """INSERT INTO dashboard_jobs (guild_id, kind, summary, status, requested_by, created_at, updated_at)
               VALUES (?, ?, ?, 'queued', ?, ?, ?)""",
            (guild_id, kind, summary[:300], requested_by, now, now),
        )
        job_id = int(cur.lastrowid)
        self.conn.execute(
            "INSERT INTO scheduled_events (event_name, guild_id, run_at, data) VALUES (?, ?, ?, ?)",
            # requested_by also rides in the event data so the bot can check
            # the person's role rank before acting (core/scheduler.py).
            (event_name, guild_id, now, json.dumps({**data, "job_id": job_id, "requested_by": requested_by})),
        )
        self.conn.commit()
        return job_id

    def set_dashboard_job_status(self, job_id: int, status: str, detail: str | None = None) -> None:
        if status not in self.JOB_STATUSES:
            raise ValueError(f"unknown job status {status!r}")
        self.conn.execute(
            "UPDATE dashboard_jobs SET status = ?, detail = ?, updated_at = ? WHERE id = ?",
            (status, (detail or None) and str(detail)[:1000], int(time.time()), int(job_id)),
        )
        self.conn.commit()

    def recent_dashboard_jobs(self, guild_id: int, kinds: tuple[str, ...], limit: int = 10) -> list[dict]:
        placeholders = ",".join("?" for _ in kinds) or "''"
        rows = self.conn.execute(
            f"""SELECT id, kind, summary, status, detail, created_at, updated_at FROM dashboard_jobs
                WHERE guild_id = ? AND kind IN ({placeholders}) ORDER BY id DESC LIMIT ?""",
            (guild_id, *kinds, max(1, min(int(limit), 50))),
        ).fetchall()
        keys = ("id", "kind", "summary", "status", "detail", "created_at", "updated_at")
        return [dict(zip(keys, row)) for row in rows]

    def get_dashboard_job(self, guild_id: int, job_id: int) -> dict | None:
        row = self.conn.execute(
            "SELECT id, kind, summary, status, detail, created_at, updated_at FROM dashboard_jobs WHERE guild_id = ? AND id = ?",
            (guild_id, job_id),
        ).fetchone()
        keys = ("id", "kind", "summary", "status", "detail", "created_at", "updated_at")
        return dict(zip(keys, row)) if row else None

    # Request tables that share (guild_id, status, created_at, completed_at,
    # error) columns, so one reader can show "what happened to the last one".
    _REQUEST_TABLES = frozenset({
        "dashboard_verify_post_requests", "dashboard_ticket_panel_requests",
        "dashboard_ticket_close_requests", "dashboard_poll_close_requests",
        "dashboard_log_channel_create_requests", "dashboard_mute_role_sync_requests",
    })

    def latest_request_status(self, table: str, guild_id: int) -> dict | None:
        """The newest row of one of the dashboard request tables, as
        {status, error, created_at, completed_at}, or None."""
        if table not in self._REQUEST_TABLES:
            raise ValueError(f"not a dashboard request table: {table}")
        row = self.conn.execute(
            f"SELECT status, error, created_at, completed_at FROM {table} WHERE guild_id = ? ORDER BY id DESC LIMIT 1",
            (guild_id,),
        ).fetchone()
        return dict(zip(("status", "error", "created_at", "completed_at"), row)) if row else None

    # ---- crash recovery and expiry for dashboard request queues ----

    # Tables whose claim step marks rows 'processing' before the work starts.
    _PROCESSING_TABLES = (
        "dashboard_purge_requests", "dashboard_mod_actions", "dashboard_emergency_requests",
        "dashboard_mute_role_sync_requests", "dashboard_log_channel_create_requests",
        "dashboard_verify_post_requests", "dashboard_ticket_close_requests",
        "dashboard_ticket_panel_requests", "dashboard_poll_close_requests",
    )
    INTERRUPTED_ERROR = (
        "Interrupted: the bot restarted while doing this. Check whether it happened in Discord, "
        "and submit it again if not."
    )

    def fail_interrupted_requests(self) -> int:
        """Run once at bot startup. Any row still 'processing' was being
        worked on when the previous bot process stopped. It isn't re-run
        automatically (half of a lockdown or purge may already have
        happened), so it's marked failed with an honest message instead of
        showing "processing" forever."""
        now = int(time.time())
        total = 0
        for table in self._PROCESSING_TABLES:
            cur = self.conn.execute(
                f"UPDATE {table} SET status='failed', completed_at=?, error=? WHERE status='processing'",
                (now, self.INTERRUPTED_ERROR),
            )
            total += cur.rowcount or 0
        self.conn.commit()
        return total

    # Destructive requests that shouldn't run long after they were asked for.
    _EXPIRING_TABLES = ("dashboard_mod_actions", "dashboard_purge_requests", "dashboard_emergency_requests")
    REQUEST_MAX_AGE_SECONDS = 3600
    EXPIRED_ERROR = (
        "Expired: the bot didn't pick this up within an hour (it was probably offline), so it wasn't applied. "
        "Submit it again if it's still needed."
    )

    def expire_stale_requests(self, now: int | None = None) -> int:
        """Called before each claim. A ban or lockdown queued while the bot
        was down for hours would otherwise happen as a surprise when it comes
        back. Mod actions waiting on a retry (attempts > 0) are left alone:
        their backoff is bounded and well under an hour."""
        now = int(time.time()) if now is None else now
        cutoff = now - self.REQUEST_MAX_AGE_SECONDS
        total = 0
        for table in self._EXPIRING_TABLES:
            extra = " AND COALESCE(attempts, 0) = 0" if table == "dashboard_mod_actions" else ""
            cur = self.conn.execute(
                f"UPDATE {table} SET status='failed', completed_at=?, error=? "
                f"WHERE status='queued' AND created_at < ?{extra}",
                (now, self.EXPIRED_ERROR, cutoff),
            )
            total += cur.rowcount or 0
        # Always commit: Python's sqlite3 opens a transaction for any UPDATE,
        # even one that matched nothing, and the caller's BEGIN IMMEDIATE
        # would then fail with "cannot start a transaction within a transaction".
        self.conn.commit()
        return total

    # ---- bot heartbeat (read by the dashboard) ----

    def touch_bot_heartbeat(self, now: int | None = None) -> None:
        self.conn.execute(
            "INSERT INTO bot_heartbeat (id, last_seen) VALUES (1, ?) ON CONFLICT(id) DO UPDATE SET last_seen = excluded.last_seen",
            (int(time.time()) if now is None else int(now),),
        )
        self.conn.commit()

    def bot_last_seen(self) -> int | None:
        row = self.conn.execute("SELECT last_seen FROM bot_heartbeat WHERE id = 1").fetchone()
        return int(row[0]) if row else None
