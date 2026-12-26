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


# What the first reading of other words let through. Each false answer here was refused before there was any, and each true one shows that the class is read and not the case.
EXTRA = "Plan: Svc Pro. Storage: 10 GB included. Each extra GB: $0.10 per month."
WARNED = "We warn you when you have used 8 GB of your storage limit."
RAISED = "Limit: Requests per call. Svc Free: 50. Svc Pro: 10,000 (up to 10M)."
DAILY = "Accounts on the Svc Free plan have a daily request limit of 100,000 requests."


@pytest.mark.parametrize(("line", "question", "answer", "fine"), [
    ("Svc Free: storage limit 10 GB.", "How much can I store on Free?", "On Free your storage stops at 10 GB.", True), (RAISED, "How many requests per call on Free?", "On Svc Free you can't go over 50 requests per call.", True), (DAILY, "How many requests on Free?", "Svc Free can't go over 100,000 requests a day.", True),
    ("A trial lasts 14 days.", "How long is the trial?", "The trial stops at 14 days.", True), ("Uploads stop at 100 MB. Downloads stop at 1 GB.", "How big can an upload be?", "Uploads can't go over 100 MB.", True),
    # a price, what is included, where it starts, what is usual, and when a warning comes are no upper ends
    ("Plan: Svc Pro. Price: $9 per month.", "Will Pro get dearer?", "The price won't rise above $9 a month.", False), (EXTRA, "How much can I store on Pro?", "On Pro your storage stops at 10 GB.", False), (EXTRA, "How much can I store on Pro?", "On Pro storage never goes over 10 GB.", False),
    ("Storage starts at 10 GB.", "How much can I store?", "Your storage tops out at 10 GB.", False), ("On average, a project uses 10 GB.", "How big can a project get?", "A project tops out at 10 GB.", False), (WARNED, "How much can I store?", "Your storage can't go beyond 8 GB.", False),
    ("Extra storage costs $0.10 per GB beyond 10 GB.", "How much can I store?", "Your storage can't go beyond 10 GB.", False), (RAISED, "How many requests per call on Pro?", "On Svc Pro you can't go over 10,000 requests per call.", False),
    ("Rate limit: 100 requests per second, with bursts of 200.", "How fast can I send?", "It never goes over 100 requests a second.", False), ("The limit for new accounts is 5 projects during the first month.", "How many projects?", "You can never go over 5 projects.", False),
    # nor does an upper end say where it starts, or that it will never be another one
    ("The rate limit cannot increase beyond 12,500 requests per hour.", "What do I get?", "It starts at 12,500 requests an hour.", False), ("The rate limit cannot increase beyond 12,500 requests per hour.", "What do I get?", "The minimum is 12,500 requests an hour.", False),
    (DAILY, "Will that change?", "The daily limit on Svc Free will never rise above 100,000 requests.", False),
])  # fmt: skip
def test_not_every_figure_is_an_upper_end(line, question, answer, fine):
    check(answer, line, question, fine)


NO_CARD = "If you have no card on file, builds are stopped when you reach your limit."
STOPPED = "Builds are stopped when you reach your limit."
FAILS = "If your payment fails: uploads are blocked for the rest of the month."
NO_UPLOADS = "You can't use uploads for the rest of the month."
OPEN = "Builds usage is not blocked for the rest of the month."
TOTAL = "The daily total is not recalculated when a build is cancelled."
HEADERS = "Open connections: Once the headers arrive for a connection, it no longer counts toward your connection limit."


