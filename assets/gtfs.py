"""Read one route's stop patterns out of RTD's static GTFS zip.

Written for the Kindle: Python 3.9, little RAM, slow CPU. The two big files
stop_times.txt (~43 MB) is streamed line by line and only the rows for the
chosen trips are parsed.
"""

import collections
import csv
import io
import re


def _rows(zf, name):
    """Yield dict rows of a small GTFS file."""
    with zf.open(name) as f:
        for row in csv.DictReader(io.TextIOWrapper(f, encoding='utf-8-sig')):
            yield row


def _rows_with_first_column(zf, name, keys):
    """Yield dict rows of a big GTFS file whose first column is one of `keys`.

    Lines are prefiltered with a plain string test before CSV parsing, which is
    much faster than parsing all ~800k rows on the Kindle.
    """
    with zf.open(name) as f:
        text = io.TextIOWrapper(f, encoding='utf-8-sig')
        header = next(csv.reader([text.readline()]))
        prefixes = tuple(k + ',' for k in keys)
        for line in text:
            if line.startswith(prefixes):
                yield dict(zip(header, next(csv.reader([line]))))


def feed_update_time(zf):
    """A sortable string naming this GTFS publication.

    RTD's feed_version ends in its publish time ('...-20261201-160656'); use
    that, else feed_start_date, else 'unknown'.
    """
    try:
        info = next(_rows(zf, 'feed_info.txt'))
    except (KeyError, StopIteration):
        return 'unknown'
    m = re.search(r'(\d{8}-\d{6})$', info.get('feed_version', ''))
    if m:
        return m.group(1)
    return info.get('feed_start_date') or 'unknown'


def find_route(zf, route):
    """Look up a route by route_id or short name (case-insensitive)."""
    want = route.strip().lower()
    for row in _rows(zf, 'routes.txt'):
        if want in (row['route_id'].lower(), (row.get('route_short_name') or '').lower()):
            return {
                'route_id': row['route_id'],
                'short_name': row.get('route_short_name') or row['route_id'],
                'long_name': row.get('route_long_name') or '',
            }
    return None


def route_patterns(zf, route_id):
    """The most common stop pattern of each direction of a route.

    Returns {direction_id: {'headsign', 'shape_id', 'trip_id', 'stops': [...]}}
    where each stop is {'stop_id', 'name', 'lat', 'lon', 'dist_m'} in travel order.
    dist_m is shape_dist_traveled (meters along the route shape).
    """
    by_dir = collections.defaultdict(list)
    for row in _rows(zf, 'trips.txt'):
        if row['route_id'] == route_id:
            by_dir[row.get('direction_id') or '0'].append(row)

    chosen = {}
    for direction, trips in by_dir.items():
        shape_id = collections.Counter(t['shape_id'] for t in trips).most_common(1)[0][0]
        trip = next(t for t in trips if t['shape_id'] == shape_id)
        chosen[direction] = {
            'headsign': (trip.get('trip_headsign') or '').strip(),
            'shape_id': shape_id,
            'trip_id': trip['trip_id'],
            'stops': [],
        }

    trip_dir = {p['trip_id']: d for d, p in chosen.items()}
    stop_rows = collections.defaultdict(list)
    for row in _rows_with_first_column(zf, 'stop_times.txt', trip_dir):
        stop_rows[trip_dir[row['trip_id']]].append(row)

    wanted = {r['stop_id'] for rows in stop_rows.values() for r in rows}
    stops = {}
    for row in _rows(zf, 'stops.txt'):
        if row['stop_id'] in wanted:
            stops[row['stop_id']] = row

    for direction, rows in stop_rows.items():
        rows.sort(key=lambda r: int(r['stop_sequence']))
        for r in rows:
            s = stops.get(r['stop_id'], {})
            chosen[direction]['stops'].append({
                'stop_id': r['stop_id'],
                'name': s.get('stop_name') or r['stop_id'],
                'lat': float(s.get('stop_lat') or 0),
                'lon': float(s.get('stop_lon') or 0),
                'dist_m': float(r.get('shape_dist_traveled') or 0),
            })
    return chosen



def main_route_for_stop(zf, stop_id):
    """route_id with the most scheduled trips at `stop_id`, or None.

    Streams stop_times.txt and only parses lines containing ',<stop_id>,'.
    """
    needle = ',' + stop_id + ','
    trip_ids = set()
    with zf.open('stop_times.txt') as f:
        text = io.TextIOWrapper(f, encoding='utf-8-sig')
        header = next(csv.reader([text.readline()]))
        trip_col, stop_col = header.index('trip_id'), header.index('stop_id')
        for line in text:
            if needle in line:
                row = next(csv.reader([line]))
                if row[stop_col] == stop_id:
                    trip_ids.add(row[trip_col])
    counts = collections.Counter(
        r['route_id'] for r in _rows(zf, 'trips.txt') if r['trip_id'] in trip_ids)
    return counts.most_common(1)[0][0] if counts else None
