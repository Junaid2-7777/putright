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
    # 5 GB of storage are not five repositories
    ("Pro is limited to 5 private repositories.", "Private repositories are unlimited. Only their storage is capped, at 5 GB.", "Private repositories: Unlimited. Private repository storage: Up to 5 GB.", ["5"], ["unlimited", "5 GB"]),
    # No figure stands in the second sentence, and nothing of it holds any more
    ("From March 1, 2025, Pro includes 25,000 pulls per month. Anything above that is charged at an on-demand rate.", "Pro has unlimited pulls with fair use.", "Pro users have unlimited pulls with fair use.", ["From March 1, 2025,", "25,000 pulls per month", "Anything above that is charged at an on-demand rate."], ["unlimited"]),
    # The limit is the same. Only its day is another one
    ("Yes. From March 1, 2025, you can pull 10 images per hour without signing in.", "Yes. From April 1, 2025, users without an account can pull 10 images per hour.", "Unauthenticated users: 10 pulls/hour", ["From March 1, 2025,"], ["April 1, 2025"]),
    # The new answer does not repeat it, and it is still true
    ("From April 1, 2025, Pro has unlimited pulls, so there is no on-demand charge for exceeding an included amount.", "Pro has unlimited pulls, subject to fair use.", "Pro users benefit from an unlimited pull rate.", ["From April 1, 2025,"], []),
    # A denial of the same words is no support for them
    ("Pulls above the included amount are charged at an on-demand rate.", "Pulls are included, and there is no on-demand charge above any amount.", "", [], []),
    ("Pulls above the included amount are charged at an on-demand rate.", "There is no charge for pulls above any included amount at an on-demand rate.", "Pulls have fair use.", ["Pulls above the included amount are charged at an on-demand rate."], []),
    # Its words stand on the page, each in another sentence, and the new answer denies them before it says "not". Of visitor-23 in the recording
    ("From March 1, 2025, pulls above the included amount are charged at an on-demand rate.",
     "An authenticated Docker Pro user has an unlimited pull rate, so going over an included pull amount does not incur an on-demand pull charge. Excessive data transfer or pull rates can still lead to throttling or additional charges under fair use.",
     "Docker Pro, Team, and Business users benefit from an unlimited pull rate. To ensure fair resource usage, we reserve the right to apply additional charges to accounts exhibiting excessive data and storage consumption.",
     ["From March 1, 2025, pulls above the included amount are charged at an on-demand rate."], ["unlimited"]),
    # What the page still says stays, although the same sentence goes on to deny something else
    ("Anonymous pulls are counted by address.", "You get 100 pulls per 6 hours.", "Anonymous pulls are counted by address and not by account.", [], ["100 pulls per 6 hours"]),
    ("Images can be pulled from public repositories.", "You get 100 pulls per 6 hours.", "Images can be pulled from public repositories without signing in.", [], ["100 pulls per 6 hours"]),
    ("Downloads are charged by the gigabyte.", "Downloads are free.", "Downloads by the gigabyte are never charged.", ["Downloads are charged by the gigabyte."], []),
    # One sentence of the old answer may be three on the page
    ("Pro includes vulnerability analysis, local scanning and priority support.", "You get 100 pulls per 6 hours.", "Vulnerability analysis is included. Local scanning is included. Priority support is included.", [], ["100 pulls per 6 hours"]),
    # The cells of one row belong together
    ("Team pays for 10 seats. Vulnerability analysis comes with local scanning for the whole team.", "Team pays for 5 seats.", "Plan: Team. Vulnerability analysis: Included. Local scanning: Yes.", ["10"], ["5"]),
])  # fmt: skip
def test_only_what_changed_is_marked(before, after, lines, struck, new):
    assert marked(before, after, lines) == (struck, new)
