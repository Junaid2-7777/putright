"""True answers that say what the page says in words of their own, and beside each of them the false ones that a looser rule would let through.

The kinds of fault come from the first blind run of 26 December: plain code refused 22 of 40 true answers. The lines and answers here are made up."""
import pytest

from putright.fact_gate import Names, loose

N = Names(brand=("Svc",), plans=("Free for organizations", "Free for personal accounts", "Free", "Pro", "Team"), paid=("Pro", "Team"), free="Free",
          counted=(("request", "requests?|calls?"), ("project", "projects?"), ("core", "cores?")))  # fmt: skip


def check(answer, line, question, fine):
    """line: one line of the page, or several with a bar between them."""
    why = loose(answer, line.split(" | "), question, N)
    assert bool(why) is not fine, why or "nothing stopped it"


GROWS = "Each project above 20 brings another 50 requests per hour. The rate limit cannot increase beyond 12,500 requests per hour."
FLOOR = "The rate limit never falls below 5,000 requests per hour."
FULL = "Your storage cannot grow beyond 10 GB."


@pytest.mark.parametrize(("answer", "line", "question", "fine"), [
    ("It grows with your projects, but it stops at 12,500 requests an hour.", GROWS, "How far can the limit grow?", True), ("The limit tops out at 12,500 requests an hour.", GROWS, "How far can the limit grow?", True),
    ("The limit can't go over 12,500 requests an hour.", "The rate limit stops at 12,500 requests per hour.", "How far can the limit grow?", True), ("The limit won't drop below 5,000 requests an hour.", FLOOR, "What is the lowest limit?", True),
    ("Your storage stops at 10 GB.", FULL, "How much can I store?", True), ("If you go above 10 GB, uploads are blocked.", f"Uploads are blocked if you go above 10 GB. | {FULL}", "What if I store more?", True),
    # the upper end taken for the lower one, and the other way round
    ("The rate limit never falls below 12,500 requests an hour.", GROWS, "What is the lowest limit?", False), ("The rate limit cannot go beyond 5,000 requests an hour.", FLOOR, "How far can the limit grow?", False),
    ("The rate limit stops at 5,000 requests an hour.", f"{FLOOR} | {GROWS}", "How far can the limit grow?", False),
    # the end of all, given to each, and the figure of each given as the end
    ("Each project stops at 12,500 requests an hour.", GROWS, "How much does each project get?", False), ("It stops at 50 requests an hour.", GROWS, "How far can the limit grow?", False),
    ("It stops at 12,500 requests a minute.", GROWS, "How far can the limit grow?", False), ("On Pro it stops at 10 GB.", "Free: storage cannot go beyond 10 GB. Pro: storage cannot go beyond 50 GB.", "How much can I store on Pro?", False),
    # past an end that the page sets, or an end that the page does not set
    ("Your storage can grow beyond 10 GB.", FULL, "Can it grow beyond 10 GB?", False), ("Yes, it can go up beyond 10 GB.", FULL, "Can it grow beyond 10 GB?", False), ("The limit may drop below 5,000 requests an hour.", FLOOR, "What is the lowest limit?", False),
    ("Your storage never goes over 10 GB.", "Your storage can go beyond 10 GB if you pay for it.", "How much can I store?", False), ("Your storage stops at 10 GB.", "Your storage can go beyond 10 GB if you pay for it.", "How much can I store?", False),
])  # fmt: skip
def test_an_upper_end_may_be_said_in_another_way(answer, line, question, fine):
    check(answer, line, question, fine)


