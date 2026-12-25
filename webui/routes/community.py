# SPDX-License-Identifier: AGPL-3.0-or-later
"""Routes for the community section of the dashboard (mirrors cogs/community/).

Imported by main.py purely for the side effect of registering these routes on
the shared FastAPI `app` object - see the bottom of main.py.
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import Form, HTTPException, Request
from fastapi.responses import PlainTextResponse, RedirectResponse

from main import *  # noqa: F401,F403 - shares app/db/templates/helpers with main.py
from main import (  # noqa: F401 - names a bare `import *` doesn't re-export
    _requester_id,
    _allowed_origins,
    _check_confirm_phrase,
    _client_ip,
    _current_identity,
    _dashboard_level,
    _env_flag,
    _failed_attempts,
    _fetch_guild_access,
    _flatten_snapshot,
    _forget_session,
    _guild_cache,
    _is_local_admin,
    _lifespan,
    _nav_visible,
    _origin_of,
    _parse_days,
    _require_can_grant,
    _revoke_discord_tokens,
    _safe_equal,
    _session_locks,
    _wake,
    _wake_fire_and_forget,
    _wake_tasks
)

@app.get("/guild/{guild_id}/welcome")
async def welcome_page(request: Request, guild_id: int):
    if (r := await require_auth(request)):
        return r
    cfg = db.get_guild_config(guild_id)
    info = db.get_guild_info(guild_id)
    return render(request, "welcome.html", guild_id, "welcome", cfg=cfg,
                  member_total=info["member_total"] or db.get_server_counts(guild_id)["members"],
                  text_channels=db.list_bot_channels(guild_id, "text") + db.list_bot_channels(guild_id, "news"),
                  roles=db.list_bot_roles(guild_id))


@app.post("/guild/{guild_id}/welcome")
async def save_welcome(request: Request, guild_id: int, channel_id: int = Form(...), message: str = Form(...)):
    if (r := await require_auth(request)):
        return r
    if not validate_channel(guild_id, channel_id, ("text", "news")):
        return RedirectResponse(f"/guild/{guild_id}/welcome?error=channel", status_code=303)
    if not message.strip():
        return RedirectResponse(f"/guild/{guild_id}/welcome?error=message", status_code=303)
    db.set_welcome(guild_id, channel_id, message.strip()[:2000])
    return RedirectResponse(f"/guild/{guild_id}/welcome?flash=saved", status_code=303)


@app.post("/guild/{guild_id}/welcome/off")
async def turn_off_welcome(request: Request, guild_id: int):
    if (r := await require_auth(request)):
        return r
    db.turn_off_welcome(guild_id)
    return RedirectResponse(f"/guild/{guild_id}/welcome?flash=saved", status_code=303)


@app.post("/guild/{guild_id}/goodbye")
async def save_goodbye(request: Request, guild_id: int, channel_id: int = Form(...), message: str = Form(...)):
    if (r := await require_auth(request)):
        return r
    message = message.strip()[:2000]
    if not message:
        return RedirectResponse(f"/guild/{guild_id}/welcome?error=goodbye_message#goodbye", status_code=303)
    if not validate_channel(guild_id, channel_id, ("text", "news")):
        return RedirectResponse(f"/guild/{guild_id}/welcome?error=goodbye_channel#goodbye", status_code=303)
    db.set_goodbye(guild_id, channel_id, message)
    return RedirectResponse(f"/guild/{guild_id}/welcome?flash=saved#goodbye", status_code=303)


@app.post("/guild/{guild_id}/goodbye/off")
async def turn_off_goodbye(request: Request, guild_id: int):
    if (r := await require_auth(request)):
        return r
    db.set_goodbye(guild_id, None, None)
    return RedirectResponse(f"/guild/{guild_id}/welcome?flash=saved#goodbye", status_code=303)


@app.post("/guild/{guild_id}/welcome/card")
async def save_welcome_card(request: Request, guild_id: int, enabled: str = Form(None)):
    if (r := await require_auth(request)):
        return r
    db.set_welcome_card_enabled(guild_id, enabled == "on")
    return RedirectResponse(f"/guild/{guild_id}/welcome?flash=saved", status_code=303)


@app.post("/guild/{guild_id}/autorole")
async def save_autorole(request: Request, guild_id: int, role_id: str = Form("")):
    if (r := await require_auth(request)):
        return r
    role_id = role_id.strip()
    if not role_id:
        db.clear_autorole(guild_id)
        return RedirectResponse(f"/guild/{guild_id}/welcome?flash=saved", status_code=303)
    try:
        role_id_int = int(role_id)
    except ValueError:
        return RedirectResponse(f"/guild/{guild_id}/welcome?error=role", status_code=303)
    if not validate_role(guild_id, role_id_int):
        return RedirectResponse(f"/guild/{guild_id}/welcome?error=role", status_code=303)
    if role_id_int in auto_grant_role_problems(guild_id):
        return RedirectResponse(f"/guild/{guild_id}/welcome?error=roleperm", status_code=303)
    db.set_autorole(guild_id, role_id_int)
    return RedirectResponse(f"/guild/{guild_id}/welcome?saved=autorole", status_code=303)


@app.get("/guild/{guild_id}/birthdays")
async def birthdays_page(request: Request, guild_id: int):
    if (r := await require_auth(request)):
        return r
    return render(
        request, "birthdays.html", guild_id, "birthdays",
        cfg=db.get_guild_config(guild_id),
        birthdays=db.list_birthdays(guild_id),
        month_names=MONTH_NAMES,
        text_channels=db.list_bot_channels(guild_id, "text") + db.list_bot_channels(guild_id, "news"),
        members=db.list_bot_members(guild_id),
    )


@app.post("/guild/{guild_id}/birthdays/channel")
async def save_birthday_channel(request: Request, guild_id: int, channel_id: int = Form(...)):
    if (r := await require_auth(request)):
        return r
    if not validate_channel(guild_id, channel_id, ("text", "news")):
        return RedirectResponse(f"/guild/{guild_id}/birthdays?error=channel", status_code=303)
    db.set_birthday_channel(guild_id, channel_id)
    return RedirectResponse(f"/guild/{guild_id}/birthdays?flash=saved", status_code=303)


@app.post("/guild/{guild_id}/birthdays/self-register")
async def save_birthday_self_register(request: Request, guild_id: int, enabled: str = Form("")):
    if (r := await require_auth(request)):
        return r
    db.set_birthday_self_register(guild_id, enabled == "on")
    return RedirectResponse(f"/guild/{guild_id}/birthdays?flash=saved", status_code=303)


@app.post("/guild/{guild_id}/birthdays/delete")
async def delete_birthday(request: Request, guild_id: int, user_id: int = Form(...)):
    if (r := await require_auth(request)):
        return r
    # Existing birthday records may belong to members who have since left.
    # The dashboard still allows removing those stale records.
    db.remove_birthday(guild_id, user_id)
    return RedirectResponse(f"/guild/{guild_id}/birthdays?flash=saved", status_code=303)


@app.get("/guild/{guild_id}/counting")
async def counting_page(request: Request, guild_id: int):
    if (r := await require_auth(request)):
        return r
    counting = db.get_counting(guild_id)
    return render(request, "counting.html", guild_id, "counting", counting=counting,
                  text_channels=db.list_bot_channels(guild_id, "text") + db.list_bot_channels(guild_id, "news"))


@app.post("/guild/{guild_id}/counting/channel")
async def save_counting_channel(request: Request, guild_id: int, channel_id: int = Form(...)):
    if (r := await require_auth(request)):
        return r
    if not validate_channel(guild_id, channel_id, ("text", "news")):
        return RedirectResponse(f"/guild/{guild_id}/counting?error=channel", status_code=303)
    db.set_counting_channel(guild_id, channel_id)
    return RedirectResponse(f"/guild/{guild_id}/counting?flash=saved", status_code=303)


@app.post("/guild/{guild_id}/counting/savesenabled")
async def save_counting_saves_enabled(request: Request, guild_id: int, enabled: str = Form(default="")):
    if (r := await require_auth(request)):
        return r
    db.set_saves_enabled(guild_id, enabled == "on")
    db.record_bot_event("counting.save_config", guild_id, None, None,
                         f"enabled={enabled == 'on'}", source="dashboard_counting")
    return RedirectResponse(f"/guild/{guild_id}/counting?flash=saved", status_code=303)


@app.post("/guild/{guild_id}/counting/saves")
async def save_counting_saves(request: Request, guild_id: int, milestone: int = Form(...), max_saves: int = Form(...)):
    if (r := await require_auth(request)):
        return r
    if not 1 <= milestone <= 1_000_000 or not 0 <= max_saves <= 100:
        return RedirectResponse(f"/guild/{guild_id}/counting?error=invalid", status_code=303)
    db.set_save_settings(guild_id, milestone, max_saves)
    db.record_bot_event("counting.save_config", guild_id, None, None,
                         f"interval={milestone} cap={max_saves}", source="dashboard_counting")
    return RedirectResponse(f"/guild/{guild_id}/counting?flash=saved", status_code=303)


@app.post("/guild/{guild_id}/counting/highscorealerts")
async def save_counting_highscorealerts(request: Request, guild_id: int, enabled: str = Form(default="")):
    if (r := await require_auth(request)):
        return r
    db.set_high_score_alerts(guild_id, enabled == "on")
    return RedirectResponse(f"/guild/{guild_id}/counting?flash=saved", status_code=303)


@app.get("/guild/{guild_id}/starboard")
async def starboard_page(request: Request, guild_id: int):
    if (r := await require_auth(request)): return r
    channel_id,threshold,enabled=db.get_starboard_config(guild_id)
    return render(request,"starboard.html",guild_id,"starboard",channel_id=channel_id,threshold=threshold,enabled=bool(enabled),channels=db.list_bot_channels(guild_id,"text")+db.list_bot_channels(guild_id,"news"))


@app.post("/guild/{guild_id}/starboard/save")
async def starboard_save(request: Request,guild_id:int,channel_id:str=Form(""),threshold:int=Form(5),enabled:str=Form("")):
    if (r := await require_auth(request)): return r
    cid=parse_id(channel_id)
    if cid and not validate_channel(guild_id,cid,("text","news")): cid=None
    threshold=max(1,min(50,threshold))
    db.set_starboard_config(guild_id,cid,threshold,enabled=="on")
    return RedirectResponse(f"/guild/{guild_id}/starboard",status_code=303)


SUGGESTION_STATUS_LABELS = {"pending": "Waiting for review", "approved": "Approved", "denied": "Denied"}


@app.get("/guild/{guild_id}/suggestions")
async def suggestions_page(request: Request,guild_id:int):
    if (r := await require_auth(request)): return r
    channel_id,enabled,staff_role_id=db.get_suggestion_config(guild_id)
    rows=db.list_suggestions(guild_id,50)
    suggestions=[{"id":r[0],"author_id":r[2],"author_name":member_label(guild_id,r[2]),"content":r[3],"status":r[4],"status_label":SUGGESTION_STATUS_LABELS.get(r[4],str(r[4]).title()),"staff_id":r[5],"reason":r[6],"created_at":datetime.fromtimestamp(r[7]).strftime("%Y-%m-%d %H:%M")} for r in rows]
    return render(request,"suggestions.html",guild_id,"suggestions",channel_id=channel_id,enabled=bool(enabled),staff_role_id=staff_role_id,channels=db.list_bot_channels(guild_id,"text")+db.list_bot_channels(guild_id,"news"),roles=db.list_bot_roles(guild_id),suggestions=suggestions)


@app.post("/guild/{guild_id}/suggestions/config")
async def suggestions_config(request: Request,guild_id:int,channel_id:str=Form(""),staff_role_id:str=Form(""),enabled:str=Form("")):
    if (r := await require_auth(request)): return r
    cid=parse_id(channel_id); rid=parse_id(staff_role_id)
    # @everyone (its ID is the server's) would let every member decide.
    if rid and (rid==guild_id or not validate_role(guild_id,rid)): rid=None
    if cid and not validate_channel(guild_id,cid,("text","news")): cid=None
    db.set_suggestion_config(guild_id,cid,enabled=="on",rid)
    return RedirectResponse(f"/guild/{guild_id}/suggestions",status_code=303)


@app.post("/guild/{guild_id}/suggestions/status")
async def suggestions_status(request: Request,guild_id:int,suggestion_id:int=Form(...),status:str=Form(...),reason:str=Form("")):
    if (r := await require_auth(request)): return r
    if status not in {"pending","approved","denied"}: return RedirectResponse(f"/guild/{guild_id}/suggestions",status_code=303)
    row=db.get_suggestion(suggestion_id)
    if row and row[1]==guild_id: db.set_suggestion_status(suggestion_id,status,_requester_id(request) or 0,reason[:1024])
    return RedirectResponse(f"/guild/{guild_id}/suggestions",status_code=303)


REACTION_MENU_MAX_ROWS = 10
# Unicode emoji or a custom one written <:name:id> / <a:name:id>. The bot does
# the authoritative check (scheduler._handle_create_reaction_role_menu).
_CUSTOM_EMOJI_RE = re.compile(r"<a?:[A-Za-z0-9_]{2,32}:\d{15,21}>")
# Keycap emoji (1️⃣, #️⃣, *️⃣) start with a plain digit or symbol.
_KEYCAP_EMOJI_RE = re.compile("[0-9#*]\ufe0f?\u20e3")


def _looks_like_emoji(value: str) -> bool:
    if _CUSTOM_EMOJI_RE.fullmatch(value) or _KEYCAP_EMOJI_RE.fullmatch(value):
        return True
    # A unicode emoji is short and contains no letters, digits or spaces.
    return 0 < len(value) <= 16 and not any(ch.isalnum() or ch.isspace() for ch in value)


def parse_reaction_menu_rows(form, guild_id: int) -> tuple[list[dict], str | None]:
    """Read emoji_N / role_N fields from the builder. Returns (items, error)."""
    problems = auto_grant_role_problems(guild_id)
    known = {rid: name for rid, name, _pos in db.list_bot_roles(guild_id)}
    items, seen_emoji, seen_roles = [], set(), set()
    for n in range(1, REACTION_MENU_MAX_ROWS + 1):
        emoji = str(form.get(f"emoji_{n}", "")).strip()
        role_raw = str(form.get(f"role_{n}", "")).strip()
        if not emoji and not role_raw:
            continue
        if not emoji or not role_raw:
            return items, f"Row {n} needs both an emoji and a role."
        if not _looks_like_emoji(emoji):
            return items, f"Row {n}: {emoji!r} doesn't look like an emoji. Pick one from the list, or paste a custom emoji."
        if not role_raw.isdigit() or int(role_raw) not in known:
            return items, f"Row {n}: choose a role from the list."
        role_id = int(role_raw)
        if role_id in problems:
            return items, f"Row {n}: {problems[role_id]}"
        if emoji in seen_emoji:
            return items, f"Row {n}: {emoji} is used twice. Each emoji can only give one role."
        if role_id in seen_roles:
            return items, f"Row {n}: @{known[role_id]} is already in the menu."
        seen_emoji.add(emoji)
        seen_roles.add(role_id)
        items.append({"emoji": emoji, "role_id": role_id, "role_name": known[role_id]})
    if not items:
        return items, "Add at least one emoji and role."
    return items, None


def _reaction_menus(guild_id: int) -> list[dict]:
    """Bindings grouped by the message they're on, newest message first."""
    menus: dict[int, dict] = {}
    for msg_id, chan_id, emoji, role_id in db.list_reaction_roles(guild_id):
        menu = menus.setdefault(msg_id, {
            "message_id": msg_id, "channel_id": chan_id, "channel_name": channel_label(guild_id, chan_id),
            "jump_url": f"https://discord.com/channels/{guild_id}/{chan_id}/{msg_id}", "bindings": [],
        })
        menu["bindings"].append({"emoji": emoji, "role_id": role_id, "role_name": role_label(guild_id, role_id)})
    return sorted(menus.values(), key=lambda m: m["message_id"], reverse=True)


