# SPDX-License-Identifier: AGPL-3.0-or-later
"""Banned-word filter: exact and "alike words" (fuzzy) matching.

Regression suite for the false positive where an innocent message about
rebuilding a raided base was removed for "using a banned word". Root cause:
the fuzzy path stripped every space from the WHOLE message and ran a plain
substring search, so a term could match across two words ("last night" ->
"lastnight") or inside an unrelated longer word.

All banned terms here are synthetic placeholders ("zork", "badword", ...)
chosen to reproduce the same collisions without real slurs or profanity.
"""
from __future__ import annotations

import pytest

from core.automod_checks import contains_banned_word

# The innocent message from the bug report, reconstructed.
RAID_MESSAGE = (
    "Our base got raided last night so we're rebuilding it. "
    "Anyone have some good building designs?"
)

# Synthetic terms that only exist in RAID_MESSAGE once spaces are removed
# ("raiDED LAst" / "lasT NIght") or inside an innocent word ("rebUILding").
# The original real-world hit was a 3-letter term spanning "last night".
CROSS_WORD_TERMS = ["dla", "tni", "tnig", "dlast"]
INSIDE_WORD_TERMS = ["uil", "esign", "aide"]

WORDS = ["zork", "badword", "frob"]


def hit(text, words=WORDS, fuzzy=True):
    return contains_banned_word(text, words, fuzzy=fuzzy)


# --------------------------------------------------- screenshot regression

@pytest.mark.parametrize("fuzzy", [False, True])
def test_raid_rebuild_message_is_not_flagged(fuzzy):
    terms = CROSS_WORD_TERMS + INSIDE_WORD_TERMS + WORDS
    assert contains_banned_word(RAID_MESSAGE, terms, fuzzy=fuzzy) is None


@pytest.mark.parametrize("term", CROSS_WORD_TERMS)
def test_fuzzy_never_matches_across_word_boundaries(term):
    assert hit(RAID_MESSAGE, [term]) is None


@pytest.mark.parametrize("term", INSIDE_WORD_TERMS)
def test_fuzzy_never_matches_inside_unrelated_word(term):
    assert hit(RAID_MESSAGE, [term]) is None


# --------------------------------------------------------- exact matches

@pytest.mark.parametrize("fuzzy", [False, True])
def test_exact_match_is_reported_as_exact(fuzzy):
    assert hit("you are a zork", fuzzy=fuzzy) == ("zork", False)


@pytest.mark.parametrize("text", ["ZORK", "Zork", "zOrK"])
def test_capitalization_does_not_matter(text):
    assert hit(text, fuzzy=False) == ("zork", False)


@pytest.mark.parametrize("text", ["zork!", "(zork)", "zork.", "\"zork\"", "zork?!", "...zork,"])
def test_surrounding_punctuation_still_exact(text):
    assert hit(text, fuzzy=False) == ("zork", False)


def test_term_starting_with_symbol_matches_at_message_start():
    # \b before "$" used to require a preceding word character, so a
    # symbol-led term at the start of a message never matched.
    assert contains_banned_word("$tuff happens", ["$tuff"]) == ("$tuff", False)
    assert contains_banned_word("i like c++ a lot", ["c++"]) == ("c++", False)
    assert contains_banned_word("abc++", ["c++"]) is None


def test_multi_word_phrase_exact():
    assert hit("that is a big frob deal", ["frob deal"], fuzzy=False) == ("frob deal", False)


def test_configured_term_whitespace_and_case_ignored():
    assert hit("zork", ["  ZoRk  "], fuzzy=False) == ("zork", False)
    assert hit("zork", ["", "   "], fuzzy=True) is None


# ------------------------------------------------- intended variations

@pytest.mark.parametrize("text", [
    "b4dw0rd",          # leetspeak
    "b@dword",
    "b.a.d.w.o.r.d",    # internal punctuation
    "b-a-d-w-o-r-d",
    "b a d w o r d",    # spaced out
    "you b a d w o r d",
    "baaaadword",       # stretched
    "badworddd",
    "badwords",         # common suffixes
    "badwording",
    "b4dword!!!",       # trailing "!" is punctuation, not leetspeak "i"
])
def test_fuzzy_catches_intended_variations(text):
    assert hit(text) == ("badword", True)


def test_variations_ignored_when_fuzzy_off():
    assert hit("b4dw0rd", fuzzy=False) is None
    assert hit("b a d w o r d", fuzzy=False) is None


def test_fuzzy_phrase_with_variation():
    assert hit("big fr0b d34l", ["frob deal"]) == ("frob deal", True)


def test_leetspeak_bang_inside_word_still_maps():
    # "!" inside a word is leetspeak for "i" (only edge "!" is stripped).
    assert hit("fr!b", ["frib"]) == ("frib", True)


