"""How a page is cut into statements: what a person reads there, and what stands above it that it depends on."""
import contextlib
import random
import time

import pytest

from putright.pages import Unreadable, _cut, markdown

FREE, PRO = "Prices: The Free plan allows 10 pulls.", "Prices: The Pro plan allows 100 pulls."
ROWS = ["Prices: Plan: Free. Pulls per hour: 10.", "Prices: Plan: Pro. Pulls per hour: 100."]


def cut(page: str, folder) -> list[str]:
    return [f"{s.under}: {s.text}" if s.under else s.text for s in _cut(page, folder)]


@pytest.mark.parametrize(
    ("page", "said"),
    [
        ("<!-- The Free plan allows 5 pulls. -->\nThe Free plan allows 10 pulls.\n", [FREE]),
        ("The Free plan allows ~~5~~ 10 pulls.\n", [FREE]),
        ("The Free plan allows <del>5</del> 10 pulls.\n", [FREE]),
        ("1) The Free plan allows 10 pulls.\n2) The Pro plan allows 100 pulls.\n", [FREE, PRO]),
        ("+ The Free plan allows 10 pulls.\n+ The Pro plan allows 100 pulls.\n", [FREE, PRO]),
        ("```docker pull x```\n\nThe Free plan allows 10 pulls.\n\nThe Pro plan allows 100 pulls.\n", ["Prices: docker pull x", FREE, PRO]),
        ("Plan | Pulls per hour\n---|---\nFree | 10\nPro | 100\n", ROWS),
        ("| Plan | Pulls per hour |\n|---|---|---|\n| Free | 10 |\n| Pro | 100 |\n", ROWS),  # one dash cell too many: a slip that people read past
        ("| Plan | Pulls per hour |\n|---|---|\n| Free | 10 |\n| | |\n| Pro | 100 |\n", ROWS),
        ("| Setting | Pulls |\n|---|---|\n| a\\|b | 10 |\n", ["Prices: Setting: a|b. Pulls: 10."]),
        ("|  | Pulls |\n|---|---|\n| Free | 10 |\n", ["Prices: Free. Pulls: 10."]),
        ("| Plan | Unit | Pulls |\n|---|---|---|\n| Free | hour | 10 |\n| | day | 90 |\n", ["Prices: Plan: Free. Unit: hour. Pulls: 10.", "Prices: Plan: Free. Unit: day. Pulls: 90."]),
        ("Log in like this today:\n\n    # log in first\n    docker login\n", ["Prices: Log in like this today:", "Prices: # log in first docker login"]),
        ("<table>\n<tr><th>Plan</th><th>Pulls per hour</th></tr>\n\n<tr><td>Free</td><td>10</td></tr>\n<tr><td>Pro</td><td>100</td></tr>\n</table>\n", ROWS),
    ],
)
def test_markdown_is_read_as_people_read_it(page, said, tmp_path):
    assert cut("# Prices\n\n" + page, tmp_path) == said


def test_a_statement_remembers_that_it_was_a_row(tmp_path):
    """ "Plan: Free. Pulls per hour: 10." stands on no page in these words, so a letter that quotes it says where it is from."""
    page = "# Prices\n\nThe Free plan allows 10 pulls.\n\n| Plan | Pulls | Pro $9/mo |\n|---|---|---|\n| Free | 10 | 20 |\n\n- Free: 10 builds\n"
    assert [(s.text, s.row) for s in _cut(page, tmp_path)] == [("The Free plan allows 10 pulls.", False), ("Pro: $9/mo", True), ("Plan: Free. Pulls: 10. Pro: 20.", True), ("Free: 10 builds", False)]
    assert [s.line() for s in _cut(page, tmp_path)][:2] == [{"page": "Prices", "under": "Prices", "text": "The Free plan allows 10 pulls."}, {"page": "Prices", "under": "Prices", "text": "Pro: $9/mo", "row": True}]
    (row,) = [s for s in _cut(markdown("<main><h1>Prices</h1><table><tr><th>Plan</th><th>Pulls</th></tr><tr><td>Free</td><td>10</td></tr></table></main>"), tmp_path) if s.row]
    assert row.text == "Plan: Free. Pulls: 10."


