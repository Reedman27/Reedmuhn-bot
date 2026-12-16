# SPDX-License-Identifier: AGPL-3.0-or-later
"""Automod detection logic, ported from YAGPDB's automod/triggers.go. The
algorithms here are deliberately kept as plain functions with no discord.py
objects involved, mirroring the approach in core/utils.py's tempnick_self_allowed
- easy to unit test the actual decision logic directly, separate from
Discord API calls or event wiring.
"""
import re
import unicodedata
from collections import deque
from dataclasses import dataclass, field

# Matches discord.gg/xxx, discordapp.com/invite/xxx, discord.com/invite/xxx -
# same pattern YAGPDB uses (common/invites.go's DiscordInviteSource.Regex).
INVITE_REGEX = re.compile(
    r"(?i)(?:discord\.gg|discordapp\.com/+invite|discord\.com/+invite)/+([a-zA-Z0-9-]+)"
)


def find_invite_codes(text: str) -> list[str]:
    """Every discord.gg/xxx style invite code found in the text."""
    return INVITE_REGEX.findall(text)


# Domains that serve GIFs as their whole reason for existing - a link to
# one of these is almost always someone sharing a GIF even when Discord's
# own link preview doesn't embed it as an image. Deliberately just the
# well-known GIF sites, not every site that can host a stray .gif.
GIF_DOMAINS = ("tenor.com", "giphy.com", "gph.is", "media.giphy.com", "media.tenor.com")

_GIF_URL_REGEX = re.compile(r"(?i)\bhttps?://\S+")


def is_gif_url(url: str) -> bool:
    """A URL that's either a direct .gif file or a link to a known
    GIF-hosting site (Tenor, Giphy) - covers both "someone attached a .gif"
    and "someone pasted a Tenor link", which Discord's own GIF picker
    produces as the latter."""
    lowered = url.lower().split("?", 1)[0]
    if lowered.endswith(".gif"):
        return True
    return any(domain in lowered for domain in GIF_DOMAINS)




GIF_LINK_RE = re.compile(r"https?://[^\s<>]+", re.IGNORECASE)


def gif_identifiers(content: str = "", attachment_filenames: list[str] = (), attachment_content_types: list[str] = ()) -> list[str]:
    """Return normalized identifiers for GIF content in a message.

    Identifiers are exact URLs for pasted GIF links and exact filenames for
    uploaded GIFs.  The caller can use these to implement precise allow/block
    lists without weakening the blanket GIF detector.
    """
    found = []
    for url in GIF_LINK_RE.findall(content or ""):
        if is_gif_url(url):
            found.append(url.rstrip("),.!?\"'"))
    for filename, content_type in zip(attachment_filenames, attachment_content_types or [None] * len(attachment_filenames)):
        if filename and (filename.lower().endswith(".gif") or (content_type or "").lower() == "image/gif"):
            found.append(filename)
    return found


def contains_gif(content: str, attachment_filenames: list[str] = (), attachment_content_types: list[str] = ()) -> bool:
    """True if the message is carrying a GIF by any of the three ways
    Discord actually delivers one: an uploaded .gif attachment (checked by
    both filename and the more reliable content-type, since a renamed file
    extension wouldn't fool the content-type), a pasted link to a
    GIF-hosting site, or a bare .gif URL. `content` is the raw message
    text; attachment_filenames/attachment_content_types come from
    message.attachments (name and content_type respectively).
    """
    for content_type in attachment_content_types:
        if content_type and content_type.lower() == "image/gif":
            return True
    for filename in attachment_filenames:
        if filename and filename.lower().endswith(".gif"):
            return True
    for url in _GIF_URL_REGEX.findall(content):
        if is_gif_url(url):
            return True
    return False


def caps_violation(text: str, min_len: int, percent_threshold: int) -> bool:
    """Port of YAGPDB's AllCapsTrigger. Counts case-changeable characters
    (letters that have a distinct upper/lower form - so punctuation and
    numbers don't count toward the percentage either way), triggers only if
    BOTH the raw count of capitals meets min_len AND the percentage of
    capitals among case-changeable characters meets the threshold. The
    dual condition is what stops a 3-character "OK!" from tripping a
    100%-caps rule meant for actual shouting.
    """
    total_capitalizable = 0
    num_caps = 0
    for ch in text:
        if ch.isupper():
            num_caps += 1
            total_capitalizable += 1
        elif ch.lower() != ch.upper():
            total_capitalizable += 1

    if total_capitalizable < 1 or num_caps < min_len:
        return False
    percentage = (num_caps * 100) // total_capitalizable
    return percentage >= percent_threshold


