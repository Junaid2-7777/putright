"""Pages with prices, built the way real pricing pages are built. All companies, plans and prices here are made up.

What is tested is what somebody would answer a customer with: each line alone must say what is meant, and no amount may get lost."""
import random
from pathlib import Path

import pytest

from putright import webpage
from putright.pages import Unreadable, _cut, counted, markdown

HEAD = "<html><head><title>Prices | Kite</title></head><body><nav><a href='/'>Kite</a><a href='/p'>Prices</a></nav><main><h1>Prices</h1>"
END = "</main><footer><p>Kite Ltd. Call $0 toll free.</p></footer></body></html>"

CARDS = """<div class="plans">
<div class="plan"><p class="name">Starter</p><p class="about">For one person</p><div class="price"><span>$0</span></div><a class="btn" href="/s">Get started</a><ul><li>2 projects</li><li>500 MB of storage</li></ul></div>
<div class="plan best"><span class="badge">Most popular</span><p class="name">Team</p><p class="about">For small teams</p><div class="price"><span class="sign">$</span><span class="big">19</span><span class="small">.50</span><span>per seat/month</span></div><a class="btn" href="/t">Get started</a><ul><li>Unlimited projects</li><li>10 GB of storage</li></ul></div>
<div class="plan"><p class="name">Company</p><p class="about">For everybody else</p><div class="price">Let's talk</div><a class="btn" href="/c">Contact sales</a><ul><li>Unlimited projects</li><li>1 TB of storage</li></ul></div>
</div>"""

SEATS = """<ul class="tiers">
<li><h3>Professional</h3><div class="seat"><h4>Full seat</h4><p><b>$16</b>/mo</p><p>billed yearly</p></div><div class="seat"><h4>Viewer seat</h4><p><b>$3</b>/mo</p><p>billed yearly</p></div></li>
<li><h3>Organization</h3><div class="seat"><h4>Full seat</h4><p><b>$55</b>/mo</p><p>billed yearly</p></div><div class="seat"><h4>Viewer seat</h4><p><b>$5</b>/mo</p><p>billed yearly</p></div></li>
</ul>"""

STRUCK = """<div class="grid"><div class="card"><h3>Basic</h3><p><s>$12</s> <strong>$9</strong> per month</p><p>For the first 3 months</p></div>
<div class="card"><h3>Pro</h3><p><span class="old-price">$30</span><span class="new-price">$24</span> per month</p><p>For the first 3 months</p></div></div>"""

BOTH_PERIODS = """<div role="radiogroup"><button role="radio" aria-checked="false">Monthly</button><button role="radio" aria-checked="true">Yearly</button></div>
<div class="grid"><div class="card"><h3>Solo</h3><p class="price-monthly">$10 per month</p><p class="price-yearly">$8 per month</p></div>
<div class="card"><h3>Studio</h3><p class="price-monthly">$25 per month</p><p class="price-yearly">$20 per month</p></div></div>"""

ONE_PERIOD = """<div role="tablist"><button role="tab" aria-selected="false">Pay monthly</button><button role="tab" aria-selected="true">Pay yearly <em>save 20%</em></button></div>
<div class="grid"><div class="card"><h3>Solo</h3><p><b>$8</b> per month</p></div><div class="card"><h3>Studio</h3><p><b>$20</b> per month</p></div></div>"""

FROM = """<div class="row"><div class="box"><h3>Hosting</h3><p>From</p><p>$7</p><p>per server</p></div><div class="box"><h3>Backups</h3><p>From</p><p>$2</p><p>per 100 GB</p></div></div>"""

TABLE = """<h2>Compare plans</h2><table><thead><tr><th></th><th>Free<br><small>$0</small></th><th>Pro<br><small>$12/mo</small></th></tr></thead><tbody>
<tr><td colspan="3">Support</td></tr>
<tr><td>Chat</td><td><svg aria-label="Not included"><path d="M1"/></svg></td><td><svg aria-label="Included"><path d="M2"/></svg></td></tr>
<tr><td>Members</td><td>3</td><td>Unlimited</td></tr></tbody></table>"""