@app.get("/guild/{guild_id}/reactionroles")
async def reactionroles_page(request: Request, guild_id: int):
    if (r := await require_auth(request)):
        return r
    draft = request.session.pop("reaction_menu_draft", None)
    return render(
        request, "reactionroles.html", guild_id, "reactionroles", menus=_reaction_menus(guild_id),
        text_channels=db.list_bot_channels(guild_id, "text") + db.list_bot_channels(guild_id, "news"),
        roles=db.list_bot_roles(guild_id), max_rows=REACTION_MENU_MAX_ROWS,
        draft=draft if isinstance(draft, dict) else {},
    )


@app.post("/guild/{guild_id}/reactionroles/menu")
async def queue_create_reaction_role_menu(request: Request, guild_id: int):
    """Visual builder: channel, title, description and up to ten emoji/role
    rows. The bot re-checks everything with live data before posting."""
    if (r := await require_auth(request)):
        return r
    form = await request.form()
    title = str(form.get("title", "")).strip()[:256] or "Reaction Roles"
    description = str(form.get("description", "")).strip()[:4000] or "React below to add/remove a role."
    raw_channel = str(form.get("channel_id", "")).strip()
    channel_id = int(raw_channel) if raw_channel.isdigit() else 0
    items, error = parse_reaction_menu_rows(form, guild_id)
    if not error and not validate_channel(guild_id, channel_id, ("text", "news")):
        error = "Choose the channel to post the menu in."
    if error:
        # Keep what they typed (session cookie, so nothing lands in the URL).
        # The whole session lives in a ~4 KB cookie, and JSON escapes each
        # non-ASCII character to 6 bytes, so the draft is kept small. If the
        # cookie were too big the browser would drop it, and the error with it.
        request.session["reaction_menu_draft"] = {
            "error": error, "channel_id": channel_id, "title": title[:100], "description": description[:300],
            "rows": [[str(form.get(f"emoji_{n}", ""))[:48], str(form.get(f"role_{n}", ""))[:20]]
                     for n in range(1, REACTION_MENU_MAX_ROWS + 1)],
        }
        # ?error=menu too, so the page still says something went wrong even
        # if the draft didn't survive.
        return RedirectResponse(f"/guild/{guild_id}/reactionroles?error=menu#builder", status_code=303)
    job_id = db.queue_dashboard_job(
        "create_reaction_role_menu", guild_id, "reaction_role_menu",
        f"Menu \"{title[:80]}\" in {channel_label(guild_id, channel_id)} ({len(items)} role{'s' if len(items) != 1 else ''})",
        {"channel_id": channel_id, "title": title, "description": description,
         "items": [{"emoji": i["emoji"], "role_id": i["role_id"]} for i in items]},
        requested_by=_requester_id(request),
    )
    await _wake("scheduler")
    return RedirectResponse(f"/guild/{guild_id}/reactionroles?job={job_id}", status_code=303)