def test_underlined_headings_are_headings(tmp_path):
    page = "Limits\n======\n\nEvery account has limits.\n\nFree plan\n---------\n\nYou can make 10 pulls.\n"
    assert cut(page, tmp_path) == ["Limits: Every account has limits.", "Free plan: You can make 10 pulls."]


@pytest.mark.parametrize(
    "page",
    [
        "# Limits\n\n## Free plan\n\n### Pulls\n\nYou can make 10 per hour.\n\n## Pro plan\n\n### Pulls\n\nYou can make 100 per hour.\n",
        "# Limits\n\n- Free plan\n  - 10 pulls per hour\n- Pro plan\n  - 100 pulls per hour\n",
        "# Limits\n\n- The Free plan includes:\n  - 10 pulls per hour\n- The Pro plan includes:\n  - 100 pulls per hour\n",
        "# Limits\n\n- Free plan\n\n  You can make 10 per hour.\n\n- Pro plan\n\n  You can make 100 per hour.\n",
        "# Limits\n\n- Free plan\n\n  | What | Limit |\n  |---|---|\n  | Pulls | 10 |\n\n- Pro plan\n\n  | What | Limit |\n  |---|---|\n  | Pulls | 100 |\n",
        "# Limits\n\n## Pulls\n\n{{< tabs >}}\n{{< tab name=\"Free plan\" >}}\n\nYou can make 10 per hour.\n\n{{< /tab >}}\n{{< tab name=\"Pro plan\" >}}\n\nYou can make 100 per hour.\n\n{{< /tab >}}\n{{< /tabs >}}\n",
        markdown("<main><h1>Limits</h1><ul><li>Free plan<ul><li>10 pulls per hour</li></ul></li><li>Pro plan<ul><li>100 pulls per hour</li></ul></li></ul></main>"),
        markdown("<main><h1>Limits</h1><dl><dt>Free plan</dt><dd>10 pulls per hour</dd><dt>Pro plan</dt><dd>100 pulls per hour</dd></dl></main>"),
    ],
)
def test_the_same_words_under_two_plans_stay_apart(page, tmp_path):
    """The Pro limit drops to that of Free. Without its plan the line would look as if it had always been there."""
    before, after = cut(page, tmp_path), cut(page.replace("100", "10"), tmp_path)
    assert len(set(after)) == len(after) == len(before)
    assert any("Pro plan" in line and "100" in line for line in before) and any("Pro plan" in line and "10" in line for line in set(after) - set(before))


def test_a_heading_stands_under_the_headings_above_it(tmp_path):
    page = "# Limits\n\nThey hold for all.\n\n## Free {#free}\n\nIt is free today.\n\n### Pulls\n\nYou get 10 pulls.\n\n## Pro\n\nYou get more pulls.\n"
    assert cut(page, tmp_path) == ["Limits: They hold for all.", "Free: It is free today.", "Free / Pulls: You get 10 pulls.", "Pro: You get more pulls."]


HTML = "<html><body><nav><p>All of our many products</p></nav><main><h1>Prices</h1>{}</main></body></html>"
HEAD = "<tr><th>Plan</th><th>Pulls per hour</th></tr>"


