"""Pages that were once read as the opposite of what they say, or that gave a number nobody had written. All companies, plans and prices here are made up."""
import pytest
from test_price_pages import compare, lines, plans

TICK, CROSS = '<svg viewBox="0 0 24 24"><path d="M5 13l4 4L19 7"/></svg>', '<svg viewBox="0 0 24 24"><path d="M6 18L18 6M6 6l12 12"/></svg>'
DASH, PLUS = '<svg><path d="M5 12h14"/></svg>', '<svg><path d="M12 5v14M5 12h14"/></svg>'
free = lambda features: plans(f"<h3>Free</h3><p>$0</p>{features}", "<h3>Pro</h3><p>$9 a month</p><p>For larger teams</p>")  # noqa: E731

CROSSED = {  # {what is odd about it: (the page, lines it must give, words that no line may hold)}
    "a cross that only its lines give away": (free(f"<ul><li>{TICK}<span>3 projects for you</span></li><li class='text-gray-400'>{CROSS}<span>Support by phone</span></li></ul>"), {"Free: 3 projects for you", "Free: Not included: Support by phone"}, ("Free: Support",)),
    "a cross made of two lines": (
        free(f"<ul><li>{TICK}3 projects for you</li><li><svg><line x1='18' y1='6' x2='6' y2='18'/><line x1='6' y1='6' x2='18' y2='18'/></svg>Support by phone</li></ul>"),
        {"Free: 3 projects for you", "Free: Not included: Support by phone"}, ("Free: Support",)),
    "a cross with a name, in paragraphs": (free("<p><i class='fa fa-check'></i> 3 projects for you</p><p><i class='fa fa-times'></i> Support by phone</p>"), {"Free: 3 projects for you", "Free: Not included: Support by phone"}, ("Free: Support",)),
    "a cross with a name, in boxes": (
        free("<div class='f'><i class='fa fa-times'></i><span>Support by phone</span></div><div class='f'><i class='fa fa-check'></i><span>Three projects for you</span></div>"),
        {"Free: $0", "Free: Not included: Support by phone", "Free: Three projects for you"}, ("Free: Support",)),
    "a cross that is a letter": (free("<p>\u2713 3 projects for you</p><p>\u2717 Support by phone</p>"), {"Free: Not included: \u2717 Support by phone"}, ("Free: \u2717",)),
    "a dash beside ticks": (free(f"<ul><li>{TICK}3 projects for you</li><li>{DASH}Support by phone</li></ul>"), {"Free: Not included: Support by phone"}, ("Free: Support",)),
    "dashes that are the points of a list": (free(f"<ul><li>{DASH}3 projects for you</li><li>{DASH}Support by phone</li></ul>") + f"<ul><li>{TICK}Help in the forum for all</li></ul>", {"Free: 3 projects for you", "Free: Support by phone"}, ("Not included",)),
    "a plus is no cross": (free(f"<ul><li>{TICK}3 projects for you</li><li>{PLUS}All of our templates</li></ul>"), {"Free: All of our templates"}, ("Not included",)),
    "a cross that closes a notice": ("<div class='note'><i class='fa fa-times'></i> New: Pro has 5 seats</div>" + free("<div class='f'><i class='fa fa-check'></i> Three projects for you</div>"), {"New: Pro has 5 seats"}, ("Not included",)),
    "two features in one box": (free("<div><div><i class='fa fa-check'></i> Your own domain</div><div><i class='fa fa-times'></i> Support by phone</div></div>"), {"Free: Your own domain", "Free: Not included: Support by phone"}, ("Free: Support",)),
    "a cross in a table is no tick": (compare(("Export", CROSS, "10 a day"), ("API", CROSS, "")), {"Export. Pro: 10 a day."}, ("included",)),
}

