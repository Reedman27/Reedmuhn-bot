# SPDX-License-Identifier: AGPL-3.0-or-later
"""Dashboard request queues: interrupted rows fail honestly at startup, stale
destructive requests expire instead of running hours later, emergency
partial failures aren't shown as "completed", and temp-voice requests stop
retrying a permanent refusal."""
from __future__ import annotations

import time

import pytest

from core.db import Db


@pytest.fixture()
def db(tmp_path):
    return Db(str(tmp_path / "bot.db"))


def test_processing_rows_left_by_a_crash_are_marked_failed(db):
    rid = db.queue_mod_action(1, 2, "ban", None, "r", requested_by=3)
    db.claim_mod_actions()  # -> processing, then the "bot crashes"
    assert db.fail_interrupted_requests() == 1
    status, error = db.conn.execute("SELECT status, error FROM dashboard_mod_actions WHERE id=?", (rid,)).fetchone()
    assert status == "failed" and error.startswith("Interrupted")


def test_a_ban_queued_while_the_bot_was_offline_expires(db):
    old = db.queue_mod_action(1, 2, "ban", None, "r", requested_by=3)
    db.conn.execute("UPDATE dashboard_mod_actions SET created_at=? WHERE id=?", (int(time.time()) - 7200, old))
    db.conn.commit()
    fresh = db.queue_mod_action(1, 4, "kick", None, "r", requested_by=3)
    claimed = [row[0] for row in db.claim_mod_actions()]
    assert claimed == [fresh]
    status, error = db.conn.execute("SELECT status, error FROM dashboard_mod_actions WHERE id=?", (old,)).fetchone()
    assert status == "failed" and error.startswith("Expired")


def test_emergency_partial_failure_is_not_reported_as_completed(db):
    rid = db.queue_emergency_request(1, "lockdown", {})
    db.claim_emergency_requests()
    db.complete_emergency_request(rid, result={"locked": 3, "failed": 2}, partial="2 item(s) couldn't be changed")
    (item,) = db.recent_emergency_requests(1)
    assert item["status"] == "partial" and "couldn't" in item["error"] and item["result"]["failed"] == 2


def test_temp_voice_requests_give_up_after_repeated_refusals():
    pytest.importorskip("discord")
    from cogs.utility.tempvoice import TempVoice

    cog = object.__new__(TempVoice)
    answers = [cog._should_retry_request("limit", 9) for _ in range(TempVoice.MAX_REQUEST_ATTEMPTS)]
    assert answers == [True] * (TempVoice.MAX_REQUEST_ATTEMPTS - 1) + [False]
