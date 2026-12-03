"""Draw a route as a straight vertical line for the Kindle PW3 screen.

North is at the top. About every fourth stop is labelled, preferring stops
served in both directions; labelled stops are evenly spaced down the line,
with a tick on its left and the name further left. The stops in between get
tiny ticks on their own direction's side (northbound right, southbound left),
evenly spaced within their gap. Between the labels and the line is the
southbound bus lane, and right of the line the northbound lane, so bus icons
never cover text. Not to scale.

A northbound and a southbound stop at the same intersection share a row. Every
stop gets a y position in the layout JSON, for placing buses.

Only Pillow 9.0 APIs are used (the version in NiLuJe's Kindle Python package).
"""

import glob
import os

from PIL import Image, ImageDraw, ImageFont

# Kindle Paperwhite 3: 1072x1448 visible, 300 ppi, 16 grey levels. This is the
# default size; render() takes any size (e.g. a panel of the display page) and
# scales the horizontal measurements below with the width.
WIDTH, HEIGHT = 1072, 1448
MARGIN = 24               # left of the labels
RIGHT_GAP = 4             # right of the northbound bus lane: the drawing hugs the right edge
ROWS_TOP = 40             # first and last labelled stop, from the top / bottom
ROWS_BOTTOM_GAP = 80
LINE_W = 8
TICK_LEN = 18              # labelled stops, left of the line
SMALL_TICK_LEN = 8         # other stops, on their direction's side
LANE_GAP = 35             # between a bus lane and the line
LABEL_GAP = 74            # between the labels and the southbound lane
MAX_FONT = 44
MIN_FONT = 12
MATCH_METRES = 120        # stops this close in opposite directions share a row
LABEL_EVERY = 4           # label about every 4th row...
LABEL_WINDOW = (3, 6)     # ...anywhere 3-6 rows on, preferring rows served both ways

BUS_ICON_W = 90         # bus icon size on the map, px
BLACK, GREY, WHITE = 0x00, 0x88, 0xFF   # multiples of 0x11 map cleanly to e-ink greys

_HERE = os.path.dirname(os.path.abspath(__file__))
BUS_ICON_PATH = os.path.join(_HERE, 'bus_icon.png')
_FONT_CANDIDATES = [
    os.path.join(_HERE, 'fonts', '*.ttf'),                      # drop a font here to pin it
    '/usr/java/lib/fonts/*.ttf',                                # Kindle system fonts
    '/usr/share/fonts/google-noto/NotoSans-Regular.ttf',
    '/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf',
    '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
    '/usr/share/fonts/liberation-sans/LiberationSans-Regular.ttf',
    '/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf',
]


def find_font():
    """Path of a TrueType font: $MAP_FONT, else the first candidate found."""
    env = os.environ.get('MAP_FONT')
    if env:
        return env
    for pattern in _FONT_CANDIDATES:
        matches = sorted(glob.glob(pattern))
        if matches:
            return matches[0]
    raise RuntimeError('No TrueType font found; set MAP_FONT to a .ttf file')


class _Fonts:
    def __init__(self, path):
        self.path = path
        self._cache = {}

    def __call__(self, size):
        if size not in self._cache:
            self._cache[size] = ImageFont.truetype(self.path, size)
        return self._cache[size]


def reference_direction(patterns):
    """(direction_id, is_northbound) of the pattern that defines the row order.

    The pattern whose last stop is furthest north of its first stop is used
    and drawn on the right.
    """
    def northing(d):
        stops = patterns[d]['stops']
        return stops[-1]['lat'] - stops[0]['lat'] if stops else 0
    best = max(patterns, key=northing)
    return best, northing(best) >= 0


def compass(stops):
    """'north', 'south', 'east' or 'west': the main heading from first to last stop."""
    if not stops:
        return 'north'
    dlat = stops[-1]['lat'] - stops[0]['lat']
    dlon = (stops[-1]['lon'] - stops[0]['lon']) * 0.77     # cos(40°N)
    if abs(dlon) > abs(dlat):
        return 'east' if dlon > 0 else 'west'
    return 'north' if dlat > 0 else 'south'


def _metres(a, b):
    """Rough distance between two stops (fine at Denver's latitude)."""
    return (((a['lat'] - b['lat']) * 111000) ** 2 + ((a['lon'] - b['lon']) * 85000) ** 2) ** 0.5


def _increasing_subset(pairs):
    """Longest subset of (other_index, ref_index) pairs whose ref_index rises."""
    best = []
    for _, r in pairs:
        prev = max((b for b in best if b and pairs[b[-1]][1] < r), key=len, default=[])
        best.append(prev + [len(best)])
    keep = max(best, key=len, default=[])
    return [pairs[k] for k in keep]