@pytest.mark.parametrize(
    ("page", "said"),
    [
        (f"<table>{HEAD}<tr><td>Free</td><td>10<sup>1</sup></td></tr><tr><td>Pro</td><td>100<sup><a href='#n'>2</a></sup></td></tr></table>", ROWS),
        (f"<table>{HEAD}<tr><td>Free</td><td><p>10</p><p>5 per user</p></td></tr></table>", ["Prices: Plan: Free. Pulls per hour: 10; 5 per user."]),
        (f"<table>{HEAD}<tr><td>Free</td><td><ul><li>10 pulls</li><li>5 builds</li></ul></td></tr></table>", ["Prices: Plan: Free. Pulls per hour: 10 pulls; 5 builds."]),
        ("<table><tr><th>Plan</th><th>Per</th><th>Pulls</th></tr><tr><td rowspan=2>Free</td><td>hour</td><td>10</td></tr><tr><td>day</td><td>90</td></tr></table>",
         ["Prices: Plan: Free. Per: hour. Pulls: 10.", "Prices: Plan: Free. Per: day. Pulls: 90."]),
        ("<table><thead><tr><th rowspan=2>Plan</th><th colspan=2>Pulls</th></tr><tr><th>Hour</th><th>Day</th></tr></thead><tr><td>Free</td><td>10</td><td>90</td></tr></table>",
         ["Prices: Plan: Free. Pulls / Hour: 10. Pulls / Day: 90."]),
        ("<table><tr><th>Plan</th><th>Pulls</th></tr><tr><td colspan=2>Old plans</td></tr><tr><td>Free</td><td>10</td></tr></table>", ["Prices: Old plans: Plan: Free. Pulls: 10."]),
        ("<table><tr><th>Free</th><td>10 pulls</td></tr><tr><th>Pro</th><td>100 pulls</td></tr></table>", ["Prices: Free: 10 pulls.", "Prices: Pro: 100 pulls."]),
        ("<pre><code># log in first\ndocker login</code></pre><p># of seats in Free: 5</p>", ["Prices: # log in first docker login", "Prices: # of seats in Free: 5"]),
        ("<p>You get 10<sup>6</sup> pulls, and the 1<sup>st</sup> is free.</p>", ["Prices: You get 10^6 pulls, and the 1st is free."]),
        ("<p>The Free plan allows <s>5</s> 10 pulls.<p>The Pro plan allows 100 pulls.", [FREE, PRO]),  # nobody closes a <p>
        ("<p>Set jobs[*] and __init__ to &lt;FILE&gt; or a|b, 2 &lt; 3.</p>", ["Prices: Set jobs[*] and __init__ to <FILE> or a|b, 2 < 3."]),
    ],
)  # fmt: skip
def test_a_web_page_is_read_as_people_read_it(page, said, tmp_path):
    assert cut(markdown(HTML.format(page)), tmp_path) == said


@pytest.mark.parametrize("sign", ["[", "![", "[^", "<", "<a ", "{{<", "{/*", "|", "\n|-", "`", "*a_ ", "\n\n- a", "> ", " ", "<ul><li>", "<table><tr><td>", "<!--", "&"])
def test_a_hostile_page_is_read_quickly(sign, tmp_path):
    page = sign * (80_000 // len(sign))
    with contextlib.suppress(Unreadable):
        page = markdown("<main>" + page)
    for text in (sign * (80_000 // len(sign)), page):
        began = time.process_time()
        with contextlib.suppress(Unreadable):  # lists 40 deep are refused
            _cut(text, tmp_path)
        assert time.process_time() - began < 3  # computing time, so that a busy machine does not count; it takes well under a second. Before, 80 KB of "[" took 22


def test_no_page_stops_the_cutter(tmp_path):
    """Pieces of pages in any order: nothing raises or runs for ever, and no sign of our own is left in the text."""
    pieces = ["<br>", "\n<br>\n", "<sup>", "\n</sup>\n", "<p>", "<ul>", "<li>", "</ul>", "<table>", "<tr>", "<td colspan=3>", "<td rowspan=0>", "<th>", "</td>", "</table>", "<pre>", "</pre>", "<dl>", "<dt>", "<dd>",
              "</dl>", "<h2>", "</h2>", "<main>", "</main>", "\n", "\n\n", "\n- ", "\n  - ", "\n```\n", "~~", "|", "\n| a | b |\n|---|---|\n| c | d |", "> ", "\n# ", "\n===\n", "<!--", "-->", "\n{{< tab name=\"x\" >}}\n",
              "\n{{< /tabs >}}\n", "\n:::note\n", "\n:::\n", "[^1]: ", "<del>", "\\", "&lt;", "<", "Free plan:", "10 pulls per hour"]  # fmt: skip
    dice = random.Random(7)
    for _ in range(1500):
        page = "".join(dice.choice(pieces) for _ in range(dice.randint(1, 30)))
        for text in (page, markdown(page), markdown(page, piece=True)):
            assert not any("\ue000" <= sign <= "\ue002" for line in cut(text, tmp_path) for sign in line)


def test_notes_above_a_page_say_nothing_even_if_no_page_follows(tmp_path):
    assert cut("---\ntitle: Compare\nweight: 10\n---", tmp_path) == cut("---\ntitle: Compare\nweight: 10\n---\n", tmp_path) == []
