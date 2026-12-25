"""A web page before it is read as text: its boxes, switches, icons and struck-out prices are put into words, and what no visitor can bring into view is taken out.

A pricing page says who a price is for by its place: in the box of a plan, behind a switch, in the column of a table without a <table>. As text alone all of that is lost.
This goes over the tags once and writes it down, so that the reader in pages.py needs to know nothing about boxes.
":::card Pro" begins the box of the plan Pro, and ":::" ends it.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from html.parser import HTMLParser

from .amounts import (
    ASKS,
    CODES,
    MONEY,
    NAME,
    SIGNS,
    amounts,
    are_cents,
    kind_of,
    lines,
    old_prices,
    tidy,
    worth,
)

EMPTY = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
BLOCKS = {"p", "div", "section", "ul", "ol", "li", "table", "tr", "td", "th", "thead", "tbody", "tfoot", "caption", "blockquote", "figure", "main", "article", "aside", "header", "footer", "details", "summary",
          "dl", "dt", "dd", "pre", "form", "fieldset", "legend", "label", "nav", "h1", "h2", "h3", "h4", "h5", "h6"}  # fmt: skip
IN_A_TABLE = {"table", "thead", "tbody", "tfoot", "tr", "td", "th", "caption"}
ENDS_A_PRICE = IN_A_TABLE | {"li", "main", "section", "article", "header", "footer", "aside", "nav"}
HEADINGS = {"h2", "h3", "h4", "h5", "h6"}  # h1 is the name of the page
PIECES = {"li", "tr", "td", "p", "table", "section", "h1", "h2", "h3", "h4", "h5", "h6"}  # what stands in two of these is not one text
UNSEEN = {"script", "style", "template", "noscript", "iframe", "head", "svg", "select", "textarea", "datalist", "object", "video", "audio"}
ENDS = {  # {opening tag: (what it closes, up to where)}
    "li": ({"li"}, {"ul", "ol"}), "dt": ({"dt", "dd"}, {"dl"}), "dd": ({"dt", "dd"}, {"dl"}), "option": ({"option"}, {"select"}),
    "td": ({"td", "th"}, {"tr", "table"}), "th": ({"td", "th"}, {"tr", "table"}), "tr": ({"tr"}, {"table"}),
}  # fmt: skip
MAY_BE_CARDS = {"div", "li", "section", "article", "aside", "header", "footer", "main", "figure", "blockquote", "details", "dl", "form", "fieldset", "label", "a"}
ROLES = {"table": "table", "grid": "table", "treegrid": "table", "row": "tr", "cell": "td", "gridcell": "td", "columnheader": "th", "rowheader": "th"}
STRUCK = re.compile(r"(?i)(?:^|[\s_-])(?:strike(?:d|out|through|price)?|striked|line-through|crossed(?:-?out)?)(?=$|[\s_-])")  # the names that sites give to words with a line through them
PRICE_BEFORE = re.compile(  # and to the price before a sale. Shops use "regular-price" for the only price as well, so it is an old one only beside a lower one
    r"(?i)(?:^|[\s_-])(?:(?:old|was|before|original|regular|compare-at)[_-]?price|price[_-]{1,2}(?:old|was|before|original|regular|compare))(?=$|[\s_-])")  # fmt: skip
A_NOTE = re.compile(r"(?i)(?:^|[\s_-])(?:foot-?notes?|fn|fnref|notes?|noteref|refs?|references?|citations?|sup|super(?:script)?)(?=$|[\s_\d-])")  # the names of a footnote mark
COUNTED = re.compile(r"(?!(?i:per|an?|each|every|mo|months?|monthly|yr|years?|yearly|annual(?:ly)?|billed|paid|plus|incl\w*|excl\w*|and|or|for|when|if|with)\b|[A-Z]{3}\b)[A-Za-z]{2}|[%x\u00d7](?![a-z])")  # behind "$5" and "10" these words say what there are ten of. "per month" says that they were cents
COOKIES = re.compile(r"(?i)cookie|consent|gdpr|onetrust")
GREY = re.compile(r"(?i)(?:^|[\s_-])(?:greyed|grayed|disabled|excluded|unavailable|not-included|is-off|crossed)(?=$|[\s_-])")
YES = {"check", "checkmark", "checked", "tick", "yes", "true", "included", "available", "supported"}  # what the label of an icon says
NO = {"cross", "close", "x", "no", "not", "false", "minus", "dash", "excluded", "unavailable", "none", "missing", "unsupported"}
NO_WORDS = {"icon", "mark", "sign", "symbol", "circle", "green", "red", "grey", "gray", "blue", "black", "white", "a", "is", "this", "feature"}  # these say nothing beside them
SAYS_YES = re.compile(r"(?i)\W*(?:yes|included|full|unlimited|[\u2713\u2714\u2705])\b.*|\W*[\u2713\u2714\u2705]\W*")  # words for a yes in the cell of a table
SAYS_NO = re.compile(r"(?i)[-\u2013\u2014\u2715\u2717\u2718\u00d7]|no|none|n/a|not (?:included|available)")
STROKE = r"\s*[Mm]\s*-?[\d.]+[\s,]*-?[\d.]+\s*[LlHhVv]?\s*-?[\d.]+(?:[\s,]*-?[\d.]+)?\s*[Zz]?"
A_NUMBER = r"(-?(?:\d+\.?\d*|\.\d+))"
STROKES = re.compile(rf"([Mm])\s*{A_NUMBER}[\s,]*{A_NUMBER}\s*([LlHhVv]?)\s*{A_NUMBER}(?:[\s,]*{A_NUMBER})?")  # the same, one by one
STRAIGHT = re.compile(rf"(?:{STROKE})+\s*")  # a dash or a cross is drawn with straight strokes, each on its own. A tick has a corner
YES_MARK = re.compile(r"(?i)(?:^|[\s_#/.-])(?:check(?:mark|ed)?|tick|yes|included)(?=$|[\s_.-])")  # what its name in the code says
NO_MARK = re.compile(
    r"(?i)(?:^|[\s_#/.-])(?:cross|close|x-?mark|times|minus|dash|excluded|unavailable|not-included)(?=$|[\s_.-])"
    r"|(?:icon|lucide|fa|feather|bi)-x(?=$|[\s_-])|(?:^|\s)x-icon")  # fmt: skip
PRAISE = re.compile(r"(?i)(?:most popular|popular|recommended|best (?:value|deal|choice))$")  # is never the heading of anything
BADGE = re.compile(r"(?i)(?:most popular|popular|recommended|best (?:value|deal|choice)|limited[- ]time.*|save .*|.*% off|new|beta|sale|current plan)$")
YEARLY, MONTHLY = re.compile(r"(?i)(?:^|[^a-z])(?:annual(?:ly)?|year(?:ly)?)(?:$|[^a-z])"), re.compile(r"(?i)(?:^|[^a-z])month(?:ly)?(?:$|[^a-z])")
SHOWN_IF = ("x-show", "x-if", "v-show", "v-if", "ng-show", "ng-if")  # how scripts say when a box is to be seen
A_CROSS, A_DASH, A_PLUS = "a cross", "a dash", "a plus, or other straight strokes"  # what an icon without a name shows
SMALL, LINE, CARD = 300, 12, 600  # letters of a box whose text is kept, words of a box that may be one line, and words of a card
FEW_WORDS, NOTHING = 80, 12  # a page with fewer may be nothing but a form or a notice, and one with less than 12 says nothing
ELSEWHERE = "Look for the same text in the documentation of the service, or for a version of the page in Markdown."
SIGN_IN = re.compile(r"(?i)(?:sign|log)[ -]?(?:in|up)\b|login\b|welcome back\b|(?:create|open) (?:an|your) account\b|register\b")
FORGOTTEN = re.compile(r"(?i)\bforgot(?:ten)? (?:your |my )?password|\b(?:sign|log) in (?:to your account )?to continue\b")
AGREES = re.compile(r"(?i)\s*(?:accept|agree|i agree|allow|ok|okay|got it|reject|refuse|decline|manage|customi[sz]e)\b")
NEEDS_SCRIPTS = re.compile(r"(?i)\b(?:enable|turn on|activate|need|needs|requires?|allow)\b.{0,30}\bjavascript|javascript.{0,30}\b(?:required|disabled|turned off|not enabled)\b")
FAULT_HEAD = re.compile(  # the title or the heading of a page that is not there. A page that explains such an error says more
    r"(?i)\W*(?:(?:error|http)? ?(?:4(?:0[0134]|10|29)|50[0234])(?: error)?|oops|uh[- ]oh|sorry|just a moment|attention required|access denied|forbidden|bad gateway|(?:service|page) (?:temporarily )?unavailable|(?:under|down for) maintenance"
    r"|we(?:'|\u2019)ll be (?:right )?back|(?:this |the )?page (?:was |is |could |can )?not (?:be )?found|not found|something went wrong|are you (?:a )?(?:human|robot))\W*(?:(?:this |the )?page (?:was |is )?not found|not found|something went wrong)?\W*")  # fmt: skip
FAULT = re.compile(
    r"(?i)\b(?:page (?:was |is |could |can )?not (?:be )?(?:found|loaded)|something went wrong|(?:can ?not|can.t|couldn.t|could not|unable to) (?:find|load|open|display) (?:this|that|the|your) page|(?:trouble|problems?|error) (?:with )?loading"
    r"|(?:please )?try again (?:later|in (?:a |\d+ )?(?:few )?(?:moments?|seconds?|minutes?))|verif(?:y|ying) (?:that )?you(?:.re| are) (?:a )?human|checking your browser|review the security of your connection)\b")  # fmt: skip
THIN = "\u00a0\u202f\u2009"  # spaces that hold a number together
SPACED = re.compile(  # 1 200 €, as many pages in Europe write it. With a plain space it is one number only if a currency follows, or 000
    rf"(?<![\d.,])(?<!\d )(?:([1-9]\d{{0,2}}(?:[{THIN}]\d{{3}})+|[1-9]\d{{0,2}}(?: \d{{3}})+(?=(?:,\d\d)?[ {THIN}]?(?:[{SIGNS[1:]}]|(?:{CODES}|z\u0142|kr)\b)))(?:,(\d\d)(?!\d))?|([1-9]\d{{0,2}}(?: \d{{3}})* 000))(?![\d]|[.,]\d)")  # fmt: skip
DEEP = 40  # how far up a closing tag looks for its opening one


@dataclass(eq=False)
class Box:
    tag: str
    has: dict[str, str]
    above: Box | None
    start: int  # its place among the events, and the place of its end
    end: int = -1
    inside: list = field(default_factory=list)  # boxes, and the places of its texts
    text: str | None = ""  # what it says, or None if that is long
    words: int = 0
    prices: int = 0
    names: bool = False  # it holds a heading, a list or a table

    def within(self, *tags: str) -> Box | None:
        box = self.above
        while box and box.tag not in tags:
            box = box.above
        return box


def one_number(text: str) -> str:
    """10 000 is written as 10,000, and 1 200,50 as 1,200.50, before the spaces of a page are put in order. Else the reader would see 10 and 000."""
    return SPACED.sub(lambda m: re.sub(r"\s", ",", m[1] or m[3]) + (f".{m[2]}" if m[2] else ""), text)


class _Tags(HTMLParser):
    """The tags and texts of a page, one after the other."""

    def __init__(self, html: str):
        super().__init__(convert_charrefs=True)
        self.events: list[tuple] = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag: str, attrs: list) -> None:
        self.events.append(("open", tag, attrs))

    def handle_endtag(self, tag: str) -> None:
        self.events.append(("close", tag, None))

    def handle_data(self, data: str) -> None:
        self.events.append(("text", one_number(data), None))


class _Page:
    """The boxes that the tags make."""

    def __init__(self, events: list[tuple]):
        self.events = events
        self.at = self.all = Box("", {}, None, 0)
        self.boxes: list[Box] = []
        self.open: Counter = Counter()
        for place, (kind, tag, attrs) in enumerate(events):
            if kind == "open":
                self._begin(place, tag, attrs)
            elif kind == "text":
                self.at.inside.append(place)
            elif self.open[tag] and tag not in EMPTY and (box := self._above({tag}, {"td", "th", "table"} if tag not in BLOCKS else set())):
                self._end(box, place)
        self.all.end = len(events) - 1
        self._end(self.all, len(events))

    def _above(self, tags: set[str], until: set[str]) -> Box | None:
        box = self.at
        for _ in range(DEEP):
            if box.tag in tags:
                return box
            if not box.above or box.tag in until:
                return None
            box = box.above
        return None

    def _end(self, box: Box, place: int) -> None:
        """Ends this box, and those in it that nobody closed."""
        while self.at is not box:
            self.at.end = max(self.at.start, place - 1)  # a box that ends before it begins would send the reader round in circles
            self.open[self.at.tag] -= 1
            self.at = self.at.above
        if box.above:
            box.end = place
            self.open[box.tag] -= 1
            self.at = box.above

    def _begin(self, place: int, tag: str, attrs: list) -> None:
        closes, until = ENDS.get(tag, ({"p"} if tag in BLOCKS else set(), {"td", "li", "div", "section", "main", "article"}))
        if any(self.open[t] for t in closes) and (box := self._above(closes, until)):
            self._end(box, place - 1)
        box = Box(tag, {k: v or "" for k, v in attrs}, self.at, place, place)
        self.at.inside.append(box)
        self.boxes.append(box)
        if tag not in EMPTY:
            self.at = box
            self.open[tag] += 1

    def in_place(self) -> list[tuple]:
        """Some sites send the slow parts of a page last, in a hidden box called S:1, and a script puts them where the mark B:1 stands. We do the same."""
        late = {b.has["id"]: b for b in self.boxes if re.fullmatch(r"[BS]:\w+", b.has.get("id", ""))}
        parts = {late[f"B{name[1:]}"].start: (late[f"B{name[1:]}"], box) for name, box in late.items() if name[0] == "S" and f"B{name[1:]}" in late}
        if not parts:
            return self.events
        moved, out, todo = {box.start: box.end for _, box in parts.values()}, [], [(0, len(self.events))]
        while todo:
            at, end = todo.pop()
            while at < end:
                if at in parts:
                    mark, box = parts.pop(at)
                    todo.append((mark.end + 1, end))
                    at, end = box.start + 1, box.end
                elif at in moved:
                    at = moved[at] + 1
                else:
                    out.append(self.events[at])
                    at += 1
        return out


def _measure(page: _Page, gone: set[Box]) -> None:
    """What each box says, from the inside out. A box in `gone` says nothing."""
    for box in (*reversed(page.boxes), page.all):
        box.names = bool(re.fullmatch(r"h[1-6]|ul|ol|dl|table|pre", box.tag))
        parts, box.words, prices, long = [], 0, 0, False
        for one in () if box in gone else box.inside:
            if isinstance(one, int):
                said = page.events[one][1]
                parts.append(said)
                box.words += len(said.split())
            elif one not in gone:
                box.words, prices, long, box.names = box.words + one.words, prices + one.prices, long or one.text is None, box.names or one.names
                parts.append(f" {one.text} " if one.tag in BLOCKS or one.tag == "br" else one.text or "")
        text = "" if long else "".join(parts)
        long = long or len(text) > SMALL
        box.text = None if long else text
        box.prices = prices if long else len(MONEY.findall(tidy(" ".join(text.split())))) if text else 0


@dataclass
class Read:
    """A web page in the words the reader needs."""

    events: list[tuple]
    inside: str  # the tag that holds the page itself
    seen: dict[str, str]  # every amount that can be seen on the page
    old: list[str]  # prices with a line through them
    words: int  # that can be seen
    scripts: bool  # it runs some
    asks_for_scripts: bool  # it says that nothing works without them
    banner: bool  # it asked about cookies
    only_cookies: bool  # most of what can be seen is about them, and there is a button to agree
    password: bool  # it has a field for one
    asks_who: bool  # it has a field for that, for an e-mail address or for a name, or it speaks of a password that was forgotten
    heads: list[str]  # the title and the largest headings
    trouble: bool  # all it says is that something went wrong, or that it wants to know whether we are human
    sends_on: str  # the address to which it sends every browser at once

    def no_source(self) -> str:
        """Why this is not the page somebody meant, and what to do, or nothing. A page that holds a price is always read, and so is one that has something to say beside its form."""
        if any(" " in amount for amount in self.seen):  # "$ 12"
            return ""
        signs_in = any(SIGN_IN.match(head) for head in self.heads)
        if signs_in and (self.asks_who and self.words < 2 * FEW_WORDS or self.words < 2 * NOTHING) or self.password and not self.seen and self.words < NOTHING:
            return "This is a page to sign in on. Putright reads public pages only, so give the address of a page that everybody can open."
        if self.banner and self.words < NOTHING or self.only_cookies and self.words < 2 * FEW_WORDS:
            return f"Only the question about cookies came back, and not the page. {ELSEWHERE}"
        if self.sends_on and self.words < 2 * NOTHING:
            return f"The page only sends the browser on to another address, {self.sends_on[:200]}. Give the address where that ends."
        if self.trouble:
            return "The site sent an error message or a check for robots, and not the page. Open the address in a browser. If the page is there, try again later."
        if self.scripts and self.words < NOTHING and not self.seen or self.asks_for_scripts and self.words < 2 * NOTHING:
            return f"The page is put together by scripts in the browser, so there was nothing to read. {ELSEWHERE}"
        return ""


def read(html: str) -> Read:
    page = _Page(_Tags(html).events)
    if (events := page.in_place()) is not page.events:
        page = _Page(events)
    shape = _Shape(page)
    seen = shape.visible()
    old = [*shape.old, *(p for text in seen for p in old_prices(text))]
    scripts = any(b.tag == "script" for b in page.boxes)
    visible = " ".join(seen)
    asks_for_scripts = bool(NEEDS_SCRIPTS.search(" ".join([visible, *(shape.told(b) for b in page.boxes if b.tag == "noscript")])))
    title = next((shape.told(b) for b in page.boxes if b.tag == "title" and not b.within("svg")), "")
    heads = [x.strip() for x in re.split(r"\s[|\u2013\u2014\u00b7:-]\s", title)] + [shape.told(b) for b in page.boxes if b.tag == "h1"]
    fields = [(b.has.get("type", "text").lower(), " ".join(b.has.get(k, "") for k in ("name", "id", "class", "placeholder", "aria-label"))) for b in page.boxes if b.tag == "input" and not b.within("header", "footer", "nav")]  # a field there is for a search or for news by e-mail
    password = any(kind == "password" for kind, _ in fields)
    asks_who = password or bool(FORGOTTEN.search(visible)) or any(kind == "email" or kind == "text" and re.search(r"(?i)e-?mail|user|login|account", names) for kind, names in fields)
    words = sum(len(text.split()) for text in seen)
    about_cookies = sum(len(text.split()) for text in seen if COOKIES.search(text))
    agrees = any(b.tag in ("button", "a", "input") and AGREES.match(shape.told(b) or b.has.get("value", "")) for b in page.boxes)
    sentences = [s for text in seen for s in re.split(r"(?<=[.!?]) ", text)]
    fault = any(FAULT_HEAD.fullmatch(head) for head in heads) or any(FAULT.search(s) for s in sentences)
    trouble = fault and words < FEW_WORDS and not amounts(s for s in sentences if not FAULT.search(s) and not FAULT_HEAD.fullmatch(s))
    sends = (re.match(r"(?i)\s*\d\s*[;,]\s*url\s*=\s*['\"]?([^'\"\s]+)", b.has.get("content", "")) for b in page.boxes if b.tag == "meta" and b.has.get("http-equiv", "").lower() == "refresh")
    sends_on = next((m[1] for m in sends if m), "")
    return Read(shape.result(), shape.inside, amounts(seen), list(dict.fromkeys(old)), words, scripts, asks_for_scripts, shape.banner, agrees and about_cookies * 2 > words, password, asks_who, heads, trouble, sends_on)


class _Shape:
    """What is changed about a page. It is noted at the places of its events first, and then done in one go."""

    def __init__(self, page: _Page):
        self.page, self.events, self.boxes = page, page.events, page.boxes
        self.put: dict[int, list[tuple]] = {}  # new events in front of this place
        self.other: dict[int, tuple] = {}  # another event in place of this one
        self.line: dict[int, tuple[int, str]] = {}  # {start: (end, words)} of a box that is one line
        self.gone: set[Box] = {b for b in self.boxes if b.tag in UNSEEN or b.tag in ("input", "title")}
        self.names: set[Box] = set()  # the name of a card, which its sign says already
        self.cards_there: set[Box] = set()
        self.old: list[str] = []
        self.ids = {b.has["id"]: b for b in self.boxes if b.has.get("id")}
        self.control = self.controls()
        self.described = {i for b in self.boxes for key in ("aria-controls", "aria-describedby") for i in b.has.get(key, "").split()}
        self.tabs: set[Box] = set()  # boxes of which one is shown at a time, each with a control of its own
        self.sides, self.place = self.both_sides()
        steps = [self.furniture, self.unseen, self.gaps, self.struck, self.two_prices, self.badges, self.icons, self.copies, self.buttons]
        for step in (*steps, self.tables, self.variants, self.switch, self.labelled, self.cards, self.one_line):
            _measure(page, self.gone)
            step()

    def told(self, box: Box) -> str:
        """All of its words, also those that do not count."""
        return " ".join(" ".join(self.events[i][1] for i in range(box.start, box.end + 1) if self.events[i][0] == "text").split())

    def left(self) -> list[Box]:
        """The boxes that still count, without what is inside those that do not."""
        out, skip = [], -1
        for box in self.boxes:
            if box.start > skip:
                if box in self.gone:
                    skip = box.end
                else:
                    out.append(box)
        return out

    def add(self, place: int, *events: tuple) -> None:
        self.put.setdefault(place, []).extend(events)

    def rename(self, box: Box, tag: str, attrs: list | None = None) -> None:
        self.other[box.start] = ("open", tag, attrs or [])
        if box.end > box.start and self.events[box.end][:2] == ("close", box.tag):
            self.other[box.end] = ("close", tag, None)
        box.tag = tag

    def controls(self) -> dict[str, Box]:
        """{id of a box: the link or button that names it, as in href="#yearly" or onclick="show('yearly')"}"""
        found: dict[str, Box] = {}
        for box in self.boxes:
            if box.tag in ("a", "button", "label") or box.has.get("role") in ("tab", "button"):
                for key, said in box.has.items():
                    names = said.partition("#")[2:] if key == "href" else () if key in ("id", "class", "style", "aria-labelledby") else re.findall(r"[\w:-]+", said)
                    for name in names:
                        if name in self.ids and self.ids[name] is not box:
                            found.setdefault(name, box)
        return found

    def asked(self, box: Box) -> bool:
        """Does the question that this answers, or the button that opens it, stand right above it?"""
        for _ in range(3):
            if not box.above or box.tag in ("td", "th", "tr") or not re.search(r"\w", self.told(box)):
                return False
            beside = box.above.inside
            before = next((b for b in reversed(beside[: beside.index(box)]) if (b not in self.gone and b.words if isinstance(b, Box) else self.events[b][1].strip())), None)
            if before is None:  # it is the first one in its box, so look above that
                box = box.above
                continue
            if not isinstance(before, Box) or before.words > 2 * LINE:
                return False
            button = next((b for b in (before, *_in(before)) if b.tag in ("button", "summary") or b.has.get("role") == "button" or "aria-expanded" in b.has), None)
            opens = button and ("aria-expanded" in button.has or not ASKS.match(self.told(button)) or re.match(r"(?i)(?:show|see|view|read|learn)\b", self.told(button)))  # and not "Buy now"
            return bool(opens) or self.told(before).endswith("?")
        return False

    def one_more(self, box: Box) -> bool:
        """Is it one of several of a kind, with a name of its own, of which the page shows the first ones? "Show more" brings the others. With the same name, or with none, it would be another version of the one in sight."""
        if box.tag != "li" and sum(isinstance(b, Box) for b in _in(box)) < 2:
            return False
        name = lambda b: next((" ".join(self.events[i][1].split()) for i in range(b.start, b.end + 1) if self.events[i][0] == "text" and self.events[i][1].strip()), "")  # noqa: E731
        kind = lambda b: set(b.has.get("class", "").split()) - {"hidden", "d-none"}  # noqa: E731
        shown = [b for b in box.above.inside if isinstance(b, Box) and b is not box and b.tag == box.tag and kind(b) & kind(box) and not _is_hidden(b)]
        return bool(shown) and not amounts(name(box)) and name(box) not in map(name, shown)

    # What is no part of what the page says

    def furniture(self) -> None:
        """The frame of the site, and the question about cookies. A header or footer inside a card or an article is no frame."""
        self.banner = False
        of_boxes = self.ends_of_boxes()
        for box in self.left():
            role, marks = box.has.get("role", ""), " ".join(box.has.get(k, "") for k in ("class", "id", "aria-label"))
            asks = box.tag == "dialog" or role in ("dialog", "alertdialog") or COOKIES.search(marks)
            frame = box.tag in ("header", "footer") and box not in of_boxes and not box.within("main", "article", "section", "li")
            if frame or box.tag == "nav" or role in ("navigation", "banner", "contentinfo", "search", "menu", "menubar"):
                self.gone.add(box)
            elif asks and box.tag not in ("html", "body", "main", "article") and box.words < CARD and COOKIES.search(self.told(box)) and (role or box.tag == "dialog" or not self.holds_more(box)):
                self.gone.add(box)
                self.banner = True
        whole = next((b for b in self.boxes if b.has.get("role") == "main" and b.tag != "main"), None)
        if whole and not any(b.tag == "main" for b in self.boxes):
            self.rename(whole, "main")
        articles = [b for b in self.boxes if b.tag == "article"]
        body = next((b for b in self.boxes if b.tag == "body"), self.page.all)
        if any(b.tag == "main" and b.words for b in self.boxes):
            self.inside = "main"
        elif len(articles) == 1 and articles[0].words * 2 > body.words:
            self.inside = "article"
        else:
            self.inside = "body" if body.tag else "html" if any(b.tag == "html" for b in self.boxes) else ""

    def ends_of_boxes(self) -> set[Box]:
        """The name and the price of a plan may stand in the <header> of its box, or the price in its <footer>. The site has one of each, or two for small and large screens.
        So these are several, each with a heading or a price, and each alone in a box that says more. Of one plan alone it is the header of a small box below the name of the page."""
        found = {top for b in self.boxes if re.fullmatch(r"h[2-6]", b.tag) and (top := b.within("header", "nav")) and top.tag == "header"}
        found |= {b for b in self.boxes if b.tag in ("header", "footer") and b.prices}
        inside: Counter = Counter()
        for box in found:
            tag = box.tag
            while box := box.above:
                inside[tag, box] += 1
        several = Counter(b.tag for b in found)
        name = next((b for b in self.boxes if b.tag == "h1"), None)
        a_plan = lambda b: b.tag == "header" and name and name.end < b.start and b.above.tag != "body" and b.above.words <= CARD  # noqa: E731
        return {b for b in found if (several[b.tag] > 1 or a_plan(b)) and inside[b.tag, b.above] == 1 and b.above.words > b.words}

    def holds_more(self, box: Box) -> bool:
        """Sites name the box around the whole page after the question about cookies as well, and a plan or a chapter may be about consent."""
        agrees = any(b.tag in ("button", "a") and AGREES.match(self.told(b)) for b in _in(box))
        return bool(box.prices) or any(b.tag in ("main", "article", "h1") for b in _in(box)) or box.tag in ("section", "li") and not agrees

    def unseen(self) -> None:
        """What is hidden is read only if the page has a way to show it: the answer to a question, the panel of a tab, the prices on the other side of a switch.
        The rest may be an offer that has ended, or the price in another country. A site may also hide its whole page until its scripts have run."""
        for box in self.left():
            opens_alone = box.tag == "dialog" and "open" not in box.has or box.has.get("role") in ("dialog", "alertdialog")
            if not (opens_alone or _is_hidden(box)) or box.tag in ("html", "body", "main") or any(b.tag in ("main", "article", "h1") for b in _in(box)):
                continue
            named = [i for i in box.has.get("aria-labelledby", "").split() if i in self.ids and not box.start <= self.ids[i].start <= box.end]
            if (own := box.has.get("id", "")) in self.control:
                beside = [b for b in box.above.inside if isinstance(b, Box) and b.tag == box.tag and b.has.get("id") in self.control]
                if len({self.control[b.has["id"]] for b in beside}) > 1 and not self.asked(box):
                    self.tabs.update(beside)
            elif box.has.get("role") != "tabpanel" and not named and own not in self.described and not self.side(box) and not (box.prices and all(self.sides.values())) and not self.asked(box) and not self.one_more(box):
                self.gone.add(box)

    def gaps(self) -> None:
        """Words in boxes of their own do not run together, whatever the text says: <span>Included</span><span>with the plan</span>."""
        last, closed, opened, still, before = "", False, False, 0, ""  # before: all that the block has said so far
        own = {b.inside[0]: b for b in self.boxes if len(b.inside) == 1 and isinstance(b.inside[0], int)}  # {place of a text: the box that holds nothing else}
        for i, (kind, value, _) in enumerate(self.events):
            if kind == "text":
                alone = own.get(i)
                raised = alone and (alone.tag == "sup" or alone.within("sup"))
                if alone and opened and not raised and before and not before[-1].isspace() and self.is_note(alone, before, closed):
                    self.gone.add(alone)
                    continue
                cents = (closed or opened) and not raised and not still and are_cents(value, before) and not COUNTED.match(self.after(i))
                if cents:
                    self.add(i, ("text", ".", None))
                in_price = re.search(rf"[{SIGNS}]\s*\d+$", before)
                before += value
                if last and value and not cents and not still and (closed or opened) and not last[-1].isspace() and not value[0].isspace():
                    whole, next_one = last.strip(), value.strip()
                    two = closed and opened and re.search(r"[a-z\d+%)]$", whole) and re.match(rf"[A-Z{SIGNS}]", next_one)
                    two = two or closed and opened and (re.search(r"[a-z)]{2}$", whole) and next_one[:1].isdigit() or MONEY.fullmatch(whole) and re.match(r"\d.* ", next_one))  # "Seats" "3" and "$5" "1 site"
                    two = two or closed and opened and len(whole.split()) > 2 and len(next_one.split()) > 1 and re.search(r"\w$", whole) and next_one[0].isalpha()  # "8 GB per project included" "then $0.125 per GB"
                    two = two or closed and opened and whole[-1].isdigit() and next_one[0].isdigit() and not (in_price and len(next_one) == 1)  # "5" "10" in a row, and not "$1" "9"
                    amount = closed and (MONEY.fullmatch(whole) or kind_of(whole) == "count" and not whole.isdigit())
                    counted = closed and opened and re.search(r"\d$", whole) and re.match(r"(?:[a-z]{3}|[KMGT]i?B\b)", next_one)  # "10" "users", and not "1" "st"
                    if two or counted or opened and BADGE.match(next_one) or amount and re.match(r"[a-z]{2}|an? ", next_one):
                        self.add(i, ("text", " ", None))
                last, closed, opened = value or last, False, False
            else:
                closed, opened = closed or kind == "close", kind == "open" and (closed or not opened) or opened
                still += (kind == "open") - (kind == "close") if value in ("pre", "code") else 0
                if value in BLOCKS or value == "br":
                    last = before = ""

    def after(self, place: int) -> str:
        """The next words in the same block."""
        for kind, value, _ in self.events[place + 1 :]:
            if kind == "text" and value.strip():
                return value.strip()
            if kind != "text" and (value in BLOCKS or value == "br"):
                break
        return ""

    def is_note(self, box: Box, before: str, closed: bool) -> bool:
        """The mark of a footnote right behind a word or a number, without a <sup>: its name says it, its link leads down the page, or inside the box of the number there would be none with it, as with 1,000 and 2."""
        mark = " ".join(self.told(box).split())
        if not re.fullmatch(r"[\[(]?\d{1,2}[\])]?", mark) or box.tag in BLOCKS or are_cents(mark, before):
            return False
        named = A_NOTE.search(f"{box.has.get('class', '')} {box.has.get('role', '').removeprefix('doc-')}") or re.search(r"vertical-align: *super", box.has.get("style", ""))
        return bool(named or box.tag == "a" and "#" in box.has.get("href", "") or not closed and re.search(r"\d,\d{3}$", before))

    def two_prices(self) -> None:
        """Two prices in boxes that look the same are two prices, one for the month and one for the year perhaps. An old price beside the new one looks different, for it has a line through it."""
        look = lambda box: [(b.tag, b.has.get("class", ""), b.has.get("style", "")) for b in (box, *_in(box))]  # noqa: E731
        for box in self.left():
            if box.prices != 1 or box.tag in BLOCKS or not box.text or not MONEY.fullmatch(tidy(" ".join(box.text.split()))):
                continue
            beside = box.above.inside
            behind = next((b for b in beside[beside.index(box) + 1 :] if b not in self.gone and (isinstance(b, Box) or self.events[b][1].strip())), None)
            if isinstance(behind, Box) and look(behind) == look(box) and MONEY.fullmatch(tidy(" ".join((behind.text or "").split()))):
                self.add(behind.start, ("text", "; ", None))

    def struck(self) -> None:
        """Words with a line through them no longer hold. A feature that is struck out in the list of a plan stays, because it says what the plan does not have."""
        for box in self.left():
            if not box.text or not box.text.strip() or not (_struck(box) or self.is_old_price(box)):
                continue
            item = box if box.tag == "li" else box.within("li")
            feature = item and not box.prices and item.text == box.text and box.tag not in ("s", "del", "strike")
            if not feature and len(box.text.split()) <= (6 if box.prices else LINE):
                self.gone.add(box)
                self.old += [m[0].strip() for m in MONEY.finditer(tidy(" ".join(box.text.split())))]

    def is_old_price(self, box: Box) -> bool:
        """A price with such a name is an old one only if a lower price stands right before or behind it, with no other plan in between."""
        if box.prices != 1 or not PRICE_BEFORE.search(_classes(box)):
            return False
        own = MONEY.search(tidy(" ".join(box.text.split())))[0]
        for places, leaves in ((range(box.end + 1, len(self.events)), "close"), (range(box.start - 1, -1, -1), "open")):
            said, out = "", 0  # the words up to the other price, and how many boxes we have left on the way
            for i in places:
                kind, tag, _ = self.events[i]
                out += (kind == leaves) - (kind != leaves) if kind != "text" and tag not in EMPTY else 0
                if kind != "text" and (tag in ENDS_A_PRICE or re.fullmatch(r"h[1-6]", tag)) or out > 3 or len(said.split()) > NAME:
                    break
                said = f"{said} {tag}" if kind == "text" and leaves == "close" else f"{tag} {said}" if kind == "text" else said
                if other := MONEY.search(tidy(" ".join(said.split()))):
                    if old_prices(own + other[0]):
                        return True
                    break
        return False

    def badges(self) -> None:
        """ "Most popular" beside the name of a plan is no part of its name, and may stand beside another one tomorrow."""
        for box in self.left():
            if box.text and BADGE.match(" ".join(box.text.split())):
                name = next((b for b in (box.above, box.above and box.above.above, box.within("th")) if b and (b.tag == "th" or re.fullmatch(r"h[1-6]", b.tag))), None)
                if name and name.words > box.words or re.fullmatch(r"h[1-6]", box.tag) and PRAISE.match(" ".join(box.text.split())):
                    self.gone.add(box)

    def icons(self) -> None:
        """A tick in a table is an answer: included. So is a feature that a card shows in grey: not included."""
        unnamed: dict[Box | None, list[tuple[Box, str]]] = {}
        done = -1  # up to where the last feature goes that is left out
        crossed = self.crossed()
        for box in self.left():
            cell = box.tag in ("td", "th") or ROLES.get(box.has.get("role", "")) in ("td", "th")
            if cell and box.text is not None and not box.text.strip():
                said, look = self.icon(box)
                if said:
                    self.add(box.start + 1, ("text", said, None))
                elif look:
                    table = box.above
                    while table and table.tag != "table" and ROLES.get(table.has.get("role", "")) != "table":
                        table = table.above
                    unnamed.setdefault(table, []).append((box, look))
            elif box.text and not cell and box.start > done and (box in crossed or self.is_grey(box)):
                self.left_out(box)
                done = box.end
        for table, cells in unnamed.items():
            if len({look for _, look in cells}) == 1 and self.is_tick(table):  # two kinds of icon without a name could be a tick and a cross, and nobody can tell which is which
                for box, _ in cells:
                    self.add(box.start + 1, ("text", "included", None))

    def is_tick(self, table: Box | None) -> bool:
        """Does the one icon without a name in this table mean yes? Only if the table says no in another way, with a dash or an empty cell, and never says yes in another way.
        Else it may as well be the sign for no, and "included" would be the opposite of what the page says."""
        no = False
        for box in _in(table) if table else ():
            if box.tag not in ("td", "th") and ROLES.get(box.has.get("role", "")) not in ("td", "th") or box.text is None:
                continue
            said, (named, look) = box.text.strip(), self.icon(box)
            if SAYS_YES.fullmatch(said) or not said and named or look in (A_CROSS, A_DASH, A_PLUS):
                return False
            no = no or bool(SAYS_NO.fullmatch(said)) or not said and not look and box.tag == "td" and box.above.tag == "tr" and any(b.text and b.text.strip() for b in box.above.inside if isinstance(b, Box))
        return no

    def left_out(self, box: Box) -> None:
        """All of it is one line, for its second half alone would say that the plan has it."""
        first = next((i for i in range(box.start, box.end + 1) if self.events[i][0] == "text" and self.events[i][1].strip()), None)
        if first is None:
            return
        for inner in _in(box):
            if inner.tag in BLOCKS:
                self.rename(inner, "span")
                self.add(inner.start, ("text", " ", None))
        self.add(first, ("text", "Not included: ", None))

    def may_be_left_out(self, box: Box) -> bool:
        """A feature in few words. A switch in grey is off, which is another matter."""
        if not re.search(r"\w", box.text) or re.match(r"(?i)\s*(?:not|no) ", box.text) or box.prices or box.words > LINE:
            return False
        return box.tag not in ("a", "button", "label") and not box.within("label", "button", "fieldset")

    def crossed(self) -> set[Box]:
        """Features with a cross before them, or with a dash where others in the same list have a tick.
        Outside a list, and for a cross that only its lines give away, others of the same kind must have another sign. Else it may close a notice, or be the point of a list."""
        signs: dict[Box, str] = {}
        for box in reversed(self.left()):  # from the inside out: a box with several features in it is none itself
            if box.tag in ("li", "p", "div", "dd") and box.text and self.may_be_left_out(box) and not any(b in signs and b.text.strip() != box.text.strip() for b in _in(box)):
                if sign := self.sign(box):
                    signs[box] = sign
        others = [box for box, sign in signs.items() if sign not in ("no", A_CROSS, A_DASH, A_PLUS)]
        beside = {(box.tag, box.above) for box in others}
        alike = {(box.tag, name) for box in others for name in _classes(box).split() or [""]}
        found = set()
        for box, sign in signs.items():
            if sign == "no" and box.tag == "li" or sign in ("no", A_CROSS, A_DASH) and (box.tag, box.above) in beside:
                found.add(box)
            elif sign in ("no", A_CROSS) and any((box.tag, name) in alike for name in _classes(box).split() or [""]):
                found.add(box)
        return found

    def sign(self, box: Box) -> str:
        """What stands before the words of this box: "yes", "no", how an icon without a name looks, or nothing."""
        if mark := re.match(r"\s*(?:([\u2713\u2714\u2705])|[\u2715-\u2718\u274c])", box.text):
            return "yes" if mark[1] else "no"
        first = next((i for i in range(box.start, box.end + 1) if self.events[i][0] == "text" and self.events[i][1].strip() and not any(b.start < i <= b.end for b in _in(box) if b in self.gone)), -1)
        icon = min((b for b in _in(box) if b.start < first and (b.tag in ("svg", "img", "i") or b.tag == "span" and not (b.text or "").strip())), key=lambda b: b.start, default=None)
        if not icon:
            return ""
        said, look = self.icon(icon)
        return {"included": "yes", "not included": "no"}.get(said, "") if said else look

    def is_grey(self, box: Box) -> bool:
        """Is this a feature that is shown as left out?"""
        if not self.may_be_left_out(box):
            return False
        if box.tag == "li" and (self.icon(box)[0] == "not included" or any(_struck(b) and b.text == box.text for b in _in(box))):
            return True
        return box.has.get("aria-disabled") == "true" or bool(GREY.search(box.has.get("class", ""))) or box.tag == "li" and _struck(box)

    def icon(self, box: Box) -> tuple[str, str]:
        """What an icon in this box says, and how it looks if it says nothing."""
        look, strokes = "", []
        for i in range(box.start, box.end + 1):
            kind, tag, attrs = self.events[i]
            if kind != "open" or tag not in ("svg", "img", "i", "use", "span", "div", "title"):
                continue
            has = {k: v or "" for k, v in attrs}
            label = has.get("aria-label") or has.get("alt") or has.get("title") or (self.events[i + 1][1] if tag == "title" and self.events[i + 1][0] == "text" else "")
            marks = " ".join(has.get(k, "") for k in ("class", "data-icon", "data-testid", "href", "xlink:href", "src"))
            words = set(re.findall(r"[a-z]+", label.lower())) - NO_WORDS
            if words and words <= NO | YES and words & NO or not label and NO_MARK.search(marks):
                return "not included", ""
            if words and words <= YES or not label and YES_MARK.search(marks):
                return "included", ""
            if label and len(label.split()) <= LINE:  # "No limit" and "Available as an add-on" say more than yes or no
                return " ".join(label.split()), ""
            if tag == "svg":
                drawn = [e for e in self.events[i + 1 : box.end] if e[0] == "open" and e[1] in ("path", "line", "polyline", "polygon", "use", "circle", "rect")]
                strokes = [dict(e[2]).get("d") or "" for e in drawn if e[1] == "path"]
                no = drawn and all(e[1] in ("line", "path", "circle") for e in drawn) and all(STRAIGHT.fullmatch(d) for d in strokes) and any(e[1] != "circle" for e in drawn)
                look = look or (_strokes(drawn) if no else repr(drawn))
            elif tag == "img":
                look = look or has.get("src", "")
        return "", look

    def copies(self) -> None:
        """What is hidden from screen readers is decoration, or stands there a second time to hold a place.
        It is read only if it says something that nothing else says."""
        hidden = [b for b in self.left() if b.has.get("aria-hidden") == "true"]
        if not hidden:
            return
        ends, skip, open_text = {b.start: b.end for b in (*hidden, *self.gone)}, -1, []
        for i, (kind, words, _) in enumerate(self.events):
            skip = max(skip, ends.get(i, -1))
            if i > skip and kind == "text":
                open_text.append(words)
        rest = " ".join(" ".join(open_text).split())
        there = amounts(rest)
        for box in hidden:
            if box.has.get("role") != "tabpanel" and box.has.get("id") not in self.described and not self.asked(box):
                said = " ".join((box.text if box.text is not None else self.told(box)).split())
                if said in rest or box.words <= LINE and all(a in there for a in amounts(said)):
                    self.gone.add(box)

    def buttons(self) -> None:
        """A button is no part of the text, unless it is a question that opens its answer, or a price stands on it. A form may hold a whole price list."""
        for box in self.left():
            if box.tag == "button":
                heads = box.within("h1", "h2", "h3", "h4", "h5", "h6", "dt")
                cell = box.within("th", "td")
                first = cell and cell is next((b for b in cell.above.inside if isinstance(b, Box)), None)
                names_row = cell and self.told(cell) == self.told(box) and (first or not ASKS.match(self.told(box)))  # a click on it explains the feature. Without its name, the row would be taken for the one above
                if box.has.get("role") == "tab" or not (box.prices or heads or names_row or (box.text or "").strip().endswith("?")):
                    self.gone.add(box)
                else:
                    self.rename(box, "span" if heads or names_row else "div")
            elif box.tag == "a" and 0 < box.words <= NAME and ASKS.match(box.text.strip()):
                if re.search(r"(?i)btn|button|cta", box.has.get("class", "")) or box.above.prices and box.above.words <= 2 * LINE:
                    self.gone.add(box)
            elif box.tag == "label":
                if box.within("th") and any(b.tag == "input" for b in (*_in(box.above), *_in(box))):  # "Show differences only" is no name of a column
                    self.gone.add(box)
            elif box.tag == "form" and not box.prices and box.words < 30:
                self.gone.add(box)
            elif box.tag in ("form", "aside", "header", "footer"):
                self.rename(box, "div")

    def visible(self) -> list[str]:
        """What a person can read there, piece by piece. A raised number is a footnote mark."""
        out, line, skip, apart = [], [], -1, False
        starts = {b.start: b for b in self.boxes}
        for i, (kind, value, _) in enumerate(self.events):
            line += [e[1] if e[1] in (" ", ".", "; ") else "; " for e in self.put.get(i, ()) if e[0] == "text" and (e[1] in (" ", ".", "; ") or e[1].startswith((" (billed", ", with")))]  # two prices with words between them are two
            if i <= skip or kind == "mark":
                continue
            box = starts.get(i)
            if kind == "text":
                if apart and value.strip()[:1] in SIGNS and value.strip() and re.search(r"\d\s*$", "".join(line)):  # two prices in boxes of their own are two prices, and not an old one with the new one
                    out.append(" ".join("".join(line).split()))
                    line = []
                apart = apart and not value.strip()
                line.append(value)
            elif box and (box in self.gone and box not in self.names or box.tag == "sup" and re.fullmatch(r"[\s\d,*()\[\]]*", box.text or "x")):
                skip = box.end
                line.append(f".{box.text.strip()}" if box.tag == "sup" and are_cents(box.text, "".join(line)) else " ")
            elif value in BLOCKS or value == "br":
                line.append(" ")
                apart = True
                said = " ".join("".join(line).split()) if value in PIECES else ""
                if said and said[-1] not in SIGNS:
                    out.append(said)
                    line = []
        return [x for x in [*out, " ".join("".join(line).split())] if x]

    # What its place says about a text

    def tables(self) -> None:
        for box in self.left():
            tag = ROLES.get(box.has.get("role", ""))
            if tag and box.tag not in ("table", "tr", "td", "th"):
                self.rename(box, tag, [("colspan", box.has["aria-colspan"])] if box.has.get("aria-colspan") else [])
        for box in self.left():
            cell = box.within("td", "th") if box.tag == "table" else None
            row = cell.above if cell else None
            alone = row and row.tag == "tr" and row.within("table") and [b for b in row.inside if isinstance(b, Box)] == [cell]
            if alone and not any(b.tag in ("thead", "table") for b in _in(box)):
                self.unfold(box)

    def unfold(self, inner: Box) -> None:
        """A long comparison is often one table per section, each in a row of its own that is as wide as the whole table.
        The names of the columns stand only in the outer one, so the rows move there."""
        nothing = ("text", "", None)
        for box in (inner, *(b for b in inner.inside if isinstance(b, Box) and b.tag in ("tbody", "tfoot"))):
            self.other[box.start] = nothing
            if self.events[box.end][:2] == ("close", box.tag):
                self.other[box.end] = nothing
        self.add(inner.start, ("close", "td", None), ("close", "tr", None))
        self.add(inner.end + 1, ("open", "tr", []), ("open", "td", []))

    def both_sides(self) -> tuple[dict[bool, set[str]], int]:
        """The names on a switch between monthly and yearly, {is it on: its words}, and the place where it ends."""
        sides: dict[bool, set[str]] = {True: set(), False: set()}
        place = 0
        labels = {b.has["for"]: b for b in self.boxes if b.tag == "label" and b.has.get("for")}
        for n, box in enumerate(self.boxes):
            role, kind = box.has.get("role", ""), box.has.get("type", "").lower()
            on = "checked" in box.has or "true" in (box.has.get("aria-selected"), box.has.get("aria-checked"), box.has.get("aria-pressed"))
            if role == "switch" or box.tag == "input" and kind == "checkbox":  # it stands between its two names, or beside the one that it switches on
                names = [self.events[i][1] if (i := self.next_text(place, step)) else "" for place, step in ((box.start, -1), (box.end, 1))]
                names = [" ".join(name.split()) for name in names]
                about = [name for name in names if _period(name)]
                if len({_period(name) for name in about}) == 2:
                    sides[on].add(names[1])
                    sides[not on].add(names[0])
                elif on and len(about) == 1:
                    sides[True].add(about[0])
                    sides[False].add("")
                elif len(about) == 1 and kind_of(about[0]) == "period":  # "Pay yearly" is off, so it says nothing about the prices below it
                    self.other[self.next_text(box.start, -1) if about[0] == names[0] else self.next_text(box.end, 1)] = ("text", " ", None)
                place = max(place, box.end) if about else place
                continue
            if box.tag == "input" and kind == "radio":
                label = box.within("label") or labels.get(box.has.get("id", "")) or next((b for b in self.boxes[n + 1 : n + 3] if b.tag == "label"), None)
            elif role in ("tab", "radio") or box.tag == "button" and "aria-pressed" in box.has:
                label = box
            else:
                continue
            if _period(said := self.told(label) if label else ""):
                sides[on].add(said)
                place = max(place, box.end)
        return sides, place

    def next_text(self, place: int, step: int) -> int:
        """Where the text stands right before or behind a place, or 0."""
        places = range(place + step, max(-1, place - 20) if step < 0 else min(len(self.events), place + 20), step)
        return next((i for i in places if self.events[i][0] == "text" and self.events[i][1].strip()), 0)

    def switch(self) -> None:
        """ "Pay yearly" is switched on, and the page shows a price per month. Then the price holds for those who pay yearly, and the line has to say so."""
        sides, place = self.sides, self.place
        if len(sides[True]) != 1 or not sides[False] or self.varied:
            return
        chosen, other = _plain_name(next(iter(sides[True]))), _plain_name(next(iter(sides[False]))) if len(sides[False]) == 1 else ""
        done = -1
        for box in reversed(self.left()):  # from the inside out: the smallest box that holds the price and the month
            if box.start <= place or box.start <= done <= box.end or box.end == box.start or box.prices != 1 or box.words > LINE:
                continue
            if re.search(r"(?i)\b(?:mo|month)\b", box.text or "") and not re.search(r"(?i)year|annual|billed|paid|paying", box.text):
                if side := other if _hidden(box) else chosen:  # what is hidden now belongs to the other side of the switch
                    self.add(box.end, ("text", f', with "{side}" chosen', None))
                done = box.start

    def variants(self) -> None:
        """Some pages hold both prices, and show one of them. Which is which stands only in their names: class="price-yearly"."""
        kinds: dict[str, list[Box]] = {"yearly": [], "monthly": []}
        end = -1
        for box in self.left():
            if box.start > end and box.prices == 1 and box.words <= LINE and box.end > box.start and box.tag not in ("td", "th", "tr"):
                if side := self.side(box):
                    kinds[side].append(box)
                    end = box.end
        kinds = kinds if all(kinds.values()) else self.panels()
        self.varied = all(kinds.values())
        if len(kinds["yearly"]) == len(kinds["monthly"]):  # "$10/mo" and "$120 billed yearly" are one price told in two ways, so the first one is not billed by the month
            twice = [month for year, month in zip(kinds["yearly"], kinds["monthly"], strict=True) if abs(worth(year.text) - 12 * worth(month.text)) < 0.5]
            kinds["monthly"] = [box for box in kinds["monthly"] if box not in twice]
        if self.varied:
            for kind, boxes in kinds.items():
                for box in boxes:
                    if not re.search(r"(?i)year|annual|billed|paid|monthly", box.text or ""):
                        self.add(box.end, ("text", f" (billed {kind}) ", None))

    def side(self, box: Box) -> str:
        """Does a box belong to the yearly or to the monthly prices? Its names in the code say it, or the words on its tab."""
        control = self.control.get(box.has.get("id", ""))
        return _side(box) or control and _period(self.told(control)) or ""

    def panels(self) -> dict[str, list[Box]]:
        """Whole panels of prices, as in id="monthly" beside id="yearly": the smallest block around each price in them."""
        sides = {b: side for b in self.left() if b.prices and (side := self.side(b))}
        sides = {b: side for b, side in sides.items() if not any(sides.get(one, side) != side for one in _in(b))}  # the box around both sides is none
        found: dict[str, list[Box]] = {"yearly": [], "monthly": []}
        for box, side in sides.items():
            for one in sorted((b for b in _in(box) if b.prices == 1 and not any(i.prices for i in _in(b))), key=lambda b: b.start):
                while one.tag not in BLOCKS and one.above is not box and one.above.prices == 1 and one.above.words <= LINE:
                    one = one.above
                if one.end > one.start and one.words <= LINE and one not in found[side]:
                    found[side].append(one)
        return found

    def labelled(self) -> None:
        """The page itself says what a box is called: the panel of a tab, the features of a plan, the answer to a question."""
        below = self.names_below()
        for box in self.left():
            if box.within("td", "th") or box in self.cards_there:
                continue  # no sign can stand in a cell, so a name taken out of it would be lost
            if box in below:
                self.a_card(box, below[box])
                continue
            name = next((b for b in box.inside if isinstance(b, Box) and b.tag == {"details": "summary", "table": "caption", "figure": "figcaption"}.get(box.tag)), None)
            if box.tag == "figure" and not any(b.tag == "table" for b in _in(box)):
                continue
            if name and any(re.fullmatch(r"h[1-6]", b.tag) for b in _in(name)):
                continue  # that is over its answer already
            if name and name.end < box.end and self.told(box) != self.told(name) and 0 < len((said := self.name(name)).split()) <= LINE:  # the question over its answer, and the name of a table
                if box.tag == "details":
                    self.mark(box, said)
                else:
                    self.around(box, said)
                self.gone.add(name)
                self.names.add(name)
                continue
            by = [self.ids[i] for i in box.has.get("aria-labelledby", "").split() if i in self.ids]
            by = by or [self.control[box.has["id"]] for _ in "1" if box in self.tabs and not self.side(box)]
            if len(by) != 1 or by[0].tag == "h1" or box.words < 2 or box.start <= by[0].start <= box.end:
                continue
            if box.tag not in ("main", "body", "table", "a", "input", "tr", "td", "th", "span", "svg"):
                if 0 < len((said := self.name(by[0])).split()) <= LINE:
                    self.mark(box, said)

    def names_below(self) -> dict[Box, Box]:
        """Boxes beside each other that hold a table and its name below it. Read in order, the name of the first would stand over the table of the second.
        A heading below a table that has more behind it is no name of the table, and it says nothing about the next box either. So there it ends with its box."""
        found, groups = {}, {}
        for table in (b for b in self.left() if b.tag == "table" and not b.within("td", "th")):
            box = table.above
            for _ in range(4):  # a table often stands in a box that scrolls, in the one with its name
                if not box or not box.above or box.tag not in MAY_BE_CARDS:
                    break
                box = box.above
                groups[box] = None
        for above in groups:
            for alike in _alike([b for b in above.inside if isinstance(b, Box) and b not in self.gone and b.tag in MAY_BE_CARDS and b.words]):
                some = {b: told for b in alike if (told := self.pieces(b)) and told[0][0].tag == "table"}
                last = {b: told[-1] for b, told in some.items() if len(told) > 1 and all(one.tag == "table" for one, _ in told[:-1])}
                if 1 < len(last) == len(some) == len({words.lower() for _, words in last.values()}) and all(one.tag in HEADINGS or _is_label(words) for one, words in last.values()):
                    found |= {b: one for b, (one, _) in last.items()}
                    continue
                for box, told in some.items():
                    if len(some) > 1 and box not in last and (head := next((one for one, _ in told if one.tag in HEADINGS), None)):
                        self.mark(box, "", int(head.tag[1]))
        return found

    def mark(self, box: Box, name: str, level: int = 0) -> None:
        """level: how high the heading is that the name comes from. It ends whatever stood under a lower one."""
        whole = self.events[box.end][:2] == ("close", box.tag)
        self.add(box.start + 1, ("mark", f"card {'#' * level}{' ' if level else ''}{name}", None))
        self.put.setdefault(box.end if whole else box.end + 1, []).insert(0, ("mark", "", None))  # the inner box ends first, and its end was noted later or stands before
        self.cards_there.add(box)

    def around(self, box: Box, name: str) -> None:
        """The same for a box in which no sign can stand."""
        self.add(box.start, ("mark", f"card {name}", None))
        self.put.setdefault(box.end + 1, []).insert(0, ("mark", "", None))

    def cards(self) -> None:
        """Boxes of one kind beside each other, with a price in one of them: each is a plan, and what stands in it holds for that plan alone."""
        for above in (*reversed(self.left()), self.page.all):  # from the inside out, so a section is not called after the first plan in it
            if above.tag in ("td", "th") or above.within("td", "th"):
                continue  # as above: a cell keeps its words
            kids = [b for b in above.inside if isinstance(b, Box) and b not in self.gone and b.tag in MAY_BE_CARDS and 1 < b.words <= CARD]
            for alike in _alike(kids):
                parts = {b: self.pieces(b) for b in alike if b not in self.cards_there}
                parts = {b: some for b, some in parts.items() if len(some) > 1 or some and any(inner in self.cards_there for inner in _in(b))}
                if len(parts) < 2:
                    self.lone(parts, [b for b in kids if b in self.cards_there])
                    continue
                if not any(b.prices for b in parts):
                    if len({len(some) for some in parts.values()}) == 1 and len(next(iter(parts.values()))) > 2:  # the columns or the rows of a table, one box each. The last word of one says nothing about the first of the next
                        for box in parts:
                            self.add(box.start, ("mark", "gap", None))
                            self.add(box.end + 1, ("mark", "gap", None))
                    continue
                one_kind = all(b.tag == "li" for b in parts) or bool(set.intersection(*(set(b.has.get("class", "").split()) for b in parts)))
                for box, name in _names(parts, one_kind).items():
                    self.a_card(box, name)
            if above.tag in ("ul", "ol") and any(k in self.cards_there for k in kids):
                self.rename(above, "div")
                for box in (b for b in above.inside if isinstance(b, Box) and b.tag == "li"):
                    self.rename(box, "div")

    def lone(self, parts: dict[Box, list[tuple[Box, str]]], plans: list[Box]) -> None:
        """The largest plan often looks different from the others beside it. It has a price too, and one heading of the size that their names have."""
        sizes = {b.tag for b in self.names if re.fullmatch(r"h[2-6]", b.tag) and any(p.start < b.start < p.end for p in plans)}
        for box, some in parts.items():
            heads = [(b, words) for b, words in _over_a_table(some) if b.tag in sizes and kind_of(tidy(words)) != "price"]
            if box.prices and len(heads) == 1 and not any(b in self.cards_there or b.tag == "h1" for b in _in(box)):
                self.a_card(box, heads[0][0])

    def a_card(self, box: Box, name: Box) -> None:
        self.mark(box, self.name(name), int(name.tag[1]) if re.fullmatch(r"h[1-6]", name.tag) else 0)
        self.gone.add(name)
        self.names.add(name)
        self.add(name.start, ("open", "div", []), ("close", "div", None))  # what stood on both sides of the name does not run together: "$5" and "1 site"
        if box.tag == "li":
            self.rename(box, "div")

    def name(self, box: Box) -> str:
        gone = {i for b in _in(box) if b in self.gone for i in range(b.start, b.end + 1)}
        said = [self.events[i][1].strip() for i in range(box.start, box.end + 1) if self.events[i][0] == "text" and i not in gone]
        plain = [x for x in said if x and not BADGE.match(x)]
        return " ".join(" ".join(plain or said).split())

    def pieces(self, box: Box) -> list[tuple[Box, str]]:
        """The blocks of text in a box, each with the innermost box around it. A table is one piece without words: whatever box it stands in, a cell taken out as a name would move its columns."""
        out: list[tuple[Box, str]] = []
        stack = [(box, iter(box.inside))]
        while stack:
            at, rest = stack[-1]
            for one in rest:
                if isinstance(one, Box) and one.tag == "table" and one not in self.gone:
                    out += [(one, "")] if one.words else []
                elif isinstance(one, Box) and one not in self.gone and one not in self.cards_there:
                    whole = one.text is not None and one.text.strip() and not any(isinstance(b, Box) and (b.tag in BLOCKS or b.names) for b in one.inside)
                    if whole and (one.tag in BLOCKS or at is box or not any(isinstance(x, int) for x in at.inside)):
                        out.append((one, " ".join(one.text.split())))
                    elif one.words:
                        stack.append((one, iter(one.inside)))
                        break
            else:
                stack.pop()
        return out

    def one_line(self) -> None:
        """The parts of a price, or a number and what it counts, that share a box: <div><b>10 GB</b><p>of storage</p></div>. From the inside out."""
        blocks: dict[Box, list[str] | None] = {}
        parted: set[Box] = set()  # boxes with a block inside them
        for box in reversed(self.boxes):
            if box in self.gone or box.text is None or box.names or box.words > 2 * LINE or not box.words:
                blocks[box] = [] if box in self.gone or box.text is not None and not box.text.strip() else None
                continue
            found, line = [], ""
            for one in box.inside:
                if isinstance(one, int):
                    line += "".join(e[1] for e in self.put.get(one, ()) if e[0] == "text") + self.events[one][1]
                    continue
                inner = blocks.get(one, [])
                if inner is None or any(e[0] == "mark" for e in self.put.get(one.start + 1, ())):
                    found = None
                    break
                line += "".join(e[1] for e in self.put.get(one.start + 1, ()) if e[0] == "text")
                if one.tag in BLOCKS or one in parted:
                    found, line = [*found, line, *inner], ""
                    parted.add(box)
                else:
                    line += "".join(inner) if inner else " " if one.tag == "br" else ""
                line += "".join(e[1] for e in self.put.get(one.end, ()) if e[0] == "text" and one.end > one.start)
            if found is None:
                blocks[box] = None
                continue
            found = [x for x in (" ".join(x.split()) for x in [*found, line]) if x]
            may_be_one = len(found) > 1 and box not in self.cards_there and box.tag in BLOCKS - IN_A_TABLE - {"pre"}
            if may_be_one and sum(kind_of(tidy(x)) in ("price", "count") for x in found) == 1 and len(told := lines(found, every=True)[0]) == 1:
                found = [told[0][0]]
                self.line[box.start] = (box.end, found[0])
            blocks[box] = found if box not in self.cards_there else None

    def result(self) -> list[tuple]:
        ends = {b.start: b.end for b in self.gone}
        out, skip = [], -1
        for i, event in enumerate(self.events):
            if i <= skip:
                continue
            out += self.put.get(i, ())
            if i in ends:
                skip = ends[i]
            elif i in self.line:
                skip, said = self.line[i]
                out += [("open", "p", []), ("text", said, None), ("close", "p", None)]
            else:
                out.append(self.other.get(i, event))
        return out


def _strokes(drawn: list[tuple]) -> str:
    """A cross is two strokes that both lean, and a dash is one level stroke."""
    moves = []  # how far each stroke goes to the right and down
    for _, tag, attrs in drawn:
        has = {k: v or "" for k, v in attrs}
        if tag == "line":
            moves.append((has.get("x1") != has.get("x2"), has.get("y1") != has.get("y2")))
        for m in STROKES.finditer(has.get("d", "")) if tag == "path" else ():
            to = m[4] or ("L" if m[1] == "M" else "l")
            across, down = (m[5], "0") if to in "Hh" else ("0", m[5]) if to in "Vv" else (m[5], m[6] or "0")
            moves.append((across != m[2], down != m[3]) if to == "L" else (float(across) != 0, float(down) != 0))
    return A_CROSS if moves == [(True, True)] * 2 else A_DASH if moves == [(True, False)] else A_PLUS


def _period(said: str) -> str:
    """Is this one name on a switch between monthly and yearly, and which? "3,000 credits/month" is none."""
    yearly, monthly = bool(YEARLY.search(said)), bool(MONTHLY.search(said))
    return "" if yearly == monthly or len(said.split()) > 8 or re.search(r"\d", _plain_name(said)) else "yearly" if yearly else "monthly"


def _plain_name(said: str) -> str:
    return re.sub(r"(?i)[\s(,.-]*(?:save|\d+ ?%).*$", "", said)


def _side(box: Box) -> str:
    """The same from the names in the code: class="price-yearly", data-w-tab="Monthly", x-show="!isAnnual"."""
    apart = lambda said: re.sub(r"(?<=[a-z])(?=[A-Z])", " ", said)  # noqa: E731
    marks = apart(" ".join(v for k, v in box.has.items() if k in ("class", "id") or k.startswith("data-") and not re.search(r"\d", v)))
    if (yearly := bool(YEARLY.search(marks))) != bool(MONTHLY.search(marks)):
        return "yearly" if yearly else "monthly"
    rule = apart(next((box.has[k] for k in SHOWN_IF if box.has.get(k)), ""))
    if (yearly := bool(YEARLY.search(rule))) != bool(MONTHLY.search(rule)):
        return "yearly" if yearly != bool(re.search(r"!|\bnot\b|\bfalse\b", rule)) else "monthly"
    return ""


def _classes(box: Box) -> str:
    return " ".join(c for c in box.has.get("class", "").split() if ":" not in c)  # "hover:line-through" is not struck out now


def _is_hidden(box: Box) -> bool:
    classes = box.has.get("class", "").split()
    if box.has.get("hidden", "until-found") != "until-found" or re.search(r"(?i)display: *none", box.has.get("style", "")):
        return True
    return bool({"hidden", "d-none"} & set(classes)) and not any(re.search(r":(?:block|flex|grid|inline|table|contents)|d-\w\w-", c) for c in classes)  # small screens do not show it, and large ones do


def _hidden(box: Box | None) -> bool:
    """Is it, or a box around it, out of sight until somebody chooses it?"""
    while box:
        if _is_hidden(box) or box.has.get("aria-hidden") == "true":
            return True
        box = box.above
    return False


def _struck(box: Box) -> bool:
    return box.tag in ("s", "del", "strike") or bool(STRUCK.search(_classes(box))) or "line-through" in box.has.get("style", "")


def _in(box: Box) -> Iterator[Box]:
    todo = [b for b in box.inside if isinstance(b, Box)]
    while todo:
        yield (one := todo.pop())
        todo += [b for b in one.inside if isinstance(b, Box)]


def _alike(boxes: list[Box]) -> list[list[Box]]:
    """Boxes with the same tag: those that share a class, or else those with a price."""
    groups: list[tuple[str, set[str], list[Box]]] = []
    for box in boxes:
        classes = set(box.has.get("class", "").split()) - {"flex", "grid", "relative", "w-full"}
        group = next((g for g in groups if g[0] == box.tag and (box.tag == "li" or g[1] & classes or not g[1] and not classes)), None)
        if group:
            group[1].intersection_update(classes)
            group[2].append(box)
        else:
            groups.append((box.tag, classes, [box]))
    single = [g[2][0] for g in groups if len(g[2]) == 1 and g[2][0].prices]
    return [*(g[2] for g in groups if len(g[2]) > 1), *([b for b in single if b.tag == tag] for tag in {b.tag for b in single})]


def _is_label(words: str) -> bool:
    return len(words.split()) <= NAME and kind_of(tidy(words)) in ("label", "period") and not re.search(r"\d|\.$", words)


def _over_a_table(some: list[tuple[Box, str]]) -> list[tuple[Box, str]]:
    """The pieces up to the first table. What stands below one is a note on it, and not the name of the box."""
    return some[: next((n for n, (b, _) in enumerate(some) if b.tag == "table"), len(some))]


def _names(parts: dict[Box, list[tuple[Box, str]]], alike: bool) -> dict[Box, Box]:
    """Which piece of each card is its name: its first heading, if that is no price, or else the first short words that differ from card to card.
    alike: the boxes are of one kind. Only then can a piece that is no heading be a name."""
    often = Counter(words.lower() for some in parts.values() for words in {w for _, w in some})
    parts, named = {card: _over_a_table(some) for card, some in parts.items()}, {}
    for card, some in parts.items():
        heads = [(b, words) for b, words in some if re.fullmatch(r"h[1-6]", b.tag)]
        if any(b.tag == "h1" for b, _ in heads):  # that is the name of the page
            continue
        own = [b for b, words in heads if often[words.lower()] == 1 and not BADGE.match(words)]
        if heads and kind_of(tidy(heads[0][1])) != "price" and (own or heads):
            named[card] = own[0] if own and int(own[0].tag[1]) <= int(heads[0][0].tag[1]) else heads[0][0]
    levels = Counter(b.tag for b in named.values())
    if levels and max(levels.values()) > 1:  # plans beside each other have headings of one size
        return {card: b for card, b in named.items() if levels[b.tag] == max(levels.values())}
    if named or not alike:  # one heading among boxes without one: these are the parts of one card, not several cards
        return {}
    said_once = lambda words, some: often[words.lower()] == 1 and [w for _, w in some].count(words) == 1  # noqa: E731
    may_name = lambda words: len(words.split()) <= NAME and kind_of(tidy(words)) in ("label", "count") and not re.search(r"\d", words) and not BADGE.match(words)  # noqa: E731
    can = {card: [b for b, words in some if b.tag != "a" and may_name(words) and said_once(words, some)] for card, some in parts.items()}
    looks = Counter(look for some in can.values() for look in {(b.tag, b.has.get("class", "")) for b in some})
    for card, some in can.items():
        if some:
            most = max(looks[b.tag, b.has.get("class", "")] for b in some)
            named[card] = next(b for b in some if looks[b.tag, b.has.get("class", "")] == most)
    return named
