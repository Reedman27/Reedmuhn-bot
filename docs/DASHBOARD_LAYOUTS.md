# Dashboard styles

The Style selector in the WebUI top bar saves its value in the current browser
under `reedmuhn-dashboard-layout`.

| Value | Look | Navigation |
| --- | --- | --- |
| `original` | The production Reedmuhn dashboard (default) | Grouped sidebar |
| `wii` | Pale menu, white channel cells, blue highlight, bottom bar with clock | One group per page; arrows or dots to change group |
| `ps3` | Deep blue field with slow waves, thin XMB-style row | Category row; the selected category's pages are listed below it |

An older saved value (such as the retired `adminator`) falls back to `original`.

The preference does not create a server setting, database column, or change the
selected guild. Every style uses the same Jinja page content, FastAPI routes,
OAuth/session middleware, CSRF and origin checks, and Full/Staff authorization.
The Wii and PS3 menus are cloned from the already-rendered, permission-filtered
sidebar, so a style can never expose a page the sidebar would hide. No framework
or runtime dependency is added; the wave background is a CSS data-URI image and
is switched off under `prefers-reduced-motion`.
