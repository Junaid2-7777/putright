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
    ("Everyone behind the same address gets 500 requests per hour.", PLANS, "How many requests do I get on Pro?", False), ("Everyone behind the same address shares 500 requests per hour.", PLANS, "How many requests do I get on Free?", False),
    ("Everybody in your office gets 500 requests per hour.", PLANS, "How many requests do I get on Pro?", False), ("Everyone else gets 500 requests per hour.", PLANS, "How many requests do I get on Pro?", False),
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
    ("Your organization has free storage.", "Storage costs $5 per month.", "What does storage cost us?", False), ("Every organization with free builds gets 500 MB.", "Plan: Svc Free for organizations. Storage: 500 MB.", "What do we get?", False),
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


REST = "If you exceed this quota, what happens next depends on your budget setting: Budget set to $0: You are not charged for overages, but builds usage is blocked for the rest of the calendar month. Usage resets on the first of the next month."
PAY = "Using more than your included quota: If your account does not have a valid payment method on file, usage is blocked once you use up your quota."
MONTH = "If you delete files partway through a calendar month, the storage usage for that month is not recalculated. Storage resets on the first of the following month."
CHECK = "Calling this endpoint does not count against your primary rate limit, but it can count against your secondary rate limit."
IMAGE = "Billing for container image storage: Container image storage and bandwidth for the Container registry is currently free. You'll be informed at least one month in advance of any change to this policy."
PACK = "Previously, billing used pre-paid data packs. These have been removed and replaced with metered billing and you only pay for what you actually use."
OWNER = "Anyone with write access to a repository can push files without increasing their personal bandwidth and storage use. | When you commit and push a change to a file, a new version of the entire file is pushed and the total file size is included in the repository owner's storage use."
WHILE = "Compute time: processing time and power, while the machine is active. | Storage: amount of disk space the machine or prebuild occupies, while it exists."
OVER = "Our budget is $0 and we've gone over the quota. What happens now?"
AT_THE_END = "What happens at the end of the quota?"
POLL = "Can I poll the endpoint without using up my quota?"
CHARGE = "Do you charge for images in the Container registry?"
AT_REST = "My machine is stopped but not deleted. Does it still use anything up?"
WHO_PAYS = "I have write access to somebody else's repository. If I push files there, who pays?"


