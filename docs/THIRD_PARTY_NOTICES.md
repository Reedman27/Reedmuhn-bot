# Third-Party Notices

Reedmuhn itself is licensed under the GNU AGPL v3 or later (see `LICENSE`).
The third-party components below are under permissive licenses, which are
compatible with the AGPL: they keep their original copyright notices and
license text, and the combined work is distributed under the AGPL.

## Vocard — music subsystem

ReedMuhn's music subsystem (`voicelink/` and `cogs/music/music.py`) is
based on **Vocard**, created by **Vocard Development / ChocoMeow**.

- Original project: https://github.com/ChocoMeow/Vocard
- License: MIT (full text preserved in `voicelink/VOCARD_LICENSE`)

The Vocard copyright/license header remains in the substantial derived source
files. ReedMuhn's port changes the surrounding bot integration and replaces
Vocard's document persistence layer with SQLite in `voicelink/sqlite_db.py`.
The `/music` commands are exposed as ReedMuhn's single `music` application
command group so the bot stays under Discord's top-level command limit.


## MusixMatch lyrics client

The `musixmatch` lyrics provider in `voicelink/lyrics.py` is derived from
**musicxmatch-api**, copyright (c) 2025 Strvm.

- Project: https://github.com/Strvm/musicxmatch-api
- License: MIT (full text kept above the class in that file)

## DejaVu fonts

`core/assets/DejaVuSans.ttf` and `DejaVuSans-Bold.ttf` draw the welcome cards.

- Project: https://dejavu-fonts.github.io
- License: Bitstream Vera / Arev font licenses, with DejaVu's changes in the
  public domain (https://dejavu-fonts.github.io/License.html)

## Lavalink

The music feature uses a separate **Lavalink** server for audio processing.

- Project: https://github.com/lavalink-devs/Lavalink
- License: MIT
- YouTube source plugin: https://github.com/lavalink-devs/youtube-source
- License: MIT

Lavalink is packaged as its own image under `lavalink/` and can be published
separately from the ReedMuhn bot image.