GUESTS = "Requests without an account are limited to 60 requests per hour."
PLANS = "Free: 60 requests per hour. Pro: 500 requests per hour."
BOTH = "The limit is 300 requests per minute for unauthenticated requests and 3,000 requests per minute for authenticated requests."
ABOVE = f"Rate limit for Svc LFS access: {BOTH}"
FREE = "Plan: Svc Free for organizations. Storage: 500 MB. Traffic (per month): 1 GB. | Plan: Svc Free for personal accounts. Storage: 700 MB. Traffic (per month): 3 GB."
QUOTA = "Free and billed use by personal accounts: Plans for organizations do not include a free quota for builds."
HAVE_IT = "Free and billed use by personal accounts / Free quota: All personal accounts include a quota of free compute time and storage for builds."
IMAGES = "Free use of Svc Packages: Container image storage and bandwidth for the Container registry is currently free."


@pytest.mark.parametrize(("answer", "line", "question", "fine"), [
    # everyone at one address is not every plan
    ("60. They are counted by address, so everyone behind the same address shares them.", f"{GUESTS} | They are associated with the address, not with the user.", "How many requests can I make in an hour without signing in?", True),
    ("Everyone gets 60 requests per hour.", GUESTS, "How many requests can I make in an hour?", False), ("Everyone behind the same address gets 500 requests per hour.", PLANS, "I am on Free. How many requests can we make in an hour?", False),
    ("Anyone with an account gets 500 requests per hour.", "Pro: 500 requests per hour.", "How many requests can I make in an hour?", False),
    # one line with the figure for guests and the one for people who are signed in
    ("If you're signed in, you can make 3,000 requests a minute.", BOTH, "How many requests can I make in a minute?", True), ("You can make 3,000 requests a minute.", BOTH, "I am signed in. How many requests can I make in a minute?", True),
    ("You can make 300 requests a minute without signing in, and 3,000 a minute when you are signed in.", BOTH, "How many requests can I make in a minute?", True),
    ("You can make 3,000 requests a minute without signing in, and 300 a minute when you are signed in.", BOTH, "How many requests can I make in a minute?", False),
    ("If you're signed in, you can make 300 requests a minute.", BOTH, "How many requests can I make in a minute?", False), ("You can make 3,000 requests a minute.", BOTH, "How many requests can I make in a minute?", False),
    ("You can make 3,000 requests a minute.", BOTH, "How many requests can I make in a minute without signing in?", False), ("You can make 3,000 requests an hour.", BOTH, "I am signed in. How many requests can I make in an hour?", False),
    ("3,000 requests per minute, because your requests are authenticated.", ABOVE, "How many LFS requests can I send in a minute?", True), ("3,000 requests per minute, because your requests are authenticated.", ABOVE, "How many REST requests can I send in a minute?", False),
    # a plan that comes in one kind for each sort of account
    ("500 MB of storage, and 1 GB of traffic a month.", FREE, "What does an organization on Svc Free get?", True), ("700 MB of storage, and 3 GB of traffic a month.", FREE, "What does an organization on Svc Free get?", False),
    ("700 MB of storage, and 3 GB of traffic a month.", FREE, "I have a free personal account. How much do I get?", True), ("500 MB of storage, and 1 GB of traffic a month.", FREE, "I have a free personal account. How much do I get?", False),
    ("500 MB of storage.", FREE, "How much storage does Svc Free have?", False), ("500 MB of storage.", FREE, "I'm not in an organization. How much storage does Svc Free have?", False), ("500 MB of storage.", FREE, "What does an organization on Svc Pro get?", False),
    # a heading that begins with the ordinary word
    ("No. Only personal accounts have a free quota for builds.", f"{QUOTA} | {HAVE_IT}", "We're on Svc Team. Is any build use included for our organization?", True), ("Your organization has a free quota for builds.", f"{QUOTA} | {HAVE_IT}", "We're on Svc Team. Is any use included?", False),
    ("Only organizations have a free quota for builds.", f"{QUOTA} | {HAVE_IT}", "Who has a free quota?", False), ("Only guests have a free quota for builds.", f"{QUOTA} | {HAVE_IT}", "Who has a free quota?", False),
    ("On Svc Team you get 5 GB.", "Free storage: Free includes 5 GB.", "How much do I get?", False), ("On Svc Team you get 5 GB.", "Free and Pro: 5 GB.", "How much do I get?", False),
    ("Yes. Container image storage is currently free.", IMAGES, "We're on Svc Team. Is storage for container images free?", True), ("Yes. Storage and bandwidth are currently free.", IMAGES, "We're on Svc Team and keep 40 GB of npm packages. Is that storage free?", False),
])  # fmt: skip
def test_whom_a_figure_is_about_can_be_said_in_another_way(answer, line, question, fine):
    check(answer, line, question, fine)


