#!/usr/bin/env python3
"""Start the web server: the RTD proxy, the Kindle display page and the map assets.

    python main.py    (PORT env var, default 8080)
"""

import os

from flask import Flask, redirect

from assets import create_blueprint as create_assets_blueprint
from kindle_display import kindle_display
from rtd_proxy import get_static_gtfs_zip, rtd_proxy

app = Flask(__name__)
app.register_blueprint(rtd_proxy)                                     # /predictions, /vehicles
app.register_blueprint(kindle_display)                                # /kindle_display
app.register_blueprint(create_assets_blueprint(get_static_gtfs_zip))  # /assets


@app.route('/')
def index():
    return redirect('/kindle_display/')


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=int(os.environ.get('PORT', 8080)))