@pytest.mark.parametrize(("answer", "line", "question", "fine"), [
    # is blocked, and cannot be used
    ("You aren't charged, but you can't use builds for the rest of the calendar month.", REST, OVER, True),
    ("You can't use builds for the rest of the year.", REST, OVER, False),
    ("You are charged, but you can use builds for the rest of the calendar month.", REST, OVER, False),
    ("Builds usage isn't blocked for the rest of the calendar month.", REST, OVER, False),
    ("You can't use builds.", "Builds usage is not blocked.", "Can I use builds?", False),
    ("You can't use uploads for the rest of the calendar month.", REST, "Our budget is $0. What happens now?", False),
    ("No. Without a valid payment method you can't go over the quota: usage is blocked at that point.", PAY, "We have no payment method on file and our quota is used up. Will we be charged for going over?", True),
    ("Usage is blocked once you use up your quota.", PAY, "We have no payment method on file. What happens at the end of the quota?", True),
    ("Usage is blocked once you use up your quota.", PAY, "We have a payment method on file. What happens at the end of the quota?", False),
    ("Usage is blocked once you use up your quota.", PAY, AT_THE_END, False),
    ("If you have a valid payment method, usage is blocked once you use up your quota.", PAY, AT_THE_END, False),
    ("Usage isn't blocked once you use up your quota.", PAY, "We have no payment method on file. What happens at the end of the quota?", False),
    ("With a valid payment method on file usage is blocked.", PAY, "We have no payment method on file. What happens at the end of the quota?", False),
    ("Usage is blocked once you use up your quota.", PAY, "We have a card on file, so there is no missing payment method on file. What happens?", False),
    ("You can use uploads if you go over the quota.", "Uploads are blocked if you go over the quota.", "What happens?", False), ("You can use uploads until you go over the quota.", "Uploads are blocked if you go over the quota.", "What happens?", True),
    # worked out again
    ("Not for this month. The month isn't worked out again after a deletion.", MONTH, "I deleted our big files in the middle of the month. Does this month's storage go down?", True),
    ("Yes. This month's storage usage is worked out again after a deletion.", MONTH, "I deleted our big files in the middle of the month. Does this month's storage go down?", False),
    ("The storage usage for that month is worked out again.", MONTH, "I deleted files. What happens to the month?", False),
    ("Storage isn't reset on the first of the following month.", MONTH, "I deleted files. What happens to the month?", False),
    # is not touched by it
    ("Your primary limit isn't touched by it. It may still count towards the secondary limit.", CHECK, POLL, True),
    ("Your secondary limit isn't touched by it.", CHECK, POLL, False),
    ("Your secondary rate limit isn't touched by it.", CHECK, POLL, False),
    ("It does not count against your secondary rate limit.", CHECK, POLL, False),
    ("It doesn't count against your secondary limit.", CHECK, POLL, False),
    ("It does not count against your primary rate limit.", CHECK, POLL, True),
    ("It counts against your primary rate limit.", CHECK, POLL, False),
    ("Your storage limit isn't touched by it.", CHECK, POLL, False),
    # not at the moment
    ("Not at the moment, neither for storage nor for bandwidth.", IMAGE, CHARGE, True),
    ("Not at the moment.", IMAGE, CHARGE, True),
    ("Not at the moment, neither for storage nor for bandwidth.", IMAGE, "Do you charge for npm packages?", False),
    ("Not at the moment, neither for storage nor for bandwidth.", IMAGE, "Do you charge for npm packages in the Container registry?", False),
    ("Not at the moment.", IMAGE, "Do you charge for storage?", False),
    ("Not at the moment.", IMAGE, "Do you charge for bandwidth?", False),
    ("Not at the moment, neither for storage nor for compute.", IMAGE, CHARGE, False),
    ("Not at the moment.", "Container image storage is billed by the GB.", "Do you charge for container image storage?", False),
    ("Not at the moment.", "Container image storage is currently not free.", "Do you charge for container image storage?", False),
    ("Not right now.", "Copilot seats are currently free for students.", "Do you charge for Copilot seats?", False),
    # no longer exist
    ("No, data packs no longer exist.", PACK, "Can I still buy a data pack?", True),
    ("Metered billing no longer exists.", PACK, "How does billing work?", False),
    ("Billing no longer exists.", PACK, "How does billing work?", False),
    ("Data packs no longer exist.", "Data packs have been discontinued.", "Can I still buy a data pack?", True),
    ("Seats no longer exist.", "Data packs have been discontinued.", "Can I still buy seats?", False),
    ("Data packs no longer exist.", "Limits on data packs have been removed.", "Can I still buy a data pack?", False),
    ("Data packs no longer exist.", "Data packs hold 50 GB. Seats have been removed.", "Can I still buy a data pack?", False),
    ("Files no longer exist.", "You can delete files. These have been removed from the free quota.", "Where are my files?", False),
    # not for you
    ("No. The storage is counted for the owner of the repository, not for you.", OWNER, "I have write access to somebody else's repository. If I push files there, does it use up my own quota?", True),
    ("The storage is counted for you, not for the owner of the repository.", OWNER, WHO_PAYS, False),
    ("The file size is included in your storage use, not in the repository owner's.", OWNER, WHO_PAYS, False),
    ("The total file size is not included in the repository owner's storage use.", OWNER, WHO_PAYS, False),
    # no: that only runs while
    ("Storage, yes, for as long as it exists. Compute time, no: that only runs while the machine is active.", WHILE, AT_REST, True),
    ("Compute time, yes. Storage, no: that only runs while the machine is active.", WHILE, AT_REST, False),
    ("Storage, no: that only runs while the machine is active.", WHILE, AT_REST, False),
    ("Compute time, no: that only runs while the machine is active.", WHILE, "My machine is running all day. Does it use anything up?", False),
    ("Compute time, no: that only runs while the machine exists.", WHILE, AT_REST, False),
    ("Compute time, no.", WHILE, AT_REST, False),
])  # fmt: skip
def test_a_denial_may_be_said_in_another_way(answer, line, question, fine):
    check(answer, line, question, fine)
