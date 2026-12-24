"""What counts as an amount on a page, how the short blocks of a price card become one line, and which amounts got lost on the way.

On a pricing page the plan, the price and the period stand in blocks of their own: "Full seat", "$", "16", "/mo", "billed yearly". None of them says anything alone.
"""
from __future__ import annotations

import re
from collections.abc import Iterable

NUMBER = r"\d+(?:[,.'’\u00a0\u202f]\d{2,3})*(?:[.,]\d+)?"
SIGNS = "$€£¥₹₩₪₺₽₫฿₴₦"
SIGN = rf"(?<![A-Za-z{SIGNS}])(?:US|CA|AU|NZ|HK|SG|[ACRS])?[{SIGNS}]"  # US$ and A$ as well as $
CODES = "USD|EUR|GBP|INR|AUD|CAD|NZD|SGD|JPY|CHF|SEK|NOK|DKK|PLN|CZK|BRL|MXN|ZAR|AED"
PRICE = rf"(?:{SIGN} ?|(?<![A-Za-z])(?:{CODES}|Rs\.?) ?){NUMBER}(?: ?(?:[kKMB]|million|billion)\b)?|(?<![\w.,]){NUMBER} ?(?:[{SIGNS[1:]}]|(?:{CODES}|dollars?|euros?|rupees?|cents?|zł|kr)\b)"
MONEY = re.compile(PRICE)
COUNT = re.compile(rf"(?<![\w.,/#:$-]){NUMBER}(?: ?(?:%|[KMGT]i?B\b))?(?!\w|[:.,/-]\d)")  # a number that is no part of a name such as GPT-4 or v2.1
LIMIT = re.compile(r"(?i)\b(?:unlimited|no limits?|free|(?:not )?included|custom(?: pric\w+)?|pay as you go)\b")
YEAR = re.compile(r"(?:19|20)\d\d$")

QUALIFIES = re.compile(  # it says more about the price before it
    r"(?i)(?:/|per\b|an? (?:month|year|user|seat|agent|member)\b|each\b|every (?:month|year)\b|billed\b|paid\b|when (?:paying|paid|billed)\b|if (?:paid|billed)\b|for (?:the|your) first\b|one[- ]time\b|plus (?:tax|vat)\b"
    rf"|\+ ?(?:tax|vat|usage)\b|(?:excl|incl)\w* (?:tax|vat)\b|with (?:annual|yearly|monthly)\b|on (?:an? )?(?:annual|yearly|monthly)\b|of \w|(?:{CODES})\b|(?:mo|month|yr|year|user|seat|agent|member)s?\b(?: ?/|\.?$))")  # fmt: skip
LEADS = re.compile(r"(?i)(?:from|starting (?:at|from)|starts (?:at|from)|as low as|only|just|now|up to):?$")
PERIOD = re.compile(r"(?i)(?:(?:pay|bill|billed|paid|billing|prices?):? )?(?:annual(?:ly)?|yearly|monthly|(?:by|per|every) (?:the )?(?:month|year))(?: (?:billing|payments?|plan|prices?))?(?: only)?$")
ASKS = re.compile(r"(?i)(?:get|start|try|buy|contact|continue|go|switch|learn|sign|select|choose|see|view|compare|talk|request|book|download|upgrade|subscribe|explore|read|join|show|add to)\b[^\d]*$")  # the words of a button
PART = re.compile(rf"(?:(?:US|CA|AU|NZ|HK|SG|[ACRS])?[{SIGNS}]|{NUMBER}|/ ?\w+(?: ?/ ?\w+)*)$")  # a part of a price that a page keeps in a block of its own
ROW = re.compile(rf"({SIGN}){NUMBER}(?: ?\1{NUMBER})+")  # prices with nothing between them

SHORT, NAME, OWN_WORDS = 10, 4, 8  # words: the longest block that may be joined with others, a label, and a block that says enough to be the label of a price


def value(number: str) -> float:
    """1,238 and 1.238 are both 1238, 245.25 and 245,25 are both 245.25, and 1,20,000 is 120000."""
    whole, part = (m[1], m[2]) if (m := re.fullmatch(r"(.*\d)[.,](\d{1,2})|(0)[.,](\d+)", number)) and m[1] else (m[3], m[4]) if m else (number, "0")
    return float(f"{re.sub(r'[^0-9]', '', whole)}.{part}")


def worth(text: str) -> float:
    """The first price in a text, as a number."""
    return value(re.search(NUMBER, MONEY.search(tidy(" ".join(text.split())))[0])[0])


def are_cents(raised: str, before: str) -> bool:
    """Two raised digits right behind a whole price, as many shops write $19.99. One digit, or two behind other words, is a footnote mark."""
    return bool(re.fullmatch(r"\d\d", raised.strip()) and re.search(rf"[{SIGNS}] ?\d[\d,]*$", before))