GRID = """<h2>Limits</h2><div role="table"><div role="row"><div role="columnheader">Plan</div><div role="columnheader">Requests</div><div role="columnheader">Price</div></div>
<div role="row"><div role="cell">Free</div><div role="cell">1,000 per day</div><div role="cell">$0</div></div>
<div role="row"><div role="cell">Paid</div><div role="cell">50,000 per day</div><div role="cell">$5 per month</div></div></div>"""

SECTIONS = """<h2>All plans</h2><table><thead><tr><th><input type="checkbox" id="d"><label for="d">Only differences</label></th><th>Small</th><th>Large</th></tr></thead><tbody>
<tr><td colspan="3"><div><table><tbody><tr><th>Yearly subscription</th><td>$19</td><td>$55</td></tr><tr><th>Monthly subscription</th><td>$25</td><td>$69</td></tr></tbody></table></div></td></tr>
<tr><td colspan="3"><h3>Storage</h3><table><tbody><tr><th>Files</th><td>2 GB</td><td>5 GB</td></tr></tbody></table></td></tr></tbody></table>"""

GREY = """<div class="plans"><div class="plan"><h3>Free</h3><p>$0</p><ul><li>5 forms</li><li class="disabled">Own domain</li></ul></div>
<div class="plan"><h3>Plus</h3><p>$7 a month</p><ul><li>50 forms</li><li>Own domain</li></ul></div></div>"""

PRICE_FIRST = """<div class="two"><section class="p"><p class="big">$29</p><p>per month</p><h3>Shop</h3><p>One shop with 100 products.</p></section>
<section class="p"><p class="big">$99</p><p>per month</p><h3>Chain</h3><p>Five shops with 1,000 products.</p></section></div>"""

PANELS = """<div role="tablist"><button role="tab" id="t1" aria-controls="p1">Teams</button><button role="tab" id="t2" aria-controls="p2">Schools</button></div>
<div role="tabpanel" id="p1" aria-labelledby="t1"><p>$12 per user / month</p></div><div role="tabpanel" id="p2" aria-labelledby="t2" hidden><p>$4 per user / month</p></div>"""

LATE = """<div class="wait"><template id="B:0"></template><p>Loading</p></div><p>Taxes are not included.</p></main><div hidden id="S:0"><h2>Business</h2><p>$25 per seat</p></div><main>"""

READ = {
    "cards without headings, and a price in four pieces": (
        CARDS,
        {"Starter: $0", "Starter: 500 MB of storage", "Team: $19.50 per seat/month", "Team: Unlimited projects", "Team: 10 GB of storage", "Company: 1 TB of storage"},
    ),
    "a price for each kind of seat": (
        SEATS,
        {"Professional / Full seat: $16/mo, billed yearly", "Professional / Viewer seat: $3/mo, billed yearly", "Organization / Full seat: $55/mo, billed yearly", "Organization / Viewer seat: $5/mo, billed yearly"},
    ),
    "an old price with a line through it": (STRUCK, {"Basic: $9 per month, for the first 3 months", "Pro: $24 per month, for the first 3 months"}),
    "both periods on one page": (BOTH_PERIODS, {"Solo: $10 per month (billed monthly)", "Solo: $8 per month (billed yearly)", "Studio: $25 per month (billed monthly)", "Studio: $20 per month (billed yearly)"}),
    "one period, chosen by a switch": (ONE_PERIOD, {'Solo: $8 per month, with "Pay yearly" chosen', 'Studio: $20 per month, with "Pay yearly" chosen'}),
    "from so much": (FROM, {"Hosting: From $7 per server", "Backups: From $2 per 100 GB"}),
    "a table with ticks, and prices in the names of its columns": (TABLE, {"Compare plans: Free: $0", "Compare plans: Pro: $12/mo", "Compare plans: Support: Chat. Free: not included. Pro: included.", "Compare plans: Support: Members. Free: 3. Pro: Unlimited."}),
    "a table made of boxes": (GRID, {"Limits: Plan: Free. Requests: 1,000 per day. Price: $0.", "Limits: Plan: Paid. Requests: 50,000 per day. Price: $5 per month."}),
    "a table inside each row of a table": (SECTIONS, {"All plans: Yearly subscription. Small: $19. Large: $55.", "All plans: Monthly subscription. Small: $25. Large: $69.", "All plans: Storage: Files. Small: 2 GB. Large: 5 GB."}),
    "what a plan does not have, in grey": (GREY, {"Free: $0", "Free: 5 forms", "Free: Not included: Own domain", "Plus: $7 a month", "Plus: 50 forms"}),
    "the price above the name": (PRICE_FIRST, {"Shop: $29 per month", "Chain: $99 per month"}),
    "one box per tab": (PANELS, {"Teams: $12 per user / month", "Schools: $4 per user / month"}),
    "a part that is sent late": (LATE, {"Business: $25 per seat"}),
}


