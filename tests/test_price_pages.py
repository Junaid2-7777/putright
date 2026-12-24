"""Pages with prices, built the way real pricing pages are built. All companies, plans and prices here are made up.

What is tested is what somebody would answer a customer with: each line alone must say what is meant, and no amount may get lost."""
from pathlib import Path

import pytest

from putright.pages import _cut, counted, markdown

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