# ----------------------------------------- innocent look-alikes / substrings

@pytest.mark.parametrize("text", [
    "zorkington is a town",       # term is a prefix of an unrelated word
    "the mazork thing",           # term inside a word
    "badwordsmith",               # not a recognised variation suffix
    "zor k",                      # one stray split letter isn't a spaced run
    "we zo rk",                   # two-letter fragments aren't single letters
])
def test_innocent_lookalikes_not_flagged(text):
    assert hit(text) is None


def test_classic_scunthorpe_style_collisions():
    # Short synthetic term embedded in ordinary words / across words.
    assert hit("class pass glass", ["ass"]) is None
    assert hit("the hat is red", ["this"]) is None    # "the hat is" -> "thehatis"
    assert hit("I got it", ["tit"]) is None           # "got it" -> "gotit"


# ------------------------------------------------- unicode normalization

@pytest.mark.parametrize("text", [
    "ｚｏｒｋ",   # fullwidth z o r k
    "zo​rk",                 # zero-width space inside the word
    "z­ork",                 # soft hyphen inside the word
])
def test_unicode_compat_and_invisible_chars_match_exactly(text):
    assert hit(text, fuzzy=False) == ("zork", False)


def test_accents_caught_by_fuzzy_only():
    assert hit("zörk", fuzzy=False) is None
    assert hit("zörk") == ("zork", True)


def test_non_latin_text_does_not_crash_or_match():
    assert hit("привет 你好") is None


# -------------------------------------------------- multi-word messages

def test_term_found_among_many_words():
    assert hit("hey everyone, this zork keeps losing") == ("zork", False)
    assert hit("hey everyone, this z0rk keeps losing") == ("zork", True)


def test_first_configured_term_wins():
    assert hit("frob and zork", ["zork", "frob"], fuzzy=False) == ("zork", False)


@pytest.mark.parametrize("text", [
    "",
    "   ",
    "gg wp",
    "Anyone want to help rebuild the base after the raid?",
    "I need 4 5 more wood",          # lone digits aren't treated as a spaced word
    "a b c d e f",
    "hello!!! how are you???",
    "https://example.com/zorkington",
])
def test_messages_that_should_never_trigger(text):
    assert hit(text) is None


# ------------------------------------------------------ cog: rule reporting

def _cog_and_message(tmp_path, content, fuzzy):
    pytest.importorskip("discord")
    from types import SimpleNamespace
    from collections import defaultdict
    from cogs.moderation.automod import AutoMod
    from core.automod_checks import UserMessageTracker
    from core.db import Db

    db = Db(str(tmp_path / "bot.db"))
    db.set_automod_words(1, ["zork"])
    db.set_automod_fuzzy_words(1, fuzzy)
    cog = object.__new__(AutoMod)
    cog.bot = SimpleNamespace(db=db, get_cog=lambda name: None)
    cog.trackers = defaultdict(UserMessageTracker)
    msg = SimpleNamespace(
        content=content, mentions=[], attachments=[],
        guild=SimpleNamespace(id=1), channel=SimpleNamespace(id=10),
        author=SimpleNamespace(id=42),
    )
    return cog, db.get_automod_config(1), msg


@pytest.mark.parametrize("content,fuzzy,mode", [
    ("a zork here", False, "exact match"),
    ("a z0rk here", True, "alike-words match"),
])
def test_check_message_reports_rule_without_leaking_term(tmp_path, content, fuzzy, mode):
    cog, cfg, msg = _cog_and_message(tmp_path, content, fuzzy)
    reason, queue, detail = cog._check_message(msg, cfg, cog.trackers[0], 0.0, invite_hit=False)
    assert reason == f"using a banned word ({mode})"
    assert "zork" not in reason          # reason is DM'd to the member
    assert detail == f"Banned word, {mode}: ||zork||"  # staff log only
    assert queue is False


def test_check_message_raid_message_clean_with_fuzzy_on(tmp_path):
    cog, cfg, msg = _cog_and_message(tmp_path, RAID_MESSAGE, True)
    assert cog._check_message(msg, cfg, cog.trackers[0], 0.0, invite_hit=False) is None


# ------------------------------------------- explicit prefix ("stem*") terms

def test_prefix_term_matches_longer_words_only_when_asked():
    assert hit("zorkish", ["zork"]) is None
    assert hit("zorkish", ["zork*"], fuzzy=False) == ("zork*", False)
    assert hit("z0rkish", ["zork*"]) == ("zork*", True)
    assert hit("zork", ["zork*"], fuzzy=False) == ("zork*", False)


def test_prefix_term_still_respects_start_of_word():
    assert hit("mazorkish", ["zork*"]) is None
    assert hit("last zor kish", ["zork*"]) is None


def test_bare_star_is_ignored():
    assert hit("anything at all", ["*", "**"]) is None
