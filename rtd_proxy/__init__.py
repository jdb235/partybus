"""RTD Denver realtime proxy.

Fetches RTD's GTFS-Realtime protobuf feeds and serves them as JSON, with stop
names, headsigns and route short names from the static GTFS:

    /predictions/<stop_id>  -> upcoming arrivals at a stop
    /vehicles/<route_id>    -> live vehicles on a route

Also owns get_static_gtfs_zip(), the daily download of RTD's static GTFS zip,
which main.py passes to the assets package.
"""

import csv
import io
import time
import zipfile

import requests
from flask import Blueprint, jsonify
from google.transit import gtfs_realtime_pb2

TRIP_UPDATE_URL = 'https://open-data.rtd-denver.com/files/gtfs-rt/rtd/TripUpdate.pb'
VEHICLE_POSITION_URL = 'https://open-data.rtd-denver.com/files/gtfs-rt/rtd/VehiclePosition.pb'
# Redirects to /api/download?...; requests follows redirects.
STATIC_GTFS_URL = 'https://www.rtd-denver.com/files/gtfs/google_transit.zip'

RT_TTL = 30          # realtime feeds: seconds
STATIC_TTL = 86400   # static GTFS: once a day

gtfs_zip_cache = {'data': None, 'timestamp': 0}
static_cache = {'data': None, 'timestamp': 0}       # (stops, trips, routes)
rt_cache = {'data': None, 'timestamp': 0}           # {stop_id: [prediction]}
vp_cache = {'data': None, 'timestamp': 0}           # {route_id: [vehicle]}

rtd_proxy = Blueprint('rtd_proxy', __name__)


def _fresh(cache, ttl):
    return cache['data'] is not None and time.time() - cache['timestamp'] < ttl


def _store(cache, data):
    cache['data'] = data
    cache['timestamp'] = time.time()
    return data


def _fetch_feed(url):
    response = requests.get(url, timeout=10)
    response.raise_for_status()
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.ParseFromString(response.content)
    return feed


def get_static_gtfs_zip():
    """RTD's static GTFS zip as bytes, downloaded at most once a day.
    On a failed download the previous zip is returned, if there is one."""
    if _fresh(gtfs_zip_cache, STATIC_TTL):
        return gtfs_zip_cache['data']
    try:
        resp = requests.get(STATIC_GTFS_URL, timeout=30)
        resp.raise_for_status()
    except Exception:
        if gtfs_zip_cache['data'] is not None:
            return gtfs_zip_cache['data']
        raise
    return _store(gtfs_zip_cache, resp.content)


def _csv(zf, name):
    with zf.open(name) as f:
        for row in csv.DictReader(io.TextIOWrapper(f, encoding='utf-8-sig')):
            yield row


def fetch_static_gtfs():
    """(stops, trips, routes) from the static GTFS, cached for a day:
    stop_id -> stop_name, trip_id -> trip_headsign, route_id -> route_short_name.
    Reads only the three small files, never stop_times.txt."""
    if _fresh(static_cache, STATIC_TTL):
        return static_cache['data']
    try:
        with zipfile.ZipFile(io.BytesIO(get_static_gtfs_zip())) as zf:
            stops = {r['stop_id']: r.get('stop_name') or r['stop_id'] for r in _csv(zf, 'stops.txt')}
            trips = {r['trip_id']: r['trip_headsign'].strip() for r in _csv(zf, 'trips.txt')
                     if (r.get('trip_headsign') or '').strip()}
            routes = {r['route_id']: (r.get('route_short_name') or '').strip()
                      for r in _csv(zf, 'routes.txt')}
    except Exception as e:
        print('Error loading static GTFS: {}'.format(e))
        return static_cache['data'] or ({}, {}, {})
    return _store(static_cache, (stops, trips, routes))


def fetch_predictions():
    """{stop_id: [{route_id, trip_id, minutes, arrival_time}]}, sorted by arrival. Cached 30 s."""
    if _fresh(rt_cache, RT_TTL):
        return rt_cache['data']
    try:
        feed = _fetch_feed(TRIP_UPDATE_URL)
    except Exception as e:
        print('Error fetching trip updates: {}'.format(e))
        return rt_cache['data'] or {}

    now = time.time()
    by_stop = {}
    for entity in feed.entity:
        if not entity.HasField('trip_update'):
            continue
        tu = entity.trip_update
        for stu in tu.stop_time_update:
            if not stu.HasField('arrival'):
                continue
            minutes = int((stu.arrival.time - now) / 60)
            if minutes >= 0:
                by_stop.setdefault(stu.stop_id, []).append({
                    'route_id': tu.trip.route_id,
                    'trip_id': tu.trip.trip_id,
                    'minutes': minutes,
                    'arrival_time': stu.arrival.time,
                })
    for preds in by_stop.values():
        preds.sort(key=lambda p: p['arrival_time'])
    return _store(rt_cache, by_stop)


def fetch_vehicle_positions():
    """{route_id: [vehicle]} from the VehiclePosition feed. Cached 30 s.
    Vehicles without a trip or route are left out (they can't be placed on a map)."""
    if _fresh(vp_cache, RT_TTL):
        return vp_cache['data']
    try:
        feed = _fetch_feed(VEHICLE_POSITION_URL)
    except Exception as e:
        print('Error fetching vehicle positions: {}'.format(e))
        return vp_cache['data'] or {}

    status_name = gtfs_realtime_pb2.VehiclePosition.VehicleStopStatus.Name
    by_route = {}
    for entity in feed.entity:
        if not entity.HasField('vehicle'):
            continue
        v = entity.vehicle
        if not v.trip.route_id or not v.trip.trip_id:
            continue
        by_route.setdefault(v.trip.route_id, []).append({
            'vehicle_id': v.vehicle.label or v.vehicle.id or entity.id,
            'trip_id': v.trip.trip_id,
            'direction_id': v.trip.direction_id if v.trip.HasField('direction_id') else None,
            'stop_id': v.stop_id or None,
            'status': status_name(v.current_status) if v.HasField('current_status') else None,
        })
    return _store(vp_cache, by_route)


@rtd_proxy.route('/predictions/<stop_id>')
def predictions(stop_id):
    """The next 10 arrivals at a stop, with the stop's name."""
    stops, trips, routes = fetch_static_gtfs()
    out = []
    for p in fetch_predictions().get(stop_id, [])[:10]:
        route = routes.get(p['route_id']) or p['route_id']
        out.append({
            'route': route,
            'headsign': trips.get(p['trip_id']) or route,
            'minutes': p['minutes'],
        })
    return jsonify({
        'stop_id': stop_id,
        'stop_name': stops.get(stop_id, ''),
        'timestamp': int(time.time()),
        'predictions': out,
    })


@rtd_proxy.route('/vehicles/<route_id>')
def vehicles(route_id):
    """Live vehicles on a route (route_id, case-insensitive): trip, direction,
    and the stop each is at (STOPPED_AT) or heading to (IN_TRANSIT_TO / INCOMING_AT)."""
    want = route_id.lower()
    found = next((v for r, v in fetch_vehicle_positions().items() if r.lower() == want), [])
    return jsonify({
        'route_id': route_id,
        'timestamp': int(time.time()),
        'vehicles': found,
    })
