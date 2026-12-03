"""Generate route map assets from the command line.

    python -m assets SKIP 208            # download RTD's GTFS and build
    python -m assets SKIP --zip gtfs.zip # use a local google_transit.zip
    python -m assets SKIP --force        # rebuild even if the asset exists
"""

import argparse
import sys
import time

from . import OUTPUT_DIR, generate


def main():
    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    parser.add_argument('routes', nargs='+', help='route_id or short name, e.g. SKIP')
    parser.add_argument('--zip', help='local GTFS zip instead of downloading')
    parser.add_argument('--out', default=str(OUTPUT_DIR), help='output folder')
    parser.add_argument('--force', action='store_true')
    args = parser.parse_args()

    if args.zip:
        with open(args.zip, 'rb') as f:
            zip_bytes = f.read()
    else:
        from rtd_proxy import get_static_gtfs_zip
        zip_bytes = get_static_gtfs_zip()

    status = 0
    for route in args.routes:
        t = time.time()
        paths = generate(zip_bytes, route, args.out, force=args.force)
        if paths is None:
            print('{}: unknown route'.format(route), file=sys.stderr)
            status = 1
        else:
            print('{}: {} ({:.1f}s)'.format(route, paths['png'], time.time() - t))
    return status


if __name__ == '__main__':
    sys.exit(main())