def build_rows(ref_stops, other_stops):
    """Evenly spaced rows for both directions, bottom row first.

    ref_stops are in travel order (row 0 = first stop). other_stops run the
    opposite way, so they are walked in reverse. A stop of the other direction
    within MATCH_METRES of a reference stop shares its row; unmatched stops get
    rows of their own between their matched neighbours.

    Returns a list of rows, each {'ref': index or None, 'other': index or None}.
    """
    other_rev = list(range(len(other_stops) - 1, -1, -1))
    pairs = []
    for oi in other_rev:
        best, best_m = None, MATCH_METRES
        for ri, rs in enumerate(ref_stops):
            m = _metres(other_stops[oi], rs)
            if m <= best_m:
                best, best_m = ri, m
        if best is not None:
            pairs.append((oi, best))
    matched = dict(_increasing_subset(pairs))          # other index -> ref index

    ref_rows = [{'ref': ri, 'other': None} for ri in range(len(ref_stops))]
    keyed = [((float(ri), 0), row) for ri, row in enumerate(ref_rows)]
    pending, last_key = [], -1.0
    for oi in other_rev + [None]:
        if oi is not None and oi not in matched:
            pending.append(oi)
            continue
        next_key = float(matched[oi]) if oi is not None else float(len(ref_stops))
        for n, p in enumerate(pending, 1):              # spread unmatched stops between neighbours
            key = last_key + (next_key - last_key) * n / (len(pending) + 1)
            keyed.append(((key, 1), {'ref': None, 'other': p}))
        pending = []
        if oi is not None:
            ref_rows[matched[oi]]['other'] = oi
            last_key = next_key
    keyed.sort(key=lambda kr: kr[0])
    return [row for _, row in keyed]


def _fit(draw, text, font, max_w):
    if draw.textlength(text, font=font) <= max_w:
        return text
    while text and draw.textlength(text + '…', font=font) > max_w:
        text = text[:-1]
    return text.rstrip() + '…'


def choose_labels(rows):
    """Indexes of the rows to label: both ends, then about every LABEL_EVERY
    rows, taking a row served in both directions when one is within
    LABEL_WINDOW rows (closest to LABEL_EVERY wins)."""
    last = len(rows) - 1
    if last <= 0:
        return list(range(len(rows)))
    both = lambda i: rows[i]['ref'] is not None and rows[i]['other'] is not None
    chosen, c = [0], 0
    while True:
        lo, hi = c + LABEL_WINDOW[0], min(c + LABEL_WINDOW[1], last - LABEL_WINDOW[0])
        if lo > hi:
            break
        window = range(lo, hi + 1)
        shared = [i for i in window if both(i)]
        target = c + LABEL_EVERY
        c = min(shared, key=lambda i: (abs(i - target), i)) if shared else min(target, hi)
        chosen.append(c)
    chosen.append(last)
    return chosen


def bus_icon(width=BUS_ICON_W):
    """The bus icon as a greyscale image with alpha ('LA'), `width` px wide,
    trimmed to its drawn area and snapped to the 16 e-ink greys."""
    src = Image.open(BUS_ICON_PATH).convert('RGBA')
    src = src.crop(src.getchannel('A').getbbox())
    height = max(1, round(src.height * width / src.width))
    src = src.resize((width, height), Image.LANCZOS)
    grey = src.convert('L').point(lambda v: round(v / 17) * 17)
    return Image.merge('LA', (grey, src.getchannel('A')))


def draw_buses(base, layout, buses):
    """A copy of the map with bus icons drawn on it.

    buses: [{'side': 'left'|'right', 'y': float}] — y from interpolating a
    bus's position between the stops in layout['directions'][...]['stops'].
    """
    img = base.convert('L').copy()
    icon = bus_icon(layout['bus_icon_w'])
    grey, alpha = icon.split()
    for bus in buses:
        x = round(layout['lanes'][bus['side']] - icon.width / 2)
        y = round(bus['y'] - icon.height / 2)
        img.paste(grey, (x, y), alpha)
    return img


