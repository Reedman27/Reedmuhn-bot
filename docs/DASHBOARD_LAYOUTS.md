# Dashboard styles

The Style selector in the WebUI top bar saves its value in the current browser
under `reedmuhn-dashboard-layout`.

| Value | Look | Navigation |
| --- | --- | --- |
| `original` | The production Reedmuhn dashboard (default) | Grouped sidebar |
| `wii` | Channel cells, highlight ring, bottom bar with clock | One group per page; arrows or dots to change group |
| `ps3` | Field with slow waves, thin XMB-style row | Category row; the selected category's pages are listed below it. A Settings category holds Dashboard Settings and the source code link |

## Colours

The style only sets the shape. Colours come from the theme chosen in
Dashboard Settings (saved as `reedmuhn-theme`), the same for every style: the
Wii and PS3 rules in `dashboard-layouts.css` use the theme's CSS variables
(`--bg`, `--card`, `--text`, `--muted`, `--accent`, `--border`, ...) and
`color-mix()`, never fixed colours. Two themes in the "Consoles" group bring
back the original looks: **Wii** (pale grey with blue) and **PS3** (deep
blue). They work with any style.

## Original style behaviour

- The top bar stays at the top while you scroll and the sidebar fills the
  rest of the window.
- The page doesn't shift sideways between short and long pages (the
  scrollbar's space is always reserved).
- Under 760px wide the sidebar folds away behind a **Menu** button in the top
  bar, which opens it scrolled to the current page (Escape closes it). Without
  JavaScript the sidebar stays open.

## Updates

CSS and JavaScript are served with `Cache-Control: no-cache`, so the browser
checks for a new version on every load (a cheap 304 when nothing changed).
Before this, a browser could keep an old stylesheet for hours after an update
and show new pages with old styling.

An older saved value (such as the retired `adminator`) falls back to `original`.

The preference does not create a server setting, database column, or change the
selected guild. Every style uses the same Jinja page content, FastAPI routes,
OAuth/session middleware, CSRF and origin checks, and Full/Staff authorization.
The Wii and PS3 menus are cloned from the already-rendered, permission-filtered
sidebar, so a style can never expose a page the sidebar would hide. No framework
or runtime dependency is added; the wave background is a CSS data-URI image and
is switched off under `prefers-reduced-motion`.
