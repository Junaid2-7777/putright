"""Pages that were once read as the opposite of what they say, or that gave a number nobody had written. All companies, plans and prices here are made up."""
from pathlib import Path

import pytest
from test_price_pages import compare, lines, plans

from putright import webpage
from putright.pages import _cut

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

LISTS = {
    "what a plan does not include": ("<h2>Free plan</h2><p>The Free plan does not include:</p><ul><li>Priority support by phone</li></ul>", {"Free plan: The Free plan does not include: Priority support by phone"}, ("Free plan: Priority",)),
    "what is not refunded": ("<h2>Refunds</h2><p>We do not give refunds for:</p><ul><li>Yearly plans after 30 days</li></ul>", {"Refunds: We do not give refunds for: Yearly plans after 30 days"}, ("Refunds: Yearly",)),
    "what one plan has": ("<h2>Security</h2><p>All plans have two-factor sign-in. The Business plan also has:</p><ul><li>Audit logs kept for 90 days</li></ul>", {"Security: The Business plan also has: Audit logs kept for 90 days"}, ("Security: Audit",)),
    "a denial in the box of a plan": (free("<p>Not included</p><ul><li>SSO</li><li>Priority support by phone</li></ul>"), {"Free: Not included: SSO", "Free: Not included: Priority support by phone"}, ("Free: Priority",)),
    "a label in the box of a plan that denies something else": (free("<p>No credit card required</p><ul><li>Three projects for one person</li></ul>"), {"Free: Three projects for one person"}, ("required: Three",)),
    "a sentence that says nothing about its list": ("<h2>Pro plan</h2><p>The Pro plan includes:</p><ul><li>Audit logs kept for 90 days</li></ul><p>To cancel your plan:</p><ul><li>Open the settings of your account.</li></ul>", {"Pro plan: Audit logs kept for 90 days", "Pro plan: Open the settings of your account."}, ()),
    "a table behind the list": ("<h2>Free plan</h2><p>Not included:</p><ul><li>Priority support by phone</li></ul><table><tr><th>What</th><th>How many</th></tr><tr><td>Seats</td><td>5</td></tr></table>", {"Free plan: What: Seats. How many: 5."}, ()),
    "plans in bold": (
        "<h2>Limits</h2><p><strong>Free plan</strong></p><ul><li>100 requests per hour</li></ul><p><strong>Pro plan</strong></p><ul><li>5,000 requests per hour</li></ul>",
        {"Limits / Free plan: 100 requests per hour", "Limits / Pro plan: 5,000 requests per hour"}, ()),
    "plans in bold over paragraphs": ("<h2>Limits</h2><p><b>Free plan</b></p><p>You can send 100 requests per hour.</p><p><b>Pro plan:</b></p><p>You can send 5,000 requests per hour.</p><h2>Taxes</h2><p>All prices are without tax.</p>",
        {"Limits / Free plan: You can send 100 requests per hour.", "Limits / Pro plan: You can send 5,000 requests per hour.", "Taxes: All prices are without tax."}, ()),
    "plans in plain lines": ("<h2>Limits</h2><p>Free</p><ul><li>100 requests per hour</li></ul><p>Pro plan:</p><ul><li>5,000 requests per hour</li></ul>", {"Limits: Free: 100 requests per hour", "Limits: Pro plan: 5,000 requests per hour"}, ("Limits: 100", "Limits: 5,000")),
    "a card with short features": (
        plans("<h3>Basic</h3><p class='price'>$9</p><p>Email support</p><p>Weekly backups</p>", "<h3>Pro</h3><p class='price'>$29</p><p>Phone support</p><p>Daily backups</p>"), {"Basic: $9", "Pro: $29"}, ("support: $",)),
    "a card with two prices and short features": (plans("<h3>Basic</h3><p>$9 / month</p><p>$90 / year</p><p>Email support</p><p>Weekly backups</p>", "<h3>Pro</h3><p>$29 / month</p><p>$290 / year</p><p>Phone support</p><p>Daily backups</p>"), {"Basic: $9 / month", "Pro: $290 / year"}, ("support: $",)),
    "a price list with each name behind its price": (plans("<h3>Extras</h3><p>$5</p><p>Extra seat</p><p>$2</p><p>Extra storage</p>", "<h3>Pro</h3><p>$29</p>"), {"Extras: Extra seat: $5", "Extras: Extra storage: $2"}, ()),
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



def table(*rows: str, head: str = "th", name: str = "") -> str:
    """Each row is written as "Free | $0". The cells of the first one are marked as names, unless head says "td"."""
    cells = [f"<{(tag := head if not n else 'td')}>" + f"</{tag}><{tag}>".join(row.split(" | ")) + f"</{tag}>" for n, row in enumerate(rows)]
    return f"<table>{name}<tr>{'</tr><tr>'.join(cells)}</tr></table>"


PRICES, COPIES = ("Plan | Price", "Free | $0", "Hobby | $5"), ("Plan | Replicas | RAM", "Free | 1 | 0.5 GB", "Hobby | 6 | 48 GB")
OF_PRICES, OF_COPIES = {"Plan: Free. Price: $0.", "Plan: Hobby. Price: $5."}, {"Plan: Free. Replicas: 1. RAM: 0.5 GB.", "Plan: Hobby. Replicas: 6. RAM: 48 GB."}
two = lambda box, **kind: box.format("Prices", table(*PRICES, **kind)) + box.format("Copies", table(*COPIES, **kind))  # noqa: E731
under = lambda name, lines: {f"{name}: {line}" for line in lines}  # noqa: E731

TABLES = {  # whatever box a table stands in, no cell of it is the name of that box
    "each in a box of the same class": (two("<div class='w'><!--{}-->{}</div>"), OF_PRICES | OF_COPIES, ()),
    "in boxes, without marked names": (two("<div class='w'><!--{}-->{}</div>", head="td"), OF_PRICES | OF_COPIES, ()),
    "in sections and in a list": (two("<section><!--{}-->{}</section>") + "<ul>" + two("<li><!--{}-->{}</li>") + "</ul>", OF_PRICES | OF_COPIES, ()),
    "in a box in a box, with a note below": ("".join(f"<div class='s'><div class='w'>{table(*rows)}</div><p>{note}</p></div>" for rows, note in ((PRICES, "Billed by the month."), (COPIES, "Each copy has its own memory."))),
        OF_PRICES | OF_COPIES | {"Billed by the month.", "Each copy has its own memory."}, ()),
    "in boxes with a name above": (two("<div class='w'><p>{}</p>{}</div>"), under("Prices", OF_PRICES) | under("Copies", OF_COPIES), ()),
    "in boxes with a heading above": (two("<div class='w'><h3>{}</h3>{}</div>"), under("Prices", OF_PRICES) | under("Copies", OF_COPIES), ()),
    "in boxes, each with a caption": ("".join(f"<div class='w'>{table(*rows, name=f'<caption>{name}</caption>')}</div>" for name, rows in (("Prices", PRICES), ("Copies", COPIES))), under("Prices", OF_PRICES) | under("Copies", OF_COPIES), ()),
    "in tabs": ("<div role='tablist'><button role='tab' id='t1' aria-controls='p1' aria-selected='true'>Prices</button><button role='tab' id='t2' aria-controls='p2'>Copies</button></div>"
        f"<div role='tabpanel' id='p1' aria-labelledby='t1'>{table(*PRICES)}</div><div role='tabpanel' id='p2' aria-labelledby='t2' hidden>{table(*COPIES)}</div>", under("Prices", OF_PRICES) | under("Copies", OF_COPIES), ()),
    "made of boxes with roles": ("".join("<div class='w'><div role='table'>" + "".join("<div role='row'>" + "".join(f"<span role='{'cell' if n else 'columnheader'}'>{cell}</span>" for cell in row.split(" | ")) + "</div>" for n, row in enumerate(rows)) + "</div></div>" for rows in (PRICES, COPIES)),
        OF_PRICES | OF_COPIES, ()),
    "with a heading in each name": ("".join(f"<div class='w'>{table(' | <h3>Free</h3> | <h3>Pro</h3>', *rows)}</div>" for rows in (("Price | $0 | $20", "Seats | 1 | 5"), ("Support | Forum | Mail", "Logs | 1 day | 7 days"))),
        {"Price. Free: $0. Pro: $20.", "Logs. Free: 1 day. Pro: 7 days."}, ("Free: Price", "Free: Logs")),
    "in the box of a plan": (plans(*(f"<div class='n'>{name}</div><div class='p'>{price} a month</div>{table(f'Memory | {memory}', f'Disk | {disk}', head='td')}" for name, price, memory, disk in (("Hobby", "$5", "8 GB", "5 GB"), ("Pro", "$20", "32 GB", "50 GB")))),
        {"Hobby: $5 a month", "Hobby: Memory: 8 GB.", "Pro: $20 a month", "Pro: Disk: 50 GB."}, ()),
    "around the boxes of plans": (table("What | Plans", f"Price | {plans('<p>Hobby</p><p>$5 a month</p>', '<p>Pro</p><p>$20 a month</p>')}", "Taxes | They are extra"), {"What: Price. Plans: Hobby: $5 a month; Pro: $20 a month."}, ()),
    "with its name in a heading below": (two("<div class='w'>{1}<h3>{0}</h3></div>"), under("Prices", OF_PRICES) | under("Copies", OF_COPIES), ()),
    "in a box that scrolls, with a short name below": (two("<div class='w'><div class='scroll'>{1}</div><p>{0}</p></div>"), under("Prices", OF_PRICES) | under("Copies", OF_COPIES), ()),
    "in figures": (two("<figure>{1}<figcaption>{0}</figcaption></figure>") + two("<figure><figcaption>{0} of old</figcaption>{1}</figure>"), under("Prices", OF_PRICES) | under("Copies of old", OF_COPIES), ()),
    "with a chapter below, which says nothing about the next table": (two("<div class='w'>{1}<h3>How {0} are paid</h3><p>You pay at the end of each month.</p></div>"),
        OF_PRICES | OF_COPIES | {"How Prices are paid: You pay at the end of each month."}, ("paid: Plan",)),
    "with a list of one plan below": ("".join(f"<div class='w'>{table(*PRICES)}<h3>More</h3><p>{name}</p><ul><li>{n} files a day</li></ul></div>" for name, n in (("Free plan", 10), ("Hobby plan", 90))),
        OF_PRICES | {"More: Free plan: 10 files a day", "More: Hobby plan: 90 files a day"}, ()),
    "in tabs, with a chapter below": ("<div role='tablist'><button role='tab' id='t1' aria-controls='p1' aria-selected='true'>Prices</button><button role='tab' id='t2' aria-controls='p2'>Copies</button></div>"
        + "".join(f"<div role='tabpanel' id='p{n}' aria-labelledby='t{n}'>{table(*rows)}<h3>More</h3><p>You pay at the end.</p></div>" for n, rows in ((1, PRICES), (2, COPIES))), under("Prices", OF_PRICES) | under("Copies", OF_COPIES), ("More: Plan",)),
    "with the name of the next table below": (f"<div class='w'>{table(*PRICES)}<h3>Copies</h3></div><div class='w'>{table(*COPIES)}</div>", OF_PRICES | under("Copies", OF_COPIES), ("Copies: Plan: Free. Price",)),
    "around a box that opens": (table("What | Limit", "Storage | <details><summary>Free plan</summary>10 GB per user</details>", "Logs | 7 days"), {"What: Storage. Limit: Free plan; 10 GB per user."}, ()),
}

empty = "<thead><tr><th></th><th></th><th></th></tr></thead>"
NO_HEAD = {  # which row holds the names, if the page does not mark it? A fact taken for a name goes wrong in every row below it
    "facts in words and numbers": (table("Support | Community forum", "Memory | 8 GB", "Region | Any", head="td"), {"Support: Community forum.", "Memory: 8 GB.", "Region: Any."}, ()),
    "a fact in words above values": (table("Support | Community forum", "Memory | 8 GB", "Disk | 5 GB", head="td"), {"Support: Community forum.", "Memory: 8 GB.", "Disk: 5 GB."}, ()),
    "facts in the box of a plan": (plans(*(f"<h3>{name}</h3><p>{price} a month</p>{table(f'Support | {how}', f'Memory | {memory}', head='td')}" for name, price, how, memory in (("Hobby", "$5", "Forum", "8 GB"), ("Pro", "$20", "Mail", "32 GB")))),
        {"Hobby: Support: Forum.", "Hobby: Memory: 8 GB.", "Pro: Support: Mail.", "Pro: Memory: 32 GB."}, ()),
    "a fact that ends like the name of a column": ("".join(table(row, "Seats | 5", head="td") for row in ("Billing | Flat rate", "Setup | No fee", "Storage | Object storage", "Region | Any")), {"Billing: Flat rate.", "Setup: No fee.", "Storage: Object storage.", "Region: Any.", "Seats: 5."}, ()),
    "a plan with words above plans with prices": (table("Free | Community support", "Hobby | $5 a month", head="td"), {"Free: Community support.", "Hobby: $5 a month."}, ()),
    "names of two columns": (table("Resource | Limit", "Memory | 8 GB", head="td") + table("File type | Max file size", "Pictures | 5 MB", head="td") + table("Region | Price per month", "US | $1", head="td") + table("Status | Meaning", "Active | It runs", head="td"),
        {"Resource: Memory. Limit: 8 GB.", "File type: Pictures. Max file size: 5 MB.", "Region: US. Price per month: $1.", "Status: Active. Meaning: It runs."}, ()),
    "all in bold": (table("<b>Support</b> | <b>Forum</b>", "<b>Memory</b> | <b>8 GB</b>", head="td"), {"Support: Forum.", "Memory: 8 GB."}, ()),
    "plans beside each other in one row": (table("<h3>Hobby</h3><p>$5 a month</p><p>8 GB of memory</p> | <h3>Pro</h3><p>$20 a month</p><p>32 GB of memory</p> | <h3>Large</h3><p>Contact us</p>", head="td"), {"Hobby; $5 a month; 8 GB of memory.", "Pro; $20 a month; 32 GB of memory.", "Large; Contact us."}, ("memory: Pro",)),
    "plans beside each other, and below each what it has": (table("<h3>Hobby</h3><p>$5 a month</p> | <h3>Pro</h3><p>$20 a month</p>", "8 GB of memory | 32 GB of memory", head="td"), {"Hobby: $5 a month", "Pro: $20 a month", "Hobby: 8 GB of memory. Pro: 32 GB of memory."}, ()),
    "plans in short words": (table("Free | Small apps", "Hobby | One person", head="td"), {"Free: Small apps.", "Hobby: One person."}, ()),
    "names in bold": (table("<b>Plan</b> | <b>Support</b>", "Free | Forum", "Hobby | Mail", head="td"), {"Plan: Free. Support: Forum.", "Plan: Hobby. Support: Mail."}, ()),
    "facts with their names in bold": (table("<b>Free</b> | Small apps", "<b>Hobby</b> | One person", head="td"), {"Free: Small apps.", "Hobby: One person."}, ()),
    "names over values, a price on request and no limit": (table("Plan | Seats", "Free | 1", "Hobby | Unlimited", head="td") + table("Plan | Price", "Free | $0", "Large | Custom", "Huge | Contact us", head="td"), {"Plan: Hobby. Seats: Unlimited.", "Plan: Large. Price: Custom.", "Plan: Huge. Price: Contact us."}, ()),
    "a no in the first row": (table("Free | Forum | No", "Pro | Mail | Yes", head="td"), {"Free: Forum. No.", "Pro: Mail. Yes."}, ()),
    "names over yes and no": (table("Plan | Support | Backups", "Free | Forum | No", "Pro | Mail | Yes", head="td"), {"Plan: Free. Support: Forum. Backups: No."}, ()),
    "sentences in the first row": (table("Free | For small apps that can sleep, with 5 hours of help in each month | Forum", "Pro | For people who build alone and want to show what they made | Mail", head="td"),
        {"Free: For small apps that can sleep, with 5 hours of help in each month. Forum."}, ()),
    "an empty head": (table("<b>Free</b> | For small apps, with $5 of usage in each month. See the page about it", "<b>Hobby</b> | For people who build alone", head="td", name=empty.replace("<th></th>", "", 1)),
        {"Free: For small apps, with $5 of usage in each month. See the page about it.", "Hobby: For people who build alone."}, ()),
    "an empty head over names": (table(" | Free | Pro", "Seats | 1 | 5", head="td", name=empty), {"Seats. Free: 1. Pro: 5."}, ()),
    "an empty cell over the name of a plan": (table(" | Free", "Seats | 1", "Disk | 5 GB", head="td"), {"Seats. Free: 1.", "Disk. Free: 5 GB."}, ()),
    "one row alone": (table("Support | In the forum only", head="td") + "<p>Prices are without tax.</p>" + table("Deleted projects are kept for a week.", head="td"), {"Support: In the forum only.", "Deleted projects are kept for a week."}, ()),
}

PAGES = CROSSED | GLUED | BOTH | HIDDEN | LISTS | ROWS | TABLES | NO_HEAD


@pytest.mark.parametrize("kind", PAGES)
def test_a_page_is_read_as_it_is_meant(kind):
    page, wanted, never = PAGES[kind]
    found = lines(page)
    whole = {line.removeprefix("Prices: ") for line in found} | set(found)
    assert wanted <= whole and not [line for line in whole for words in never if words in line], "\n".join(found)


def test_plans_in_bold_and_crosses_in_markdown():
    text = "# Limits\n\n**Free plan**\n\n- 100 requests per hour\n- \u274c Support by phone\n\n**Pro plan**\n\n- 5,000 requests per hour\n\n# Price\n\n| Price | $29 |\n|---|---|\n| Seats | 5 |\n"
    assert {f"{s.under}: {s.text}" for s in _cut(text, Path())} >= {
        "Limits / Free plan: 100 requests per hour", "Limits / Free plan: Not included: \u274c Support by phone", "Limits / Pro plan: 5,000 requests per hour", "Price: Price: $29.", "Price: Seats: 5."}  # fmt: skip


@pytest.mark.parametrize(
    ("page", "why"),
    [
        ("<title>404 | Kite</title><h1>404</h1><p>Page not found. It may have moved.</p>", "error message"),
        ("<title>Kite</title><p>We are having trouble loading this page. Please try again in a few minutes.</p>", "error message"),
        ("<title>Just a moment...</title><h1>kite.example</h1><p>Verifying you are human. This may take a few seconds.</p>", "check for robots"),
        ("<head><meta http-equiv='refresh' content='0; url=/plans'></head><p>Redirecting to /plans</p>", "to another address, /plans"),
        ("<title>404 errors</title><h1>What a 404 means</h1><p>The server sends 404 if there is no page. We keep a page for 30 days.</p>", ""),
        ("<title>Limits</title><h1>Limits</h1><p>You can send 100 requests per hour. If you pass that limit, try again later.</p>", ""),
        ("<title>Limits</title><h1>Limits</h1><p>If a page does not load, try again in 5 minutes. A free account can send 100 requests per hour.</p>", ""),
    ],
)
def test_an_error_page_is_no_source(page, why):
    said = webpage.read(f"<html><body>{page}</body></html>").no_source()
    assert why in said if why else not said