TICK, DASH, OWN_ICON = '<svg><path d="M20 6 9 17l-5-5"/></svg>', '<svg><path d="M5 12h14"/></svg>', '<img src="/i/7f3a.svg">'
plans = lambda *cards: "<div class='plans'>" + "".join(f"<div class='plan'>{card}</div>" for card in cards) + "</div>"  # noqa: E731
compare = lambda *rows: "<table><thead><tr><th></th><th>Free</th><th>Pro</th></tr></thead><tbody>" + "".join(f"<tr><td>{'</td><td>'.join(row)}</td></tr>" for row in rows) + "</tbody></table>"  # noqa: E731

MORE = {  # {what is odd about it: (the page, lines it must give, words that no line may hold)}
    "a plan called Free in the names of the columns": (compare(("Seats", "1", "10 a day")), {"Seats. Free: 1. Pro: 10 a day."}, ()),
    "a tick is told from its place": (compare(("Export", "", TICK), ("API", "—", TICK)), {"Export. Pro: included.", "API. Free: —. Pro: included."}, ()),
    "an icon that may as well mean no": (compare(("Export", OWN_ICON, "10 a day"), ("API", OWN_ICON, "Yes")), {"Export. Pro: 10 a day."}, ("included",)),
    "a dash is no tick": (compare(("Export", DASH, "10 a day"), ("API", DASH, "")), {"Export. Pro: 10 a day."}, ("included",)),
    "an icon that says more than yes or no": (
        compare(("Seats", "3", '<svg aria-label="No limit"></svg>'), ("API", '<img alt="Available as an add-on" src="a">', '<img alt="Check mark icon" src="b">'), ("Logs", '<img alt="Not available" src="a">', '<img alt="No extra charge" src="b">')),
        {"Seats. Free: 3. Pro: No limit.", "API. Free: Available as an add-on. Pro: included.", "Logs. Free: not included. Pro: No extra charge."}, ()),
    "the only price is called regular": (plans("<h3>Basic</h3><p class='price__regular'>$20</p><p>per month</p>", "<h3>Pro</h3><p class='regular-price'>$40</p><p>per month</p>"), {"Basic: $20 per month", "Pro: $40 per month"}, ()),
    "the price before a sale": (plans("<h3>Basic</h3><span class='original-price'>$20</span><span>$15</span>", "<h3>Pro</h3><span>$30</span><span class='was-price'>$40</span>"), {"Basic: $15", "Pro: $30"}, ("$20", "$40")),
    "a feature with a line through it": (
        plans("<h3>Free</h3><p>$0</p><ul><li><span class='line-through'>Single sign-on for all</span></li><li class='line-through'>Audit log</li><li><span class='line-through'>10 GB</span> 20 GB of storage</li></ul>", "<h3>Pro</h3><p>$9 per month</p><ul><li>Single sign-on for all</li></ul>"),
        {"Free: Not included: Single sign-on for all", "Free: Not included: Audit log", "Free: 20 GB of storage", "Pro: Single sign-on for all"}, ("Free: Single", "10 GB")),
    "a grey feature in boxes of its own": (
        plans("<h3>Free</h3><p>$0</p><div class='item greyed_out' aria-disabled='true'><div><svg></svg></div><div><div class='greyed_out'>Workflow builder for teams</div></div></div>", "<h3>Pro</h3><p>$9 per month</p><p>Unlimited workflows for teams</p>"),
        {"Free: Not included: Workflow builder for teams"}, ("Free: Workflow", "Not included: Not")),
    "a price for each period in one cell": ("<table><tr><th>Plan</th><th>By the month / by the year</th></tr><tr><td>Pro</td><td>$25<br>$20</td></tr></table>", {"Plan: Pro. By the month / by the year: $25; $20."}, ()),
    "three steps of a price": ("<p>Each export costs $5 $3 $1 on the first, second and third step.</p>", {"Each export costs $5 $3 $1 on the first, second and third step."}, ()),
    "one price told in two ways": (plans(*(f"<h3>{n}</h3><p class='price-monthly'>${p}/mo</p><p class='price-yearly'>${12 * p} billed yearly</p>" for n, p in (("Solo", 10), ("Firm", 20)))), {"Solo: $10/mo", "Solo: $120 billed yearly", "Firm: $20/mo"}, ("billed monthly",)),
    "a panel that waits behind the switch": (
        "<div role='tablist'><button role='tab' aria-selected='true'>Monthly</button><button role='tab' aria-selected='false'>Yearly</button></div>"
        + "".join(f"<div{hidden}>{plans(f'<h3>Solo</h3><p>${a} per month</p>', f'<h3>Firm</h3><p>${b} per month</p>')}</div>" for hidden, a, b in (("", 10, 20), (" hidden", 8, 16))),
        {'Solo: $10 per month, with "Monthly" chosen', 'Solo: $8 per month, with "Yearly" chosen', 'Firm: $16 per month, with "Yearly" chosen'}, ()),
    "a box without a name between two plans": (plans("<h3>Free</h3><p>$0</p>", "<p>One more seat</p><p>$4 per month</p>", "<h3>Pro</h3><p>$9 per month</p>"), {"Free: $0", "One more seat: $4 per month", "Pro: $9 per month"}, ("Free: One",)),
    "a name between the price and a number": (plans(*(f"<span class='v'>{p}</span><span class='n'>{n}</span><span class='d'>{d}</span>" for p, n, d in (("$5", "Starter", "1 site"), ("$15", "Growth", "5 sites")))), {"Starter: $5", "Starter: 1 site", "Growth: $15", "Growth: 5 sites"}, ()),
    "words and numbers in spans of their own": ("<div><span>API calls</span><span>1,000</span></div><div><span>10</span><span>users</span></div><div><span>$9</span><span>a month</span></div>", {"API calls 1,000", "10 users", "$9 a month"}, ()),
    "cents in small raised digits": (plans("<h3>Basic</h3><p>$19<sup>99</sup> per month</p>", "<h3>Pro</h3><p>$29<sup>2</sup> per month</p>"), {"Basic: $19.99 per month", "Pro: $29 per month"}, ()),
    "a price as a heading": (plans("<h3>Basic</h3><h2>$5</h2><p>per month</p>", "<h3>Pro</h3><h2>$15</h2><p>per month</p>"), {"Basic: $5 per month", "Pro: $15 per month"}, ()),
    "answers under their questions": ("<details><summary>How much is the Pro plan?</summary><p>$12.</p></details><details><summary>Is there a limit?</summary><p>No, there is none.</p></details>", {"How much is the Pro plan?: $12.", "Is there a limit?: No, there is none."}, ()),
    "tables with a name": ("".join(f"<table><caption>{n}</caption><tr><th>What</th><th>How many</th></tr><tr><td>Seats</td><td>{s}</td></tr></table>" for n, s in (("Free plan", 3), ("Paid plan", 30))), {"Free plan: What: Seats. How many: 3.", "Paid plan: What: Seats. How many: 30."}, ()),
    "a row whose name is a button": (compare(("AI rules", "—", "Trial"), ("<button>Talk to text<svg></svg></button>", "—", "Unlimited"), ("<button>Notes</button>", "3", "<button>Contact sales</button>")), {"AI rules. Free: —. Pro: Trial.", "Talk to text. Free: —. Pro: Unlimited.", "Notes. Free: 3."}, ()),
    "one plan looks different, and a table comes behind it": (
        "<div class='grid'>" + "".join(f"<article class='card'><h3>{n}</h3><p>{p} per month</p><p>{s} seats</p></article>" for n, p, s in (("Free", "$0", 1), ("Pro", "$9", 5))) + "<article class='large'><div><h3>MAX</h3><p>$100 per month</p></div><h4>All you need</h4><p>50 seats</p></article></div>"
        "<table><tr><th>What</th><th>Free</th><th>Pro</th><th>Max</th></tr><tr><td>Storage</td><td>1 GB</td><td>5 GB</td><td>9 GB</td></tr></table>",
        {"Free: 1 seats", "Pro: $9 per month", "MAX: $100 per month", "MAX / All you need: 50 seats", "What: Storage. Free: 1 GB. Pro: 5 GB. Max: 9 GB."}, ("MAX / All you need: What", "MAX: What")),
    "a table under the name of one of its plans": ("<h2>Prices</h2><h3>MAX</h3><h4>For large teams</h4><table><tr><th>What</th><th>Pro</th><th>Max</th></tr><tr><td>Storage</td><td>5 GB</td><td>9 GB</td></tr></table>", {"Prices: What: Storage. Pro: 5 GB. Max: 9 GB."}, ("MAX",)),
    "hours of help are no number of a feature": (plans("<h3>Free</h3><p>$0</p><p>Two-factor sign-in</p><p>24/7 support</p><p>+</p><p>5 GB</p>", "<h3>Pro</h3><p>$9 a month</p><p>50 GB</p>"), {"Free: 24/7 support"}, ("sign-in: 24", "+")),
    "questions that are headings, one of them long": (
        "<h2>Questions</h2>" + "".join(f"<details><summary><h3>{q}</h3></summary><p>{a}</p></details>" for q, a in (("Could we really add 500 people to one workspace and still pay no more than $329 for each month of the year?", "Yes, that is right."), ("Do I need a card?", "No, not on the Free plan."))),
        {"Questions / Do I need a card?: No, not on the Free plan."}, ("year? / Do",)),
    "rows without the names of their columns": (
        "<div>" + "".join(f"<div class='row'>{''.join(f'<div>{c}</div>' for c in row)}</div>" for row in (("Seats of a team", "100", "50", "5"), ("Audit log",), ("Steps of a flow", "Unlimited", "9", "3"), ("Own colours",))) + "</div>",
        {"Seats of a team; 100; 50; 5", "Steps of a flow; Unlimited; 9; 3"}, ("team: 100", "flow: Unlimited")),
    "a comparison with prices in its header, below the plans": (
        "<h2>Plans</h2><h3>Free</h3><p>Good for one person who begins.</p><table><tr><th>What</th><th><span>Free</span><p>$0</p></th><th><span>Pro</span><p>$25</p></th></tr><tr><td>Storage</td><td>1 GB</td><td><div><span>8 GB per project included</span><span>then $0.125 per GB</span></div></td></tr></table>",
        {"Plans: What: Storage. Free: 1 GB. Pro: 8 GB per project included then $0.125 per GB."}, ("Free;", "Free: What", "Free / ")),
    "a picture whose name begins with No": (plans("<h3>Free</h3><p>$0</p><ul><li><img src='a.svg' alt='05 No-code workflows'>No-code workflows for everybody</li></ul>", "<h3>Pro</h3><p>$9 a month</p>"), {"Free: No-code workflows for everybody"}, ("Not included",)),
    "a hint that opens nothing": (plans("<h3>Free</h3><p>$0</p><ul><li>Bring your own helper <details><summary><small>You get a tool for the helpers that run on your computer.</small></summary></details></li></ul>", "<h3>Pro</h3><p>$9 a month</p>"), {"Free: Bring your own helper: You get a tool for the helpers that run on your computer."}, ()),
    "a question with something for the browser in it": ("<details><summary>How many seats?<style>.a{fill:red}</style></summary><p>Up to 5 seats.</p></details>", {"How many seats?: Up to 5 seats."}, ("fill",)),
    "a box for each column": ("<div>" + "".join(f"<div class='col'>{''.join(f'<p>{x}</p>' for x in c)}</div>" for c in (("What", "Seats", "Storage"), ("Free", "3", "1 GB"), ("Pro", "10", "50 GB"))) + "</div>", set(), ("Storage: Free",)),
}