GLUED = {
    "cents in a box that only a style makes small": (
        plans("<h3>Basic</h3><p><span class='dollars'>$19</span><span class='cents'>99</span><span>/month</span></p>", "<h3>Pro</h3><p><span>$1,029</span><span>50</span><span>/month</span></p>"),
        {"Basic: $19.99/month", "Pro: $1,029.50/month"}, ()),
    "a price and a number of users in boxes of their own": (plans("<h3>Basic</h3><p><span>$5</span><span>10</span><span>users</span></p>", "<h3>Pro</h3><p><span>$100</span><span>20×</span> more</p>"), set(), ("5.10", "$510", "100.20", "$10020")),
    "a footnote in a link": ("<table><tr><th>Plan</th><th>Price</th><th>Requests</th></tr><tr><td>Pro</td><td>$10<a class='fn' href='#n1'>1</a></td><td>1,000<span class='footnote'>2</span></td></tr></table>", {"Plan: Pro. Price: $10. Requests: 1,000."}, ()),
    "digits that turn like those of a clock": (plans("<h3>Basic</h3><p><span>$</span><span>1</span><span>9</span> a month</p>", "<h3>Pro</h3><p>$29 a month</p>"), {"Basic: $19 a month"}, ()),
    "a number with spaces, with a currency behind it": ("<h2>Pro</h2><p>Pro costs 1 200 € per year.</p>", {"Pro: Pro costs 1,200 € per year."}, ()),
    "a number with fixed and with narrow spaces": ("<h2>Pro</h2><p>Pro costs 12&nbsp;500,50&nbsp;€ for 10&#8239;500 requests.</p>", {"Pro: Pro costs 12,500.50 € for 10,500 requests."}, ()),
    "two numbers beside each other": ("<h2>Pro</h2><p>In 2024 100 seats were free, and support answers on 0800 123 456.</p>", {"Pro: In 2024 100 seats were free, and support answers on 0800 123 456."}, ()),
}

BOTH = {  # prices for the month and for the year
    "a script shows one of them": (
        plans("<h3>Pro</h3><p><span x-show='!annual'>$12</span><span x-show='annual' style='display:none'>$10</span> / month</p>", "<h3>Team</h3><p><span v-if='!isYearly'>$24</span><span v-if='isYearly'>$20</span> / month</p>"),
        {"Pro: $12 (billed monthly) $10 (billed yearly) / month"}, ("Pro: $10", "Team: $20")),
    "the row of a table made of boxes": ("<div class='row'><span>Plan</span><span>Monthly</span><span>Yearly</span></div><div class='row'><span>Pro</span><span>$12</span><span>$10</span></div>", set(), ("Pro $10", "Pro: $10")),
    "an old price that looks different": (plans("<h3>Basic</h3><p><span class='was'>$12</span><span class='now'>$10</span> a month</p>", "<h3>Pro</h3><p>$20 a month</p>"), {"Basic: $10 a month"}, ("$12",)),
    "panels with a name in data-w-tab": (
        "<a data-w-tab='Monthly'>Monthly</a><a data-w-tab='Yearly'>Yearly</a>"
        + "".join(f"<div data-w-tab='{side}' class='w-tab-pane'>{plans(f'<h3>Pro</h3><p>${a} / month</p>', f'<h3>Team</h3><p>${b} / month</p>')}</div>" for side, a, b in (("Monthly", 12, 24), ("Yearly", 10, 20))),
        {"Pro: $12 / month (billed monthly)", "Pro: $10 / month (billed yearly)", "Team: $20 / month (billed yearly)"}, ()),
    "panels with an id, one of them hidden": (
        f"<div id='monthly'>{plans('<h3>Pro</h3><p>$12 / month</p>', '<h3>Team</h3><p>$24 / month</p>')}</div><div id='yearly' style='display:none'>{plans('<h3>Pro</h3><p>$10 / month</p>', '<h3>Team</h3><p>$20 / month</p>')}</div>",
        {"Pro: $12 / month (billed monthly)", "Pro: $10 / month (billed yearly)"}, ()),
    "a switch between its two names": ("<span>Monthly</span><button role='switch' aria-checked='true'></button><span>Yearly</span>" + plans("<h3>Pro</h3><p>$10 / month</p>", "<h3>Team</h3><p>$20 / month</p>"), {'Pro: $10 / month, with "Yearly" chosen'}, ()),
    "a checkbox that is off": ("<span>Monthly</span><label><input type='checkbox'></label><span>Yearly (save 20%)</span>" + plans("<h3>Pro</h3><p>$12 / month</p>", "<h3>Team</h3><p>$24 / month</p>"), {'Pro: $12 / month, with "Monthly" chosen'}, ()),
    "a checkbox with one name, on": ("<label><input type='checkbox' checked> Pay yearly</label>" + plans("<h3>Pro</h3><p>$10 / month</p>", "<h3>Team</h3><p>$20 / month</p>"), {'Pro: $10 / month, with "Pay yearly" chosen'}, ()),
    "a checkbox with one name, off": ("<label><input type='checkbox'> Pay yearly</label>" + plans("<h3>Pro</h3><p>$12 / month</p>", "<h3>Team</h3><p>$24 / month</p>"), {"Pro: $12 / month"}, ("early",)),
    "a list of amounts to choose from is no such switch": (
        "<label><input type='radio' name='n' checked>3,000 credits/month</label><label><input type='radio' name='n'>9,000 credits/year</label>" + plans("<h3>Pro</h3><p>$10 / month</p>", "<h3>Team</h3><p>$20 / month</p>"), {"Pro: $10 / month"}, ("chosen",)),
}