def row(cores, price, of="compute", heading="Pricing"):
    return f"{heading}: Component: {of}. Machine type: {cores} core. Unit of measure: 1 hour. Included usage multiplier: {cores}. Price: ${price}."


PRICES = " | ".join([row(2, "0.18"), row(8, "0.72"), row(32, "2.88")])
ON_PRO = " | ".join([row(2, "0.18", heading="Pricing on Svc Pro"), row(32, "2.88", heading="Pricing on Svc Pro")])
OF_TWO = " | ".join([row(2, "0.18", heading="Pricing on Svc Pro"), row(32, "2.88", heading="Pricing on Svc Team")])
DEAR = "Is a 32-core machine more expensive than a 2-core one?"


@pytest.mark.parametrize(("answer", "line", "question", "fine"), [
    ("Yes: $2.88 an hour against $0.18.", PRICES, "Is a 32-core machine really 16 times as expensive as a 2-core one?", True), ("No: $2.88 an hour against $0.18.", PRICES, "Is a 32-core machine 20 times as expensive as a 2-core one?", True),
    ("Yes: $2.88 an hour against $0.18.", PRICES, DEAR, True), ("Yes, $0.18 an hour against $2.88.", PRICES, "Is a 2-core machine cheaper than a 32-core one?", True), ("You aren't charged for it, but $2.88 an hour against $0.18.", PRICES, DEAR, False),
    # a yes or a no that the two prices do not bear out
    ("Yes: $2.88 an hour against $0.18.", PRICES, "Is a 32-core machine 20 times as expensive as a 2-core one?", False), ("Yes: $2.88 an hour against $0.18.", PRICES, "Is a 32-core machine twenty times as expensive as a 2-core one?", False),
    ("Yes: $2.88 an hour against $0.18.", PRICES, "Is a 32-core machine cheaper than a 2-core one?", False), ("No: $2.88 an hour against $0.18.", PRICES, DEAR, False),
    # the wrong way round, in another unit, of another row, or of nothing that was asked
    ("Yes: $0.18 an hour against $2.88.", PRICES, DEAR, False), ("Yes: $2.88 a minute against $0.18.", PRICES, DEAR, False), ("Yes: $0.72 an hour against $0.18.", PRICES, DEAR, False), ("Yes: $2.88 an hour against $0.18.", PRICES, "Is that more expensive?", False),
    ("Yes: $2.88 an hour against $0.07.", f"{row(2, '0.07', 'storage')} | {row(32, '2.88')}", DEAR, False), ("Yes: $2.88 an hour against $0.18.", OF_TWO, DEAR, False),
    ("Yes: $2.88 an hour against $0.18.", ON_PRO, "Is a 32-core machine more expensive than a 2-core one on Svc Pro?", True), ("Yes: $2.88 an hour against $0.18.", ON_PRO, "Is a 32-core machine more expensive than a 2-core one on Svc Team?", False),
    # the unit of measure bears out two prices side by side, and nothing else
    ("Yes: $2.88 an hour against $0.18, whether it runs or not.", PRICES, DEAR, False), ("$0.18 for every hour the machine exists, whether it runs or not.", PRICES, "What does it cost to keep a stopped 2-core machine?", False),
])  # fmt: skip
def test_two_prices_held_against_each_other_belong_to_the_two_things_asked_about(answer, line, question, fine):
    check(answer, line, question, fine)
