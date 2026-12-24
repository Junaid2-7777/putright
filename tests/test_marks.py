"""The red and blue marks. They compare the figures of two texts, and no model is asked."""
import json
import shutil

import pytest
from test_page_texts import read

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")


def marked(before, after, lines=""):
    """What is struck in the old answer, and what is new in the correction."""
    words = "box.querySelectorAll('{}').map(n => n.textContent)"
    then = f"(() => {{ const out = []; let box = struck({json.dumps(before)}, {json.dumps(after)}, {json.dumps(lines)}); out.push({words.format('del')}, box.textContent); box = written({json.dumps(after)}, {json.dumps(before)}); out.push({words.format('ins')}, box.textContent); return out }})()"
    struck, old, new, now = read("missing.html", {}, then)["value"]
    assert old == before and now == after, "a mark may never change a word"
    return struck, new


@pytest.mark.parametrize("before, after, lines, struck, new", [
    ("From March 1, 2025, you can pull 40 images per hour.", "Your pull rate limit is 200 pulls per 6 hours.", "Pull rate limit per 6 hours: 200.", ["From March 1, 2025,", "40 images per hour"], ["200 pulls per 6 hours"]),
    ("You can pull 10 images per hour.", "You can pull 100 images per 6 hours per IPv4 address or IPv6 /64 subnet, on a 6-hour basis.", "100 per IPv4 address or IPv6 /64 subnet", ["10 images per hour"], ["100 images per 6 hours", "6-hour"]),
    ("Docker Pro includes 100 pulls per hour.", "Docker Pro includes 100 pulls per day.", "", ["100 pulls per hour"], ["100 pulls per day"]),
    ("Docker Hub answers with a 429 response code.", "Docker Hub answers with a 429 response code.", "429", [], []),
    ("It has 25K pulls and 5 GB of storage.", "It has 25,000 pulls and 5 GB of storage.", "", [], []),
    ("Pulls are limited.", "Pulls are unlimited.", "", [], ["unlimited"]),
])  # fmt: skip
def test_only_what_changed_is_marked(before, after, lines, struck, new):
    assert marked(before, after, lines) == (struck, new)