def render(route, update_time, patterns, width=WIDTH, height=HEIGHT):
    """Return (PIL image, layout dict) for a route, `width` x `height` px.

    route: {'route_id', 'short_name', 'long_name'}
    patterns: from gtfs.route_patterns()
    """
    sx = max(width / WIDTH, 0.55)          # horizontal scale, not below 55%
    margin = round(MARGIN * sx)
    label_gap = round(LABEL_GAP * sx)
    rows_top = round(ROWS_TOP * height / HEIGHT)
    rows_bottom = height - round(ROWS_BOTTOM_GAP * height / HEIGHT)
    ref_dir, ref_north = reference_direction(patterns)
    other_dirs = [d for d in sorted(patterns) if d != ref_dir]
    other_dir = other_dirs[0] if other_dirs else None
    ref_stops = patterns[ref_dir]['stops']
    other_stops = patterns[other_dir]['stops'] if other_dir is not None else []

    rows = build_rows(ref_stops, other_stops)
    labelled = choose_labels(rows)

    # Labelled rows are evenly spaced down the whole line. Row 0 is the
    # reference pattern's first stop: at the bottom if it runs north.
    span = rows_bottom - rows_top
    label_pitch = span / max(len(labelled) - 1, 1)
    if ref_north:
        label_y = [rows_bottom - label_pitch * m for m in range(len(labelled))]
    else:
        label_y = [rows_top + label_pitch * m for m in range(len(labelled))]

    def stop_ys(key):
        """{stop index: y} for one direction. Its stops between two labelled
        rows are spread evenly across that gap."""
        ys = {}
        for m, r in enumerate(labelled):
            if rows[r][key] is not None:
                ys[rows[r][key]] = label_y[m]
            if m + 1 == len(labelled):
                break
            between = [rows[k][key] for k in range(r + 1, labelled[m + 1]) if rows[k][key] is not None]
            for j, i in enumerate(between, 1):
                ys[i] = label_y[m] + (label_y[m + 1] - label_y[m]) * j / (len(between) + 1)
        return ys

    def row_name(row):
        if row['ref'] is not None:
            return ref_stops[row['ref']]['name']
        return other_stops[row['other']]['name']

    # Horizontal layout, against the right edge: [labels][gap][S lane][gap][line][gap][N lane]
    img = Image.new('L', (width, height), WHITE)
    draw = ImageDraw.Draw(img)
    icon = bus_icon(round(BUS_ICON_W * sx))
    icon_w = icon.width
    right_part = label_gap + icon_w + LANE_GAP + LINE_W + LANE_GAP + icon_w
    max_label_w = width - margin - RIGHT_GAP - right_part

    # Font: as big as the row spacing allows, but small enough that the
    # longest name fits the label column.
    fonts = _Fonts(find_font())
    raw_names = [row_name(rows[r]) for r in labelled]
    widest_at_100 = max(draw.textlength(n, font=fonts(100)) for n in raw_names)
    size = min(MAX_FONT, int(label_pitch * 0.7), int(100 * max_label_w / widest_at_100))
    font = fonts(max(MIN_FONT, size))

    names = [_fit(draw, n, font, max_label_w) for n in raw_names]
    label_w = max(draw.textlength(n, font=font) for n in names)
    left = width - RIGHT_GAP - right_part - label_w
    label_right = left + label_w
    lane_s = label_right + label_gap + icon_w / 2
    line_x = round(label_right + label_gap + icon_w + LANE_GAP + LINE_W / 2)
    lane_n = line_x + LINE_W / 2 + LANE_GAP + icon_w / 2
    x_left_edge = line_x - LINE_W // 2
    x_right_edge = line_x + LINE_W // 2

    draw.line([(line_x, rows_top), (line_x, rows_bottom)], fill=BLACK, width=LINE_W)
    for y, name in zip(label_y, names):
        draw.line([(x_left_edge, y), (x_left_edge - TICK_LEN, y)], fill=BLACK, width=4)
        draw.text((label_right, y), name, font=font, fill=BLACK, anchor='rm')
    draw.text((width - RIGHT_GAP, height - 8), 'Schedule data ' + update_time,
              font=fonts(max(MIN_FONT, round(18 * sx))), fill=GREY, anchor='rd')

    layout = {
        'route_id': route['route_id'],
        'short_name': route['short_name'],
        'long_name': route['long_name'],
        'gtfs_update': update_time,
        'width': width, 'height': height,
        'line_x': line_x, 'line_top': rows_top, 'line_bottom': rows_bottom,
        'lanes': {'left': round(lane_s, 1), 'right': round(lane_n, 1)},   # x centre of each bus lane
        'bus_icon_w': icon.width, 'bus_icon_h': icon.height,
        'labels': [{'name': n, 'y': round(y, 1)} for y, n in zip(label_y, names)],
        'directions': [],
    }

    labelled_set = set(labelled)
    for direction, key, north in ((ref_dir, 'ref', ref_north), (other_dir, 'other', not ref_north)):
        if direction is None:
            continue
        pat = patterns[direction]
        ys = stop_ys(key)
        on_label = {rows[r][key] for r in labelled_set if rows[r][key] is not None}
        # Tiny ticks for the unlabelled stops, on this direction's side.
        for i, y in ys.items():
            if i in on_label:
                continue
            if north:
                draw.line([(x_right_edge, y), (x_right_edge + SMALL_TICK_LEN, y)], fill=BLACK, width=2)
            else:
                draw.line([(x_left_edge, y), (x_left_edge - SMALL_TICK_LEN, y)], fill=BLACK, width=2)
        layout['directions'].append({
            'direction_id': direction,
            'lane': 'right' if north else 'left',
            'compass': compass(pat['stops']),
            'headsign': pat['headsign'],
            'shape_id': pat['shape_id'],
            'trip_id': pat['trip_id'],
            # In travel order, every stop with its y on the map.
            'stops': [{'stop_id': st['stop_id'], 'name': st['name'], 'dist_m': st['dist_m'],
                       'y': round(ys[i], 1), 'labelled': i in on_label}
                      for i, st in enumerate(pat['stops'])],
        })

    return img, layout
