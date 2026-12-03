"""Route map assets for the Kindle display (code here, generated files in generated/).

Generates a PNG of a route (a straight line with stop names on its left)
plus a JSON sidecar with every stop's pixel position and the x of each
direction's bus lane, for drawing bus icons on top. Files are named after the
route, the GTFS publication they were built from, and the size when it isn't
the full Kindle screen:

    assets/generated/SKIP_20261201-160656.png             (1072x1448)
    assets/generated/SKIP_20261201-160656_486x1388.png    (a display-page panel)
    assets/generated/SKIP_20261201-160656_486x1388.json

A new schedule from RTD gives a new name, so an outdated map is never reused;
older files for the same route and size are deleted when the new one is made.

Kept separate from the proxy: main.py passes in rtd_proxy's GTFS zip downloader.

    /assets/stop/<stop_id>.json?w=&h=[&route=]
                              -> layout of the stop's main route (or `route`) at
                                 w x h px, generating the map if needed
    /assets/file/<name>   -> a generated PNG or JSON, by name
    /assets/<route>.png   -> full-screen map image
    /assets/<route>.json  -> its layout
    /assets/bus.png?w=    -> bus icon, w px wide (from assets/bus_icon.png)
"""

import glob
import io
import json
import os
import re
import threading
import zipfile
from pathlib import Path

from flask import Blueprint, abort, request, send_file, send_from_directory

from . import gtfs, render

# Generated maps live next to this code, in assets/generated/ (git-ignored).
OUTPUT_DIR = Path(os.environ.get('ASSETS_OUTPUT_DIR') or
                  Path(__file__).resolve().parent / 'generated')
MIN_SIZE, MAX_SIZE = 240, 2400

_lock = threading.Lock()
_stop_routes = {}     # (gtfs update time, stop_id) -> route_id or None


def _safe(short_name):
    return re.sub(r'[^A-Za-z0-9-]+', '-', short_name).strip('-') or 'route'


def _size_suffix(width, height):
    return '' if (width, height) == (render.WIDTH, render.HEIGHT) else '_{}x{}'.format(width, height)


def asset_name(short_name, update_time, width=render.WIDTH, height=render.HEIGHT):
    return '{}_{}{}'.format(_safe(short_name), update_time, _size_suffix(width, height))


def _remove_outdated(assets_dir, keep_base, short_name, width, height):
    """Delete this route's assets at this size from older GTFS publications."""
    pattern = re.compile(r'^{}_[0-9]{{8}}(-[0-9]{{6}})?{}\.(png|json)$'.format(
        re.escape(_safe(short_name)), re.escape(_size_suffix(width, height))))
    for path in glob.glob(str(Path(assets_dir) / (_safe(short_name) + '_*'))):
        name = os.path.basename(path)
        if pattern.match(name) and not name.startswith(keep_base + '.'):
            try:
                os.remove(path)
            except OSError:
                pass


def generate(zip_bytes, route, assets_dir=OUTPUT_DIR, force=False,
             width=render.WIDTH, height=render.HEIGHT):
    """Make sure the map for `route` at width x height exists for this GTFS zip.

    Returns {'png': Path, 'json': Path}, or None if the route is unknown.
    An existing asset is reused unless force is true.
    """
    assets_dir = Path(assets_dir)
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        info = gtfs.find_route(zf, route)
        if info is None:
            return None
        update_time = gtfs.feed_update_time(zf)
        base = asset_name(info['short_name'], update_time, width, height)
        paths = {'png': assets_dir / (base + '.png'), 'json': assets_dir / (base + '.json')}
        if not force and paths['png'].exists() and paths['json'].exists():
            return paths

        patterns = gtfs.route_patterns(zf, info['route_id'])
        if not patterns:
            return None

    image, layout = render.render(info, update_time, patterns, width, height)
    layout['image'] = paths['png'].name

    # Write to temp files and rename, so a reader never sees half a file.
    assets_dir.mkdir(parents=True, exist_ok=True)
    tmp_png = paths['png'].with_suffix('.png.tmp')
    tmp_json = paths['json'].with_suffix('.json.tmp')
    image.save(tmp_png, format='PNG', optimize=True)
    with open(tmp_json, 'w') as f:
        json.dump(layout, f, indent=1)
    os.replace(tmp_png, paths['png'])
    os.replace(tmp_json, paths['json'])
    _remove_outdated(assets_dir, base, info['short_name'], width, height)
    return paths


def route_for_stop(zip_bytes, stop_id):
    """The route with the most scheduled trips at stop_id (cached per GTFS publication)."""
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        key = (gtfs.feed_update_time(zf), stop_id)
        if key not in _stop_routes:
            _stop_routes[key] = gtfs.main_route_for_stop(zf, stop_id)
    return _stop_routes[key]


def _int_arg(name, default, low, high):
    value = request.args.get(name, '')
    return max(low, min(high, int(value))) if value.isdigit() else default


def create_blueprint(get_gtfs_zip):
    """Flask blueprint serving map assets. get_gtfs_zip() returns the GTFS zip bytes."""
    bp = Blueprint('assets', __name__, url_prefix='/assets')

    def zip_or_503():
        try:
            return get_gtfs_zip()
        except Exception:
            abort(503, 'Static GTFS unavailable')

    def current(route, width=render.WIDTH, height=render.HEIGHT):
        zip_bytes = zip_or_503()
        with _lock:   # one generation at a time; it is CPU-heavy on the Kindle
            paths = generate(zip_bytes, route, width=width, height=height)
        if paths is None:
            abort(404, 'Unknown route')
        return paths

    @bp.route('/stop/<stop_id>.json')
    def for_stop(stop_id):
        width = _int_arg('w', render.WIDTH, MIN_SIZE, MAX_SIZE)
        height = _int_arg('h', render.HEIGHT, MIN_SIZE, MAX_SIZE)
        route = request.args.get('route')
        if not route:
            zip_bytes = zip_or_503()
            with _lock:
                route = route_for_stop(zip_bytes, stop_id)
            if route is None:
                abort(404, 'No route serves this stop')
        return send_file(current(route, width, height)['json'], mimetype='application/json')

    @bp.route('/file/<name>')
    def file(name):
        if not re.match(r'^[A-Za-z0-9_-]+\.(png|json)$', name):
            abort(404)
        # A name changes with every GTFS publication, so its content never does.
        return send_from_directory(OUTPUT_DIR, name, max_age=86400)

    @bp.route('/<route>.png')
    def png(route):
        return send_file(current(route)['png'], mimetype='image/png')

    @bp.route('/<route>.json')
    def layout(route):
        return send_file(current(route)['json'], mimetype='application/json')

    @bp.route('/bus.png')
    def bus():
        # The bus icon in e-ink greys with transparency, w px wide.
        buf = io.BytesIO()
        render.bus_icon(_int_arg('w', render.BUS_ICON_W, 8, 400)).save(buf, format='PNG')
        buf.seek(0)
        return send_file(buf, mimetype='image/png', max_age=86400)

    return bp
