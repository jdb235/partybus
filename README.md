# Partybus: RTD departure board for a Kindle

An e-ink departure board for RTD Denver stops, made for a jailbroken Kindle Paperwhite 3. The left half of the screen lists the next arrivals at a stop. The right half is a map of the stop's route with live bus positions.

A small Flask server does the work the Kindle's old browser can't: it reads RTD's GTFS-Realtime protobuf feeds, adds names from the static GTFS, and draws the route maps. The goal is to run both the server and the browser on the Kindle itself.

## Running

```bash
pip install -r requirements.txt
python main.py
```

Then open `http://localhost:8080/kindle_display/12539` (or any RTD stop ID). The server listens on port 8080; set `PORT` to change it. It restarts itself when a Python file changes. On the Kindle, run it with `RELOAD=0` to save memory and CPU.

The map needs a TrueType font. It looks at `$MAP_FONT`, `assets/fonts/*.ttf`, the Kindle's `/usr/java/lib/fonts`, and common Linux font paths.

## Display options

- `/kindle_display/<stop_id>` or `/kindle_display/?stop=<stop_id>` picks the stop. The default is `12539`.
- `?route=<route>` shows a different route on the map. By default it's the route with the most scheduled trips at the stop.

The stop you're viewing is circled on the map.

The page refreshes every 60 seconds and only repaints what changed, to avoid e-ink flashing.

## Layout

| Path | What it is |
|---|---|
| `main.py` | Starts the web server and registers the three parts below |
| `rtd_proxy/` | Fetches RTD's realtime feeds and the daily static GTFS, and serves JSON |
| `kindle_display/` | The departure board page (`index.html`; plain old-browser-safe JS) |
| `assets/` | Generates route map PNGs and their stop layouts with Pillow |

## Endpoints

| Endpoint | Description |
|---|---|
| `GET /kindle_display/<stop_id>` | The departure board page |
| `GET /predictions/<stop_id>` | The next 10 arrivals at a stop: route, headsign, minutes |
| `GET /vehicles/<route_id>` | Live buses on a route: trip, direction, stop and status |
| `GET /assets/stop/<stop_id>.json?w=&h=[&route=]` | The map layout for a stop's route at a given size (the map is generated if needed) |
| `GET /assets/file/<name>` | A generated map PNG or layout JSON |
| `GET /assets/<route>.png` / `.json` | Full-screen (1072x1448) map and layout |
| `GET /assets/bus.png?w=` | The bus icon at a given width |

Generated maps are saved in `assets/generated/`, named after the route and the GTFS publication they came from, so a new schedule makes a new map.

To build maps ahead of time:

```bash
python -m assets SKIP 208               # downloads RTD's GTFS
python -m assets SKIP --zip gtfs.zip    # uses a local copy
```

## Data sources

- Realtime: `https://open-data.rtd-denver.com/files/gtfs-rt/rtd/TripUpdate.pb` and `VehiclePosition.pb`, cached for 30 seconds.
- Static GTFS: `https://www.rtd-denver.com/files/gtfs/google_transit.zip`, downloaded at most once a day.