# Common leetspeak/lookalike substitutions used to evade a plain banned-word
# filter. Deliberately small and conservative (no OCR-style homoglyphs like
# Cyrillic "а") - just the substitutions people actually type on a regular
# keyboard.
_LEET_MAP = str.maketrans({
    "0": "o", "1": "i", "3": "e", "4": "a", "5": "s",
    "7": "t", "8": "b", "$": "s", "@": "a", "+": "t",
    "|": "l", "!": "i",
})


def _normalize_exact(text: str) -> str:
    """Case/Unicode normalization shared by both match paths: NFKC folds
    compatibility forms (fullwidth letters, ligatures) onto plain letters,
    casefold() is a stricter lower(), and invisible format characters
    (zero-width space/joiner, soft hyphen - Unicode category Cf) are
    dropped so they can't be wedged inside a word to dodge the filter."""
    text = unicodedata.normalize("NFKC", text).casefold()
    return "".join(ch for ch in text if unicodedata.category(ch) != "Cf")


def _normalize_for_fuzzy_match(text: str) -> str:
    """Collapses common evasion tricks inside ONE token (or one banned
    term) down to a plain run of letters/digits: leetspeak (`b4d`),
    internal punctuation (`b.a.d`), accents, and stretching (`baaaad`).

    Must only ever be applied to a single token - see _fuzzy_candidates.
    Applying it to a whole message (the original implementation) glues
    neighbouring words together, so "last night" became "lastnight" and
    any banned term spanning the join, or hiding inside an innocent word,
    matched as a substring.
    """
    normalized = unicodedata.normalize("NFKD", _normalize_exact(text))
    normalized = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    normalized = normalized.translate(_LEET_MAP)
    # Keep letters/digits of any script; drop punctuation, spaces, symbols.
    normalized = "".join(ch for ch in normalized if ch.isalnum())
    # Collapse runs of 3+ identical characters down to a single one, so
    # "baaaad" still matches "bad". A genuine double letter ("book") only
    # ever has 2 in a row and passes through unchanged.
    normalized = re.sub(r"(.)\1{2,}", r"\1", normalized)
    return normalized


# Sentence punctuation stripped from the ends of a token before leetspeak
# mapping, so "bad!" doesn't become "badi" and "(bad)" still reads as "bad".
# Leetspeak symbols that genuinely start a word ($, @) are not stripped;
# "!" and "|" are only stripped at the ends, never inside ("sh!t" keeps it).
_TOKEN_EDGE_PUNCT = ".,!?;:'\"()[]{}<>*_~`-|/\\"

# Endings an intentional variation commonly adds to a banned term
# ("words", "wording", "worded"). The fuzzy path accepts a token that is the
# banned term plus one of these - anything else (e.g. "night" vs a 3-letter
# term) is treated as a different word.
_VARIATION_SUFFIXES = ("", "s", "es", "ed", "er", "ers", "ing", "in", "y", "z")


def _fuzzy_candidates(text: str) -> tuple[list[str], list[str]]:
    """Splits a message into normalized words for the fuzzy path.

    Returns (tokens, spaced_runs):
      tokens      - each whitespace-separated word, edge punctuation
                    stripped, then normalized on its own.
      spaced_runs - consecutive single-character tokens joined together,
                    which is how "b a d" / "b . a . d" evasion shows up.
                    Only runs of 2+ single characters count, so ordinary
                    sentences never get glued together.
    """
    tokens: list[str] = []
    spaced_runs: list[str] = []
    run: list[str] = []
    for raw in _normalize_exact(text).split():
        stripped = raw.strip(_TOKEN_EDGE_PUNCT) or raw
        token = _normalize_for_fuzzy_match(stripped)
        if not token:
            continue
        tokens.append(token)
        if len(token) == 1:
            run.append(token)
            continue
        if len(run) >= 2:
            spaced_runs.append("".join(run))
        run = []
    if len(run) >= 2:
        spaced_runs.append("".join(run))
    return tokens, spaced_runs


