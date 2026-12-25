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

PAGES = CROSSED


@pytest.mark.parametrize("kind", PAGES)
def test_a_page_is_read_as_it_is_meant(kind):
    page, wanted, never = PAGES[kind]
    found = lines(page)
    whole = {line.removeprefix("Prices: ") for line in found} | set(found)
    assert wanted <= whole and not [line for line in whole for words in never if words in line], "\n".join(found)