@pytest.mark.parametrize(("line", "question", "answer", "fine"), [
    # the case in which it is blocked has to be the one of whoever asks
    (REST, "Our budget is $50 and we are over the quota. What now?", "You can't use builds for the rest of the calendar month.", False), (REST, "Our budget is $0 and we are within the quota. What now?", "You can't use builds for the rest of the calendar month.", False),
    (FAILS, "My payment fails. Can I use uploads?", NO_UPLOADS, True), (FAILS, "Can I use uploads?", NO_UPLOADS, False), (FAILS, "My payment went through. Can I use uploads?", NO_UPLOADS, False),
    (OPEN, "Can I use builds?", "You can use builds for the rest of the month.", True), (OPEN, "Can I use builds?", "You can't use builds for the rest of the month.", False), ("Logins are disabled for suspended members.", "Can members log in?", "You can't use logins for members.", False),
    # a "not" in the question need not say that they have none
    (NO_CARD, "We have no card on file. What happens at the limit?", STOPPED, True), (NO_CARD, "I haven't added a card on file yet. What happens at the limit?", STOPPED, True), (NO_CARD, "I can't remove my card on file. What happens at the limit?", STOPPED, False),
    (NO_CARD, "Isn't our card on file enough? What happens at the limit?", STOPPED, False), (NO_CARD, "I pay without delay by the card on file. What happens at the limit?", STOPPED, False), (NO_CARD, "My friend has no card on file, but I do. What happens at the limit?", STOPPED, False),
    (NO_CARD, "We had no card on file, but now we have a card on file. What happens at the limit?", STOPPED, False),
    # which sum stays, and when
    (TOTAL, "I cancelled a build. What of the total?", "The daily total isn't worked out again.", True), (TOTAL, "What of my limit?", "Your limit isn't worked out again.", False), (TOTAL, "I cancelled a build. What of the price?", "The price isn't calculated anew when a build is cancelled.", False),
    (MONTH, "I deleted files. What about next month?", "The following month isn't worked out again.", False), (MONTH, "I added files. What about this month?", "The storage usage isn't worked out again when you add files.", False), (MONTH, "I deleted files. What about this month?", "Storage usage is never worked out again.", False),
    # which limit it does not count against, and when
    (CHECK, POLL, "Your rate limit isn't affected by it.", False), (CHECK, POLL, "Your quota isn't used up by it.", False), (HEADERS, "Does a connection still count once the headers arrive?", "Your connection limit isn't touched by it.", True), (HEADERS, "Does an open connection count?", "Your connection limit isn't touched by it.", False),
    ("Cancelled builds do not count against your build quota.", "I cancelled a build. Does it count?", "Your build quota isn't touched by it.", True), ("Failed builds count against your build quota, but cancelled builds do not count against your build quota.", "Do failed builds count?", "Your build quota isn't touched by them.", False),
    ("Cancelled builds do not count against your build quota.", "Do builds count?", "Your build quota isn't touched by them.", False), ("Requests that return 304 do not count against your hourly limit.", "My request returned 500. Does it count?", "Your hourly limit isn't touched by it.", False),
    ("Test events do not count against your event quota on Svc Team.", "I'm on Pro. Do test events count?", "Your event quota isn't touched by them.", False), ("Empty commits do not count against your push limit, except on weekends.", "Do empty commits on weekends count?", "Your push limit isn't touched by them.", False),
    ("You can call the GET /rate_limit endpoint for an overview. Calling this endpoint does not count against your primary rate limit.", "Can I poll GET /rate_limit without using up my quota?", "Your primary limit isn't touched by it.", True),
    ("You can call the GET /rate_limit endpoint for an overview. Calling this endpoint does not count against your primary rate limit.", "Can I poll GET /repos without using up my rate limit?", "Your primary limit isn't touched by it.", False),
    ("The quota is not recalculated when you downgrade in the middle of a month.", "I downgraded in the middle of the month. What of the quota?", "The quota isn't worked out again.", True), ("The quota is not recalculated when you downgrade in the middle of a month.", "I upgraded in the middle of the month. What of the quota?", "The quota isn't worked out again.", False),
    ("Shares are not recalculated on Svc Free.", "I'm on Pro. Are shares recalculated?", "Shares aren't worked out again.", False), ("The invoice for a month is not recalculated if you remove a seat.", "I removed a seat. What of the next invoice?", "No invoice is worked out again.", False),
    # free for now, but only for some, in part, or on a condition
    ("Daily backups are currently free.", "Do you charge for daily backups?", "Not at the moment.", True), ("Daily backups are currently free.", "Do you charge for backups?", "Not at the moment.", False), ("Pro: backups are currently free.", "Do you charge for backups?", "Not at the moment.", False),
    ("For students, extra seats are currently free.", "Do you charge for extra seats?", "Not at the moment.", False), ("If your project is public, backups are currently free.", "Do you charge for backups?", "Not at the moment.", False), ("The first 5 GB of storage are currently free.", "Do you charge for storage?", "Not at the moment.", False),
    ("Alerts are currently free. | Alerts by SMS cost $0.05 each.", "Do you charge for alerts?", "Not at the moment.", False), ("Region Europe: transfer is currently free.", "Do you charge for transfer?", "Not at the moment.", False),
    # taken away from some, or replaced by more of the same
    ("The hourly plan has been discontinued on March 1, 2026.", "Is there an hourly plan?", "The hourly plan no longer exists.", True), ("The free trial of seats has been withdrawn. Seats cost $5.", "Is there a trial?", "The free trial of seats no longer exists.", True),
    ("The free trial of seats has been withdrawn. Seats cost $5.", "Can I buy seats?", "Seats no longer exist.", False), ("Data packs have been removed for new customers.", "Can I still buy a data pack?", "Data packs no longer exist.", False),
    ("Data packs have been replaced with bigger ones.", "Can I still buy a data pack?", "Data packs no longer exist.", False), ("Data packs were removed by mistake and are back.", "Can I still buy a data pack?", "Data packs no longer exist.", False),
    ("Support for PHP 5 has been removed.", "Can I use PHP?", "Support for PHP no longer exists.", False), ("Data packs have been retired. You can still use the ones you have.", "Can I still buy a data pack?", "Data packs no longer exist.", False),
    # whoever asks may be the owner
    ("The upload is counted for the sender.", "I receive files. Is the upload counted for me?", "No. The upload is counted for the sender, not for you.", True), ("The upload is counted for the sender.", "I send a file. Is the upload counted for me?", "No. The upload is counted for the sender, not for you.", False),
    ("The upload is counted for the sender.", "I receive files. Is the download counted for me?", "No. The download is counted for the sender, not for you.", False), ("The upload is counted for the owner and for you.", "Is the upload counted for me?", "The upload is counted for the owner, not for you.", False),
    (OWNER, "I own the repository. If somebody pushes files, does it use up my quota?", "No. The storage is counted for the owner of the repository, not for you.", False), (OWNER, "Somebody pushes files to my repository. Does it use up my storage?", "No. The storage is counted for the owner of the repository, not for you.", False),
    ("Minutes are charged to the owner of the project.", "I start a build in a friend's project. Whose minutes?", "Minutes are charged to the owner of the project, not to you.", True), ("Minutes are charged to the owner of the project.", "A friend starts a build in my project. Whose minutes?", "Minutes are charged to the owner of the project, not to you.", False),
    ("Minutes are charged to the owner of the project.", "Are minutes charged to me?", "Minutes are charged to the owner of the project, not to you.", False), ("Alerts go to the admin of the workspace.", "I am one of the admins. Do I get alerts?", "Alerts go to the admin of the workspace, not to you.", False),
    # and their machine may be running
    (WHILE, "I have not stopped my machine. Does it use anything up?", "Compute time, no: that only runs while the machine is active.", False), (WHILE, "My machine was stopped by mistake and I started it again. What counts?", "Compute time, no: that only runs while the machine is active.", False), (WHILE, "My website is stopped. What does the machine use up?", "Compute time, no: that only runs while the machine is active.", False),
    (WHILE, "My second machine is idle but the first one is busy. Do I use up compute time?", "Compute time, no: that only runs while the machine is active.", False),
])  # fmt: skip
def test_a_denial_holds_in_the_case_that_the_page_names(line, question, answer, fine):
    check(answer, line, question, fine)