def _fuzzy_match(term: str, tokens: list[str], spaced_runs: list[str], prefix: bool = False) -> bool:
    """Does `term` (one banned word or phrase) match the message's tokens?

    A single-word term matches a token equal to it, optionally followed by
    one common suffix. A multi-word phrase matches the same number of
    consecutive tokens. A spaced-out run matches if it contains the term,
    because a run of lone letters is itself the evasion signal.
    prefix=True (the term was written with a trailing "*") lets the last
    word match any token that starts with it.
    """
    parts = [_normalize_for_fuzzy_match(p) for p in term.split()]
    parts = [p for p in parts if p]
    if not parts:
        return False
    joined = "".join(parts)
    n = len(parts)
    for i in range(len(tokens) - n + 1):
        window = tokens[i:i + n]
        if window[:-1] != parts[:-1]:
            continue
        last, want = window[-1], parts[-1]
        if prefix and last.startswith(want):
            return True
        if any(last == want + suffix for suffix in _VARIATION_SUFFIXES):
            return True
        # Stretched suffix letters ("baddd") collapse to the same token.
        if last.startswith(want) and re.fullmatch(r"(.)\1*", last[len(want) - 1:]):
            return True
    return any(joined in run for run in spaced_runs)


def contains_banned_word(text: str, banned_words: list[str], fuzzy: bool = False) -> tuple[str, bool] | None:
    """Whole-word, case-insensitive match against a configured list.
    Returns (matched_word, was_fuzzy_only) or None.

    Exact path: the term must appear with no letter/digit directly before
    or after it, so "class" never trips a filter on "ass". Lookarounds are
    used instead of \\b so terms that start or end with a symbol ("$tuff",
    "c++") still match. Both sides go through _normalize_exact first, so
    case, fullwidth letters and zero-width characters are handled the same.

    Fuzzy ("alike words") path, opt-in per server: each WORD of the message
    is normalized on its own (leetspeak, internal punctuation, stretching,
    accents) and compared whole, plus runs of spaced-out single letters -
    see _fuzzy_candidates/_fuzzy_match. It never matches across word
    boundaries or inside an unrelated longer word.

    A term ending in "*" ("zork*") is an explicit prefix match: it also
    matches any word that starts with it ("zorking", "zorkish"), on both
    paths. That is the only way a partial word ever counts - it has to be
    asked for. The returned matched_word keeps the "*".

    was_fuzzy_only is True when only the fuzzy path matched, so callers can
    treat it with more caution (e.g. queue it for review).
    """
    lowered = _normalize_exact(text)
    fuzzy_parts = _fuzzy_candidates(text) if fuzzy else None
    for raw_word in banned_words:
        word = _normalize_exact(raw_word.strip())
        prefix = word.endswith("*")
        stem = word.rstrip("*").strip()
        if not stem:
            continue
        tail = "" if prefix else r"(?!\w)"
        if re.search(rf"(?<!\w){re.escape(stem)}{tail}", lowered):
            return (word, False)
        if fuzzy_parts and _fuzzy_match(stem, *fuzzy_parts, prefix=prefix):
            return (word, True)
    return None


def sliding_window_count(timestamps: list, now: float, window_seconds: int) -> int:
    """How many of the given timestamps fall within window_seconds of now.
    This is the core of YAGPDB's SlowmodeTrigger - a plain sliding-window
    rate check, used here for "X messages in Y seconds" spam detection."""
    cutoff = now - window_seconds
    return sum(1 for t in timestamps if t >= cutoff)


def count_consecutive_duplicates(history: list, now: float, window_seconds: int, current_content: str) -> int:
    """Port of YAGPDB's SpamTrigger. `history` is a list of (timestamp,
    normalized_content) for a user's past messages, oldest first. Walks
    backward from the most recent message and counts how many are
    consecutively identical to current_content within the time window -
    stopping at the first non-match, not counting matches scattered
    throughout history. That's deliberate: it catches someone spamming the
    same line repeatedly, not someone who happens to repeat a phrase twice
    with other messages in between.
    """
    target = current_content.strip().lower()
    count = 1  # the current message itself counts toward the threshold
    cutoff = now - window_seconds if window_seconds > 0 else None

    for ts, content in reversed(history):
        if cutoff is not None and ts < cutoff:
            break
        if content == target:
            count += 1
        else:
            break

    return count


@dataclass
class UserMessageTracker:
    """Per (guild, channel, user) rolling history, kept in memory only -
    same approach YAGPDB takes (reading its live message cache rather than
    hitting the database for this high-frequency check). Not persisted:
    losing this on a bot restart just means spam detection has a cold start,
    which is an acceptable tradeoff for something this ephemeral.
    """
    timestamps: deque = field(default_factory=lambda: deque(maxlen=200))
    contents: deque = field(default_factory=lambda: deque(maxlen=200))  # (timestamp, normalized_content) pairs

    def record(self, now: float, content: str) -> None:
        self.timestamps.append(now)
        self.contents.append((now, content.strip().lower()))
