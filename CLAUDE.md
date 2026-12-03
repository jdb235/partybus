# CLAUDE.md

A Flask server with three parts, started by `main.py`:

1. **RTD proxy** (`rtd_proxy/`): fetches RTD Denver's GTFS-Realtime protobuf feeds, adds stop names, headsigns and route short names from the static GTFS, and serves JSON at `/predictions/<stop_id>` (arrivals: route, headsign, minutes) and `/vehicles/<route_id>` (live buses: trip, `direction_id`, `stop_id`, `status`).
2. **Kindle display** (`kindle_display/`): an e-ink departure board page served at `/kindle_display/<stop_id>`. It reads `/predictions/<stop_id>` from the same origin, so no CORS is needed. The right half of the page is the stop's route map with live bus icons. On load the page asks `/assets/stop/<stop_id>.json?w=&h=` for a map at the panel's exact size in device pixels. The route is the one with the most scheduled trips at the stop, or `?route=` in the page URL. Every 60 seconds the page polls `/vehicles/<route>` alongside the departures, and only redraws icons that moved. The shown stop gets a ring on the map line (`drawMark()`), drawn before the buses so they sit on top.
3. **Map assets** (`assets/`): generates a route map PNG (a straight line with ticks and stop names on its left, plus a bus lane on each side of the line) and a JSON layout with each stop's pixel position and the lane x positions, saved as `assets/generated/<ROUTE>_<GTFS publish time>_<code hash>[_<W>x<H>].png/.json` (the size is added when it isn't 1072x1448). It's generated on first request. The code hash is 6 hex digits of `render.py`, `gtfs.py` and `bus_icon.png`. A new schedule or any change to those files gives a new name, and older files for the same route and size are deleted. A name's content never changes, so `/assets/file/` lets browsers cache it for a day; never redraw a map under an existing name, or browsers will pair an old image with a new layout. Endpoints: `/assets/stop/<stop_id>.json?w=&h=[&route=]`, `/assets/file/<name>`, `/assets/<route>.png|.json` (full screen), and `/assets/bus.png?w=`.

The long-term goal is to run the whole thing (server and browser) on a jailbroken Kindle Paperwhite 3 (ARMv7, 512 MB RAM, old WebKit browser).

## Layout

- `main.py` only creates the Flask `app`, registers the three blueprints, redirects `/` to the display, and runs the server. It passes `rtd_proxy.get_static_gtfs_zip` to `assets`.
- `rtd_proxy/__init__.py` holds the proxy blueprint, the feed caches, and `get_static_gtfs_zip()` (the daily GTFS download).
- `kindle_display/__init__.py` holds the blueprint, which only serves `index.html`.
- `kindle_display/index.html` is the whole page: departures plus the map with bus icons (HTML, CSS, JS, no libraries).
- `assets/gtfs.py` reads a route's most common stop pattern per direction, and a stop's main route, from the GTFS zip.
- `assets/render.py` lays out and draws the map with Pillow.
- `assets/__init__.py` holds `generate()` and the blueprint; `python -m assets SKIP [--zip file] [--force]` generates from the command line.
- `assets/generated/` holds the generated maps. It's git-ignored; the rest of `assets/` (code and `bus_icon.png`) is committed.

## Rules

- **Keep each part in its own folder.** Display code stays in `kindle_display/` and map generation in `assets/`. Proxy code stays in `rtd_proxy/`. `main.py` only wires them together and passes `assets` the GTFS downloader; `assets` never imports `rtd_proxy` or `main` (except the CLI, which imports `rtd_proxy` to download).
- **Keep `assets` runnable on the Kindle:** Python 3.9 syntax only, Pillow 9.0 APIs only (no `Image.Resampling`, no `ImageFont.load_default(size)`), and stream `stop_times.txt` rather than loading it. It needs a TrueType font: `$MAP_FONT`, `assets/fonts/*.ttf`, the Kindle's `/usr/java/lib/fonts`, or common Linux paths.
- **Map PNGs** are 8-bit greyscale (mode `L`), drawn at the exact pixel size they're shown at: 1072x1448 for full screen, or the page panel's size. Use greys that are multiples of `0x11`.
- **Write only old-browser-safe JS in `index.html`.** Use `var`, `XMLHttpRequest` and plain DOM methods. Don't use `let`/`const`, arrow functions, `fetch`, template literals, Promises or modules.
- **Avoid needless e-ink repaints.** `show()` skips re-rendering when the predictions haven't changed, and the status text is only written when it changes.
- **Never hardcode hosts or IPs in the page.** Request `/predictions/<STOP_ID>` relative to the page's own origin.
- **Don't add cache-busting query params.** Caching is handled by the `Cache-Control: no-cache` request header.
- **Mind memory and CPU** because of the Kindle target. Avoid adding heavy dependencies or loading more static GTFS than needed.

## Behavior

- **Display stop ID:** read from the URL path (`/kindle_display/12539`) or from `?stop=`. The default is `12539`.
- **Display refresh:** the page polls every 60 seconds.
- **Proxy caching:** the realtime feed is cached for 30 seconds and the static GTFS for 24 hours.
- **Map layout:** not drawn to scale. Opposite-direction stops within 120 m share a row. About every 4th row is labelled (rows 3–6 apart), preferring rows served in both directions, and both ends are always labelled. Labelled stops are evenly spaced down the line, with a tick on its left. The stops in between get tiny ticks on their own direction's side (north-running right, the other left), evenly spaced within their gap. Labels sit left of the southbound bus lane, which is left of the line; the northbound lane is right of it. There's no title.
- **Bus placement** (`busPositions()` in `index.html`): a bus `STOPPED_AT` a stop sits on it; `IN_TRANSIT_TO` sits halfway from the previous stop and `INCOMING_AT` three quarters of the way. Buses whose stop isn't on the map's pattern are skipped.
- **Bus icon:** the source is `assets/bus_icon.png`. `render.bus_icon()` scales it and snaps it to e-ink greys; `render.draw_buses()` draws icons onto a map from the layout. `/assets/bus.png` serves the scaled icon.

## Running and testing

- **Run:** `python main.py` (uses the `PORT` env var, default 8080), then open `http://localhost:8080/kindle_display/12539`. It restarts itself when a Python file changes (Flask's reloader); `RELOAD=0` turns that off, which the Kindle should use to save a process and the once-a-second file checks.
- **Test without the network:** there are no automated tests. Use `main.app.test_client()` and stub `rtd_proxy.fetch_predictions`, `rtd_proxy.fetch_vehicle_positions` and `rtd_proxy.fetch_static_gtfs` so no requests go to RTD. For maps, put a local zip's bytes in `rtd_proxy.gtfs_zip_cache['data']` with a current `timestamp`, or run the CLI with `--zip`.

## Git

- **Commit your own work without being asked.** When a change is finished and tested, commit it on the current branch (committing on `main` is fine here) with a short imperative message saying what changed and why.
- Stage only the files you changed, by name. Never commit `assets/generated/` or stray downloads such as `*.pb` feed samples.
- Don't push unless asked.