def lines(html: str) -> list[str]:
    return [f"{s.under.removeprefix('Prices / ')}: {s.text}" for s in _cut(markdown(HEAD + html + END), Path())]


@pytest.mark.parametrize("kind", READ)
def test_every_price_says_what_it_is_for(kind):
    page, wanted = READ[kind]
    assert wanted <= set(lines(page)), "\n".join(lines(page))


@pytest.mark.parametrize("kind", READ)
def test_no_amount_of_a_price_page_is_lost(kind):
    count = counted(markdown(HEAD + READ[kind][0] + END))
    assert count.seen and count.lost == (), count


@pytest.mark.parametrize("kind", MORE)
def test_no_line_says_what_the_page_does_not(kind):
    """A price under the wrong plan, or "included" where the page says no, would go out to a customer."""
    page, wanted, never = MORE[kind]
    found = lines(page)
    whole = {line.removeprefix("Prices: ") for line in found} | set(found)
    assert wanted <= whole and not [line for line in whole for words in never if words in line], "\n".join(found)


def test_what_was_taken_for_an_old_price_is_named():
    count = counted(markdown(HEAD + MORE["the price before a sale"][0] + END))
    assert str(count) == "amounts seen: 2, kept: 2. Taken for prices from before a sale, and left out: $20, $40"