def old_prices(text: str) -> list[str]:
    """Two prices with nothing between them, the first one higher: that is the old price beside the new one, whose line through it is a matter of style.
    Three of them are the steps of a price list, and each one holds."""
    return [old for row in ROW.finditer(text) if (old := _old(row))]


def _old(row: re.Match) -> str:
    prices = re.findall(NUMBER, row[0])
    return row[1] + prices[0] if len(prices) == 2 and value(prices[0]) > value(prices[1]) else ""


def tidy(text: str) -> str:
    """Prices as a reader sees them. The gap between "$19" and "per seat" is a matter of style as well, so the text does not hold it."""
    if not any(sign in text for sign in SIGNS) and "%" not in text:
        return text
    text = re.sub(rf"([{SIGNS}])\1(?=\d)", r"\1", text)  # one for the eye and one for a screen reader
    text = re.sub(rf"([{SIGNS}]) (?=\d)", r"\1", text)
    text = re.sub(rf"(?<=[a-z)])(?=[{SIGNS}]\d)", " ", text)  # From$100
    text = re.sub(rf"([{SIGNS}]{NUMBER})(?=(?:{CODES})|[a-z]{{3}})", r"\1 ", text)  # $19per seat
    text = re.sub(rf"(\d (?:{CODES}))(?=[a-z])", r"\1 ", text)
    text = re.sub(r"(?<=\d%)(?=[a-z]{2})", " ", text)
    if MONEY.search(text):
        text = re.sub(r"\b(monthly|annually|yearly|month|year)(?=[A-Z][a-z])", r"\1 ", text)  # "$19 a month, billed annuallyFor small teams"
    return ROW.sub(lambda row: " ".join(row[1] + price for price in re.findall(NUMBER, row[0])[1 if _old(row) else 0 :]), text)


def amounts(texts: str | Iterable[str]) -> dict[str, str]:
    """{amount in one spelling: as it stands there}. Prices, shares, sizes and other numbers. A year, and a number inside a name, is none."""
    found: dict[str, str] = {}
    for text in [texts] if isinstance(texts, str) else texts:
        text = tidy(text)
        for m in MONEY.finditer(text):
            number = re.search(NUMBER, m[0])[0]
            found.setdefault(f"{re.sub(r'[\s.]', '', m[0].replace(number, ''))} {value(number):g}", m[0].strip())
        for m in COUNT.finditer(MONEY.sub(lambda m: "$" * len(m[0]), text)):
            if not YEAR.match(m[0]):
                number = re.match(NUMBER, m[0])[0]
                found.setdefault(f"{value(number):g}{m[0][len(number):].strip()}", m[0].strip())
    return found


def short(said: str) -> bool:
    """A block that may be one part of a line, and not a sentence of its own."""
    return len(said.split()) <= SHORT and (not re.search(r"[.!?:]$", said) or bool(MONEY.match(said)) and len(said.split()) <= 6 or bool(LEADS.match(said)))


def lines(blocks: list[str], period: str = "", every: bool = False, label_words: int = NAME) -> tuple[list[tuple[str, bool]], str]:
    """Short blocks that follow each other, as lines that can be read alone: a price with its label before it and its period behind it.
    Returns (line, does it hold an amount) and the period that holds for what comes next. period: the one said above them. every: keep labels of one or two words as well.
    label_words: the longest label of a price. Under the name of a plan it is short, "Full seat", for "Made for small teams" says something about the plan
    and nothing about the price."""
    blocks, found = _whole(blocks), []
    kinds = [kind_of(b) for b in blocks]
    # "Monthly" and "Annually" are the two sides of a switch, and nobody can tell which one is on
    if len({b.lower() for b, k in zip(blocks, kinds, strict=True) if k == "period"}) > 1:
        blocks, kinds, period = [b for b, k in zip(blocks, kinds, strict=True) if k != "period"], [k for k in kinds if k != "period"], ""
    if _mixed(kinds):  # nobody can tell whether "10 GB" belongs to the words before it or behind it, so they stay together in their order
        return [("; ".join(b for b, k in zip(blocks, kinds, strict=True) if k not in ("ask", "period")), True)], period
    told = [k for k in kinds if k in ("label", "price", "count")]
    behind = bool(told) and told[0] != "label" and told.count("label") >= (2 if "price" in told else 1)  # "500", "seats", "10 GB", "storage"
    label, at, whole = "", 0, False  # whole: the label says enough on its own, so only a price may be about it. "1,000 API calls" is no name for "10 users"
    while at < len(blocks):
        block, kind, at = blocks[at], kinds[at], at + 1
        if kind == "period":
            period = block
        elif kind in ("price", "count"):
            more, label = [], "" if whole and kind == "count" else label
            while at < len(blocks) and kinds[at] in ("more", "period"):
                more, at = [*more, blocks[at]], at + 1
            if behind and at < len(blocks) and kinds[at] == "label":
                label, at = "", at + 1
                block = f"{block} {blocks[at - 1]}" if kind == "count" else f"{blocks[at - 1]}: {block}"
            elif label and found and found[-1][0] == label:  # it goes into this line
                found.pop()
            said = _joined(block, [*more, *([_billed(period)] if kind == "price" and period and _by_the_month(" ".join([block, *more])) else [])])
            found.append((f"{label}: {said}" if label else said, True))
            label = ""
        else:
            label = block if kind == "label" and len(block.split()) <= label_words or kind == "own" and "%" not in block else ""
            whole = kind == "own"
            if every or len(block.split()) > 2 or kind == "own" and re.search(r"[a-zA-Z]", block):
                found.append((block, kind == "own"))
    return found, period


