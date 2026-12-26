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
