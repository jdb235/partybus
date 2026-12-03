"""E-ink departure board page (Kindle).
    /kindle_display/          -> default stop (set in index.html)
    /kindle_display/<stop_id> -> that stop
    The page also shows the stop's route map with live buses (from assets/
    and /vehicles); ?route= picks a different route.
"""

from pathlib import Path

from flask import Blueprint, send_from_directory

HERE = Path(__file__).resolve().parent

kindle_display = Blueprint('kindle_display', __name__, url_prefix='/kindle_display')


@kindle_display.route('/', strict_slashes=False)
@kindle_display.route('/<int:stop_id>', strict_slashes=False)
def page(stop_id=None):
    # The page reads the stop ID from its own URL, so we only serve the file.
    return send_from_directory(HERE, 'index.html')