HIDDEN = {
    "an offer that has ended": ("<h2>Pro</h2><p>$20 per month.</p><p style='display:none'>Pro is free for 12 months with the code SPRING.</p><div hidden><p>Pro costs $5 per month until June.</p></div>", {"Pro: $20 per month."}, ("SPRING", "$5")),
    "the price of another country": ("<div id='us'><h2>Pro</h2><p>$20 per month</p></div><div id='in' class='d-none'><h2>Pro</h2><p>$8 per month</p></div>", {"Pro: $20 per month"}, ("$8",)),
    "another version of a box with the same name": ("<div class='box'><h2>Pro</h2><p>$20 per month</p></div><div class='box' hidden><h2>Pro</h2><p>$8 per month</p></div>", {"Pro: $20 per month"}, ("$8",)),
    "a dialog that opens when somebody leaves": ("<h2>Pro</h2><p>$20 per month.</p><dialog><p>Stay and get Pro for $5 per month.</p></dialog><button>Buy now</button><div role='dialog' style='display:none'><p>Wait, take 50% off.</p></div>", {"Pro: $20 per month."}, ("$5", "50%")),
    "what only a large screen shows": ("<h2>Pro</h2><p class='hidden md:block'>$20 per month for each seat.</p><table class='hidden lg:table'><tr><th>Seats</th></tr><tr><td>5</td></tr></table>", {"Pro: $20 per month for each seat.", "Pro: Seats: 5."}, ()),
    "the answer below its question": ("<h2>Questions</h2><div>Can I change my plan later?</div><div style='display:none'>Yes, once in a month.</div>", {"Questions: Yes, once in a month."}, ()),
    "what a button opens": ("<h2>Limits</h2><button aria-expanded='false'>More about the API</button><div class='hidden'><p>You can send 100 requests per hour.</p></div>", {"Limits: You can send 100 requests per hour."}, ()),
    "tabs that a script opens": (
        "<button onclick=\"openTab('us')\">United States</button><button onclick=\"openTab('in')\">India</button><div id='us'><h2>Pro</h2><p>$20 per month</p></div><div id='in' style='display:none'><h2>Pro</h2><p>$8 per month</p></div>",
        {"United States / Pro: $20 per month", "India / Pro: $8 per month"}, ()),
    "the last questions of a long list": (
        "<h2>Questions</h2><div class='item'><h3>Is there a trial?</h3><p>Yes, for 14 days.</p></div><div class='item' hidden><h3>Can I pay by card?</h3><p>Yes, with every card we know.</p></div><button>Show more</button>", {"Questions / Can I pay by card?: Yes, with every card we know."}, ()),
    "a page that waits for its scripts": ("<div id='app' style='display:none'><h1>Limits</h1><p>You can send 100 requests per hour.</p></div>", {"Limits: You can send 100 requests per hour."}, ()),
    "a closed answer in few words": (
        "<h2>Questions</h2><h3><button aria-expanded='false'>Can I get my money back?</button></h3><div aria-hidden='true'><p>No. Payments are final.</p></div><h3><button aria-expanded='false'>How long is the trial?</button></h3>"
        "<div aria-hidden='true'><p>It lasts 14 days.</p></div><p>Every plan begins with 14 days for free.</p>", {"Questions / Can I get my money back?: No. Payments are final.", "Questions / How long is the trial?: It lasts 14 days."}, ()),
    "a dash for the eye and a word for the ear": ("<table><tr><th>Feature</th><th>Free</th></tr><tr><td><button>Backups</button></td><td><span aria-hidden='true'>—</span><span class='sr-only'>Not included</span></td></tr></table>", {"Feature: Backups. Free: Not included."}, ()),
    "a page whose box is named after the question about cookies": ("<div id='app' class='cookie-banner-open'><h1>Pricing</h1><p>The Pro plan costs $20 per month for each seat.</p><p>We use cookies to count visits.</p></div>", {"Pricing: The Pro plan costs $20 per month for each seat."}, ()),
    "a plan about consent": ("<h1>Plans</h1><section class='consent'><h2>Consent</h2><p>Pro keeps the consent to cookies for 24 months.</p></section>", {"Plans / Consent: Pro keeps the consent to cookies for 24 months."}, ()),
}