def test_every_plan_keeps_its_own_numbers_on_300_made_up_pages():
    """The same prices and limits as a table, as boxes and as sections. The truth of each page is known, for the test has written it."""
    dice = random.Random(7)
    parts = [lambda p: f"<b>{p}</b>", lambda p: f"<span>$</span><span>{p[1:]}</span>", lambda p: f"<sup>$</sup>{p[1:]}", lambda p: p]
    for _ in range(300):
        names = dice.sample(["Free", "Basic", "Pro", "Team", "Unlimited", "Open Source"], dice.randint(2, 4))
        has = {n: (f"${dice.choice(['0', '7.50', '12', '49', '1,200'])}", dice.choice(["per month", "/mo", "per seat", "a month"])) for n in names}
        limits = {what: {n: dice.choice(["3", "10", "1,000", "Unlimited", "5 GB"]) for n in names} for what in dice.sample(["Seats", "Projects", "Storage", "API calls"], dice.randint(1, 3))}
        shape = dice.choice(["table", "div", "section", "li"])
        if shape == "table":
            rows = [["What", *names], ["Price", *(" ".join(has[n]) for n in names)], *([what, *(of[n] for n in names)] for what, of in limits.items())]
            page = "<table><thead><tr>" + "".join(f"<th>{c}</th>" for c in rows[0]) + "</tr></thead><tbody>" + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows[1:]) + "</tbody></table>"
            wanted = {f"What: {row[0]}. " + " ".join(f"{n}: {c}." for n, c in zip(names, row[1:], strict=True)) for row in rows[1:]}
        else:
            name = {"div": "<h3>{}</h3>", "section": "<h2>{}</h2>", "li": "<p class='name'>{}</p>"}[shape]
            boxes = [f"<{shape} class='plan'>{name.format(n)}<p>{dice.choice(parts)(has[n][0])} {has[n][1]}</p><ul>" + "".join(f"<li>{what}: {of[n]}</li>" for what, of in limits.items()) + f"</ul><a class='btn' href='/'>Get started</a></{shape}>" for n in names]
            page = f"<{'ul' if shape == 'li' else 'div'}>{''.join(boxes)}</{'ul' if shape == 'li' else 'div'}>"
            wanted = {f"{n}: {' '.join(has[n])}" for n in names} | {f"{n}: {what}: {of[n]}" for what, of in limits.items() for n in names}
        found = {line.removeprefix("Prices: ") for line in lines(page)}
        assert found == wanted, f"{page}\n{found ^ wanted}"