@app.post("/guild/{guild_id}/reactionroles/add")
async def queue_add_reaction_role(
    request: Request, guild_id: int, message: str = Form(...),
    emoji: str = Form(...), role_id: int = Form(...), channel_id: Optional[int] = Form(None),
):
    if (r := await require_auth(request)):
        return r
    if not validate_role(guild_id, role_id):
        return RedirectResponse(f"/guild/{guild_id}/reactionroles?error=role", status_code=303)
    if role_id in auto_grant_role_problems(guild_id):
        return RedirectResponse(f"/guild/{guild_id}/reactionroles?error=roleperm", status_code=303)

    link_channel_id, parsed_message_id = parse_message_reference(message)
    if parsed_message_id is None:
        return RedirectResponse(f"/guild/{guild_id}/reactionroles?error=message", status_code=303)

    target_channel_id = link_channel_id if link_channel_id is not None else channel_id
    if target_channel_id is None or not validate_channel(guild_id, target_channel_id, ("text", "news")):
        return RedirectResponse(f"/guild/{guild_id}/reactionroles?error=channel", status_code=303)

    emoji = emoji.strip()
    if not emoji or len(emoji) > 100:
        return RedirectResponse(f"/guild/{guild_id}/reactionroles?error=emoji", status_code=303)

    # The dashboard has no live Discord connection of its own (it only
    # shares bot.db over a mounted volume) - it can't place the reaction on
    # the message itself. It queues the request as a scheduled event with a
    # run_at of "now", and the bot (which does have a connection) picks it
    # up and does the actual work on its next scheduler tick - same
    # mechanism as tempbans/reminders, just with near-immediate timing
    # instead of a future one. See scheduler._handle_add_reaction_role.
    job_id = db.queue_dashboard_job(
        "add_reaction_role", guild_id, "reaction_role", f"{emoji} → {role_label(guild_id, role_id)}",
        {"channel_id": target_channel_id, "message_id": parsed_message_id, "emoji": emoji, "role_id": role_id},
        requested_by=_requester_id(request),
    )
    await _wake("scheduler")
    return RedirectResponse(f"/guild/{guild_id}/reactionroles?job={job_id}", status_code=303)


