#!/usr/bin/env python3
"""Serve the files next to this script over HTTP for local development."""

import argparse
import re
from functools import partial
from urllib.parse import urlsplit
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description="Static development server")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--host", default="0.0.0.0")
    args = parser.parse_args()

    folder = Path(__file__).resolve().parent

    class StaticHandler(SimpleHTTPRequestHandler):
        """Serve the same static HTML for numeric stop URLs."""

        def translate_path(self, path):
            route = urlsplit(path).path
            if re.fullmatch(r"/(?:index\.html/)?[0-9]+/?", route):
                return str(folder / "index.html")
            return super().translate_path(path)

    handler = partial(StaticHandler, directory=str(folder))
    with ThreadingHTTPServer((args.host, args.port), handler) as server:
        print(f"Serving {folder} on http://{args.host}:{args.port}")
        print(f"From another device: http://YOUR-COMPUTER-IP:{args.port}")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nServer stopped")


if __name__ == "__main__":
    main()