def _by_the_month(price: str) -> bool:
    """A price that a period can belong to, and that does not name one itself. $0.99 per outcome is the same in every period, and so is nothing."""
    if re.search(r"(?i)\b(?:annual|year|yr|one[- ]time)|(?:billed|paid|paying|when) .*month|month.* (?:billed|paid)|^\D*0(?![\d.,])", price):
        return False
    return bool(re.search(r"(?i)\b(?:mo|months?|users?|seats?|agents?|members?)\b", price)) or not re.search(r"(?i)/|\bper\b", price)


def _billed(period: str) -> str:
    return re.sub(r"(?i)^pay\b", "paid", period) if re.match(r"(?i)pay|bill", period) else f"billed {period[0].lower()}{period[1:]}"


def _whole(blocks: list[str]) -> list[str]:
    """ "$", "16", "/mo" is one price, and "From", "$16" as well."""
    out: list[str] = []
    for block in blocks:
        last = out[-1] if out else ""
        sign_first = PART.match(last) and re.search(rf"[{SIGNS}]$", last) and re.match(NUMBER, block)
        lead_first = LEADS.match(last) and (MONEY.match(block) or re.match(rf"\d|[{SIGNS}]", block))
        ends_open = len(last.split()) <= 4 and re.fullmatch(rf".*\d (?:[{SIGNS}]|{CODES})|.*\d", last)
        if sign_first or lead_first:
            out[-1] = f"{out[-1]} {block}"
        elif ends_open and re.fullmatch(rf"[{SIGNS[1:]}]|{CODES}|/ ?[a-z].*|[.,]\d\d", block):
            out[-1] = f"{out[-1]}{'' if block[0] in '/.,' else ' '}{block}"
        else:
            out.append(block)
    return [tidy(b) for b in out]


def kind_of(block: str) -> str:
    """What a short block is: a price, a count, more about the price before it, a period, the words of a button, a label, or words that say enough on their own."""
    words = len(block.split())
    if PERIOD.match(block):
        return "period"
    if (price := MONEY.search(block)) and (price.start() == 0 or LEADS.match(block[: price.start()].strip())):
        return "price"
    if QUALIFIES.match(block) and not re.match(r"(?i)(?:users?|seats?|members?|agents?)$", block):
        return "more"
    if price:
        return "own"
    if re.match(r"24/7|24x7|365\b", block):  # hours of help, and nothing that a label counts
        return "own"
    if not re.search(r"\w", block):
        return "text"
    if (re.match(r"\+? ?\d", block) or LIMIT.match(block)) and words <= 2:
        return "count"
    if ASKS.match(block):
        return "ask"
    if re.search(r"\d", block) or LIMIT.search(block):
        return "own" if words <= OWN_WORDS else "text"
    return "label" if words <= NAME else "text"


def _mixed(kinds: list[str]) -> bool:
    """Words, count, words, count, words: with words at both ends, each count has two neighbours."""
    told = [k for k in kinds if k in ("label", "price", "count", "text")]
    if len(told) > 2 and told[0] == "label" and set(told[1:]) == {"count"}:  # the row of a table without the names of its columns: "Steps", 100, 100, 5. No single one of them is the number of steps
        return True
    if "count" not in told or "price" in told or told[0] == "count" or told[-1] == "count":
        return False
    return any(a == "count" and b == "label" for a, b in zip(told, told[1:], strict=False))


def _joined(price: str, more: list[str]) -> str:
    for words in more:
        plain = re.match(r"(?i)/|per\b|an? |each\b|of |USD|EUR|(?:mo|month|yr|year|user|seat|agent|member)s?\b", words)
        price += ("" if words[0] == "/" else " " if plain else ", ") + (words if plain or words[:2].isupper() else words[0].lower() + words[1:])
    return price
