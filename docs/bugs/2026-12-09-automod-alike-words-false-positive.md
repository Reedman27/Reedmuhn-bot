# AutoMod "alike words" false positive (2026-12-09)

Status: **fixed**, branch `claude/reedmuhn-bot-audit-gj9dns`
(commits `04b34e0`, `18759df`).

## Symptom

A member asked for building designs after their base was raided. AutoMod
removed the message "for using a banned word". None of the configured banned
words appeared in it. The server had **alike words** (fuzzy matching) on.

## Root cause

`core/automod_checks.py` → `contains_banned_word()` has two paths:

1. **Exact** — regex with `\b` word boundaries. Correct; not involved.
2. **Fuzzy / alike words** — `_normalize_for_fuzzy_match()` was run on the
   **whole message**. It lower-cased, mapped leetspeak, then deleted
   *every* non-alphanumeric character, **including spaces**, and the result
   was checked with a plain `banned in message` substring test.

Deleting spaces glues every word to its neighbours:

```
"Our base got raided last night so we're rebuilding it..."
→ "ourbasegotraidedlastnightsowererebuildingit..."
```

Any banned term that appears across a word join (`las|t nig|ht`) or inside
an unrelated word becomes a "match". Reproducing with the reconstructed
message and a list of common filter terms showed a short, commonly-filtered
three-letter term matching across **"last night"**. The same flaw makes
any short term fire inside ordinary words (the classic "Scunthorpe problem").

Why it went unnoticed: the docstring said fuzzy was "deliberately
aggressive" and opt-in, and there were no tests for `contains_banned_word`
at all. The member-facing reason ("using a banned word") and the log did not
say which term or which path matched, so a moderator could not tell why.

Ruled out: spam/caps/mention/duplicate rules (they have their own reasons),
the GIF and invite rules (checked first, different reasons), Unicode in the
exact path (it was the fuzzy path), and the review queue (only changes
*when* the ladder applies, not *what* matches).

## Fix

`core/automod_checks.py`

- `_normalize_exact()` (new): NFKC + `casefold()` + strip invisible format
  characters (zero-width space, soft hyphen). Used by **both** paths so case
  and Unicode are handled the same way.
- `_normalize_for_fuzzy_match()`: same evasion folding as before
  (leetspeak, accents, internal punctuation, `aaaa` → `a`) but now applied
  to **one word at a time**. Keeps letters of any script (`isalnum`) instead
  of only `a-z0-9`.
- `_fuzzy_candidates()` (new): splits the message on whitespace, strips
  sentence punctuation from each word's ends (so `bad!` isn't read as
  leetspeak `badi`), normalizes each word, and separately joins runs of
  2+ single-character tokens to catch `b a d`.
- `_fuzzy_match()` (new): a term matches a word that equals it, optionally
  plus one common ending (`s, es, ed, er, ers, ing, in, y, z`) or stretched
  last letter; phrases match the same number of consecutive words; spaced
  runs may contain the term.
- `contains_banned_word()`: exact path uses `(?<!\w)…(?!\w)` lookarounds
  instead of `\b`, so terms that start/end with a symbol (`$tuff`, `c++`)
  match. A term ending in `*` is an **explicit prefix match** — the only way
  a partial word counts.

`cogs/moderation/automod.py`

- `_check_message()` returns `(reason, queue_for_review, detail)`.
  Reason is now `using a banned word (exact match)` or
  `(alike-words match)`. `detail` (`Banned word, <mode>: ||term||`) is shown
  only in the staff AutoMod log as a "Matched rule" field — never in the DM.

`webui/templates/automod.html`, `webui/wiki_pages.py`: explain word-by-word
matching and the `*` syntax.

## Behaviour changes to know about

- A short stem no longer catches longer words containing it. If your list
  relied on that (e.g. a stem meant to catch several longer forms), either
  list the full forms or add `*` to the stem. Note `stem*` also matches
  innocent words that *start* with the stem — that is now your explicit
  choice.
- The reason text stored in violation history changed (now includes the
  match mode). Nothing in the code parses it.

## Tests

`tests/test_automod_banned_words.py` — 64 tests, synthetic terms only
(`zork`, `badword`, …): the raid message (both modes), cross-word and
inside-word collisions, exact, case, punctuation, symbol-led terms, phrases,
leetspeak/dotted/spaced/stretched/suffix variations, Unicode (fullwidth,
zero-width, soft hyphen, accents, non-Latin), multi-word messages,
never-trigger messages, `*` prefix terms, and cog-level checks that the
reason never contains the term while the staff detail does.

19 of the original 58 tests **fail on the old code** (verified by running the
suite against `git show HEAD~2:core/automod_checks.py`), and all pass now.
Full suites: bot `pytest tests` 190 passed; dashboard `pytest webui/tests`
861 passed.

## Remaining limitations

- A word split by a single stray space (`zor k`) is not caught; joining
  arbitrary neighbours is exactly what caused this bug.
- Endings outside the short list (`-ish`, `-ness`) need `*` or an explicit
  entry.
- ~~Edited messages are not re-checked by AutoMod.~~ They are since
  2026-12-24, and since 2026-12-25 also when the message is too old to be in
  the bot's memory.
- Banned phrases can't contain commas (list is stored comma-separated).
- Not tested against live Discord (no bot token in the audit environment).