@app.post("/guild/{guild_id}/reactionroles/delete")
async def delete_reaction_role(request: Request, guild_id: int, message_id: int = Form(...), emoji: str = Form(...)):
    if (r := await require_auth(request)):
        return r
    db.remove_reaction_role(guild_id, message_id, emoji)
    return RedirectResponse(f"/guild/{guild_id}/reactionroles?flash=saved", status_code=303)


@app.get("/guild/{guild_id}/stickyroles")
async def stickyroles_page(request: Request, guild_id: int):
    if (r := await require_auth(request)):
        return r
    cfg = db.get_guild_config(guild_id)
    excluded_ids = set(db.list_sticky_role_exclusions(guild_id))
    roles = [
        (rid, name, position, rid in excluded_ids)
        for rid, name, position in db.list_bot_roles(guild_id)
    ]
    return render(
        request, "stickyroles.html", guild_id, "stickyroles",
        enabled=cfg["sticky_roles_enabled"],
        roles=roles,
    )


@app.post("/guild/{guild_id}/stickyroles/toggle")
async def stickyroles_toggle(request: Request, guild_id: int, enabled: Optional[str] = Form(None)):
    if (r := await require_auth(request)):
        return r
    db.set_sticky_roles_enabled(guild_id, enabled == "on")
    return RedirectResponse(f"/guild/{guild_id}/stickyroles?flash=saved", status_code=303)