ONE_ADDRESS = "Unauthenticated: 60 requests per hour per IP address. | Free: 200 requests per hour."
SIGNED = "The limit is 300 requests per minute for unauthenticated requests and 3,000 requests per minute for authenticated requests"
YES_DEAR = "Yes: $2.88 an hour against $0.18."


@pytest.mark.parametrize(("line", "question", "answer", "fine"), [
    # who shares a limit
    (ONE_ADDRESS, "How many requests can I make without signing in?", "60 requests an hour. Everyone behind the same address shares them.", True), (ONE_ADDRESS, "I'm on Free. How many requests can I make?", "200 requests an hour. Everyone behind the same address shares them.", False),
    (ONE_ADDRESS, "How many requests can I make without signing in?", "60 requests an hour. Everyone in the same company shares them.", False), (PLANS, "I'm on Pro. How many requests do we have?", "500 requests per hour. Anyone on the same network shares them.", False),
    # somebody who is signed in, and the figure of some who are
    (f"{SIGNED}.", "We are signed in. How many requests a minute?", "Up to 3,000 requests a minute.", True), (f"Upload limits: {SIGNED}.", "I'm signed in. How many upload requests a minute?", "3,000 requests a minute.", True),
    (f"{SIGNED}.", "My colleague is signed in and I am not. How many requests a minute?", "3,000 requests a minute.", False), (f"{SIGNED}.", "I forgot to log in. How many requests a minute?", "3,000 requests a minute.", False), (f"{SIGNED}.", "Do I have to be signed in? How many requests a minute?", "3,000 requests a minute.", False),
    (f"{SIGNED} of verified publishers.", "I'm signed in. How many requests a minute?", "3,000 requests a minute.", False), (f"{SIGNED} from the EU.", "I'm signed in. How many requests a minute?", "3,000 requests a minute.", False), (f"{SIGNED} on weekends.", "I'm signed in. How many requests a minute?", "3,000 requests a minute.", False),
    (f"Upload limits: {SIGNED}.", "I'm signed in. How many search requests a minute?", "3,000 requests a minute.", False), ("Unauthenticated users get 60 requests per hour and authenticated enterprise users get 15,000 requests per hour.", "I'm signed in. How many requests an hour?", "15,000 requests an hour.", False),
    # two sorts of account in one question
    (FREE, "My personal account has Svc Free. How much storage do I get?", "700 MB of storage.", True), (FREE, "I have a personal account and am a member of an organization on Svc Free. How much storage do I get myself?", "500 MB of storage.", False),
    (FREE, "I moved my free personal account into an organization. How much storage has the organization?", "700 MB of storage.", False),
    # "Free limits" are those of the plan
    ("Free limits: 60 requests per hour.", "I'm on Free. How many requests an hour?", "60 requests an hour.", True), ("Free limits: 60 requests per hour.", "I'm on Pro. How many requests an hour?", "60 requests an hour.", False), ("Limits / Free quota: 500 MB of storage.", "I'm on Team. How much storage do we have?", "500 MB of storage.", False),
    ("Limits / Free features: You cannot buy more seats.", "I'm on Pro. Can I buy more seats?", "You cannot buy more seats.", False), ("Free and trial accounts: 60 requests per hour.", "I'm on Pro. How many requests an hour?", "60 requests an hour.", False),
    ("Free use for schools: 50 projects.", "We're on Team. How many projects?", "50 projects.", False), ("Free and billed use by students: 5 GB of storage.", "I'm on Team. How much storage?", "5 GB of storage.", False), ("Free or metered plans: 100 projects.", "I'm on Team. How many projects?", "100 projects.", False),
    ("Free use of exports: Exports up to 5 GB are free.", "I'm on Team. Are exports free?", "Exports are free.", False), ("Free use of exports: Exports up to 5 GB are free.", "I'm on Team. Are exports up to 5 GB free?", "Exports up to 5 GB are free.", True),
    # a yes to more than the two prices say
    (PRICES, "Is a 32-core machine twice as expensive as a 2-core one?", "No: $2.88 an hour against $0.18.", True), (PRICES, "Is a 32-core machine only slightly more expensive than a 2-core one?", YES_DEAR, False), (PRICES, "Is a 32-core machine 50% more expensive than a 2-core one?", YES_DEAR, False),
    (PRICES, "Is a 32-core machine as expensive as a 2-core one?", YES_DEAR, False), (PRICES, "Is a 32-core machine more than 16 times as expensive as a 2-core one?", YES_DEAR, False), (PRICES, "Does a 32-core machine cost more than a 2-core one, also when it is stopped?", YES_DEAR, False),
])  # fmt: skip
def test_a_figure_stays_with_the_people_and_the_case_it_was_given_for(line, question, answer, fine):
    check(answer, line, question, fine)