def test_no_broken_page_stops_the_reader():
    """Tags that nobody closed or opened. A box that ended before it began once sent the reader round in circles for ever, and one page would have stopped the whole watch."""
    dice = random.Random(3)
    tags = "div span p ul li table tr td th caption h2 h3 article form button label del sup svg path details summary dl dd template dialog a i strong input img".split()
    marks = ["class='regular-price'", "class='line-through'", "class='monthly'", "class='yearly'", "hidden", "role='row'", "role='cell'", "role='tab' aria-selected='true'", "role='tab' aria-selected='false'", "aria-hidden='true'", "aria-disabled='true'", "id='B:1'", "id='S:1'", "aria-label='No limit'", ""]
    marks += ["style='display:none'", "class='d-none'", "href='#S:1'", "aria-expanded='false'", "aria-controls='S:1'", "role='switch' aria-checked='true'", "type='checkbox' checked", "type='checkbox'", "class='fa fa-times'", "class='footnote'", "x-show='!yearly'", "id='yearly'", "id='monthly'", "role='dialog'"]
    for _ in range(1500):
        page = "".join(dice.choice([lambda: f"<{dice.choice(tags)} {dice.choice(marks)}>", lambda: f"</{dice.choice(tags)}>", lambda: dice.choice(["$", "16", "/mo", "$19", "Free", "Pro", "Monthly", "10 GB", "per seat", "Not now", "99", "Yearly", "1 200 \u20ac", "Is it so?"])])() for _ in range(dice.randint(1, 40)))
        assert all(box.end >= box.start for box in webpage._Page(webpage._Tags(page).events).boxes), page
        try:
            assert counted(markdown(page))
        except Unreadable:
            pass