@app.post("/guild/{guild_id}/stickyroles/exclude")
async def stickyroles_exclude(request: Request, guild_id: int, role_id: int = Form(...)):
    if (r := await require_auth(request)):
        return r
    valid_roles = {rid for rid, _, _ in db.list_bot_roles(guild_id)}
    if role_id in valid_roles:
        db.add_sticky_role_exclusion(guild_id, role_id)
    return RedirectResponse(f"/guild/{guild_id}/stickyroles?flash=saved", status_code=303)


@app.post("/guild/{guild_id}/stickyroles/include")
async def stickyroles_include(request: Request, guild_id: int, role_id: int = Form(...)):
    if (r := await require_auth(request)):
        return r
    db.remove_sticky_role_exclusion(guild_id, role_id)
    return RedirectResponse(f"/guild/{guild_id}/stickyroles?flash=saved", status_code=303)


@app.get("/guild/{guild_id}/invites")
async def invites_page(request: Request, guild_id: int):
    if (r := await require_auth(request)):
        return r
    leaderboard = [
        {"inviter_id": inviter_id, "inviter_name": member_label(guild_id, inviter_id), "count": count}
        for inviter_id, count in db.list_invite_leaderboard(guild_id, 25)
    ]
    recent = [
        {
            "user_name": member_label(guild_id, user_id),
            "inviter_name": member_label(guild_id, inviter_id) if inviter_id else "Unknown (vanity URL, deleted invite, or no permission to list invites)",
            "invite_code": invite_code or "-",
            "date_str": datetime.fromtimestamp(created_at).strftime("%Y-%m-%d %H:%M"),
        }
        for user_id, inviter_id, invite_code, created_at in db.list_recent_invite_joins(guild_id, 30)
    ]
    milestones = [
        {"invite_count": count, "role_id": role_id, "role_name": role_label(guild_id, role_id)}
        for count, role_id in db.list_invite_milestones(guild_id)
    ]
    return render(
        request, "invites.html", guild_id, "invites",
        leaderboard=leaderboard, recent=recent, milestones=milestones,
        role_choices=db.list_bot_roles(guild_id),
        quick_leaves=db.count_quick_leaves(guild_id, 24),
    )


@app.post("/guild/{guild_id}/invites/milestones/add")
async def add_invite_milestone(request: Request, guild_id: int, invite_count: int = Form(...), role_id: int = Form(...)):
    if (r := await require_auth(request)):
        return r
    if invite_count < 1 or not validate_role(guild_id, role_id):
        return RedirectResponse(f"/guild/{guild_id}/invites?error=milestone", status_code=303)
    if role_id in auto_grant_role_problems(guild_id):
        return RedirectResponse(f"/guild/{guild_id}/invites?error=roleperm", status_code=303)
    db.set_invite_milestone(guild_id, invite_count, role_id)
    return RedirectResponse(f"/guild/{guild_id}/invites?flash=saved", status_code=303)


@app.post("/guild/{guild_id}/invites/milestones/delete")
async def delete_invite_milestone(request: Request, guild_id: int, invite_count: int = Form(...)):
    if (r := await require_auth(request)):
        return r
    db.remove_invite_milestone(guild_id, invite_count)
    return RedirectResponse(f"/guild/{guild_id}/invites?flash=saved", status_code=303)