ROWS = {
    "facts about one plan": ("<h2>Pro plan</h2><table><tr><td>Price</td><td>$10 per month</td></tr><tr><td>Seats</td><td>5</td></tr></table>", {"Pro plan: Price: $10 per month.", "Pro plan: Seats: 5."}, ()),
    "the steps of a price": ("<h2>Usage</h2><table><tr><td>First 10,000 requests</td><td>Free</td></tr><tr><td>Next 90,000 requests</td><td>$0.50 per 1,000</td></tr></table>", {"Usage: First 10,000 requests: Free.", "Usage: Next 90,000 requests: $0.50 per 1,000."}, ()),
    "names in a table of their own": ("<h2>Compare</h2><table><tr><td></td><td>Free</td><td>Pro</td></tr></table><table><tr><td>Seats</td><td>1</td><td>5</td></tr><tr><td>Storage</td><td>1 GB</td><td>50 GB</td></tr></table>", {"Compare: Seats. Free: 1. Pro: 5.", "Compare: Storage. Free: 1 GB. Pro: 50 GB."}, ()),
    "names for the rows alone": ("<h2>Compare</h2><table><tr><td></td><td>Free</td><td>Pro</td></tr><tr><th scope='row'>Seats</th><td>1</td><td>5</td></tr></table>", {"Compare: Seats. Free: 1. Pro: 5."}, ()),
    "a name in front of every row": ("<h2>Compare</h2><table><tr><th>Plan</th><td>Free</td><td>Pro</td></tr><tr><th>Seats</th><td>1</td><td>5</td></tr></table>", {"Compare: Plan: Seats. Free: 1. Pro: 5."}, ()),
    "names as in every table": ("<h2>Compare</h2><table><tr><td>Plan</td><td>Price</td></tr><tr><td>Pro</td><td>$10</td></tr></table>", {"Compare: Plan: Pro. Price: $10."}, ()),
    "numbers of seats as names": ("<h2>Prices</h2><table><tr><td>Plan</td><td>5 seats</td><td>10 seats</td></tr><tr><td>Pro</td><td>$50</td><td>$90</td></tr></table>", {"Prices: Plan: Pro. 5 seats: $50. 10 seats: $90."}, ()),
}

PAGES = CROSSED | GLUED | BOTH | HIDDEN | ROWS


@pytest.mark.parametrize("kind", PAGES)
def test_a_page_is_read_as_it_is_meant(kind):
    page, wanted, never = PAGES[kind]
    found = lines(page)
    whole = {line.removeprefix("Prices: ") for line in found} | set(found)
    assert wanted <= whole and not [line for line in whole for words in never if words in line], "\n".join(found)