TOP = lambda name, price, feature: f"<div class='plan'><header><h3>{name}</h3><p>{price}</p></header><ul><li>{feature}</li></ul></div>"  # noqa: E731
BOTTOM = lambda name, price, feature: f"<div class='plan'><h3>{name}</h3><ul><li>{feature}</li></ul><footer>{price}</footer></div>"  # noqa: E731


@pytest.mark.parametrize("box", [TOP, BOTTOM])
@pytest.mark.parametrize(
    ("before", "behind"),
    [
        ("", ""),
        ("<header><h2>Kite, from $1</h2><a href='/'>Home</a></header>", "<footer><h3>Kite Ltd</h3><p>From $1 a month</p></footer>"),
        ("<div class='large'><header><h2>Kite, from $1</h2></header></div><div class='small'><header><h2>Kite, from $1</h2></header></div>", ""),
        ("<header class='large'><h2>Kite, from $1</h2></header><header class='small'><h2>Kite, from $1</h2></header>", ""),
    ],
)
def test_the_header_and_the_footer_of_a_plan_are_no_frame_of_the_site(box, before, behind):
    """There is no <main> on this page, so only their place tells them from those of the site. The amounts in a frame are not counted as seen, so nobody would have been told that the prices were lost."""
    page = f"<html><body>{before}<h1>Prices</h1><div>{box('Hobby', '$5 a month', '8 GB of memory')}{box('Pro', '$20 a month', '32 GB of memory')}</div>{behind}</body></html>"
    assert {f"{s.under}: {s.text}" for s in _cut(markdown(page), Path())} == {"Hobby: $5 a month", "Hobby: 8 GB of memory", "Pro: $20 a month", "Pro: 32 GB of memory"}
    assert str(counted(markdown(page))) == "amounts seen: 4, kept: 4"


def test_one_plan_alone_keeps_the_header_of_its_box():
    """The header of the site stands above the name of the page, or holds it."""
    plan = "<div class='plan'><header><h3>Hobby</h3><p>$5 a month</p></header><p>8 GB of memory</p></div>"
    for site in ("<header><h2>Kite, from $1</h2></header><h1>Prices</h1>", "<header><h1>Prices</h1></header>", "<h1>Prices</h1>"):
        said = {f"{s.under}: {s.text}" for s in _cut(markdown(f"<html><body>{site}<div>{plan}</div></body></html>"), Path())}
        assert said == {"Hobby: $5 a month", "Hobby: 8 GB of memory"}, site
    assert "$1" not in markdown("<html><body><h1>Prices</h1><header><h2>Kite, from $1</h2></header><p>The Free plan has one project and no limit in time.</p></body></html>")
