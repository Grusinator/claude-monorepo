"""Page scripts must run after app.js (deferred in base.html).

app.js defines mrKortvisning and mrPosition. A plain <script> in a page runs before a deferred
one, so the map page broke when kort.js was not deferred.
"""

import re
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parents[1] / "src" / "markregister" / "web" / "templates"


def test_every_script_tag_is_deferred():
    plain = [
        f"{t.name}: {tag}"
        for t in TEMPLATES.glob("*.html")
        for tag in re.findall(r"<script\b[^>]*>", t.read_text(encoding="utf-8"))
        if "defer" not in tag and 'type="application/json"' not in tag
    ]
    assert plain == []
