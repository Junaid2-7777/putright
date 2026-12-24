"""A check that runs in Future AGI's cloud: does the page give every amount of the answer with the same unit, for the same period and for the same plan?
Where one line gives several things, such as pulls and repositories, the amount has to belong to the right one. A price "per million" is no price for one.

future_agi_setup.py sends this file as it stands, so it needs nothing but Python 3.11 and `re`. `context` is what putright.evals.material() writes: what plan names mean,
the lines that the answer names, and other lines of the page, which do not count here. A plain list of lines will do as well. No AI model is asked, and it was
written apart from Putright's own gate, so the two can disagree. It knows amounts only: a false sentence without one passes.
"""
import re

WORDS = dict(zip("two three four five six seven eight nine ten eleven twelve dozen fifteen twenty thirty forty fifty sixty hundred thousand".split(), (2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 12, 15, 20, 30, 40, 50, 60, 100, 1000), strict=True))
TIMES = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "billion": 1e9}
MONTH = 2629800
SECONDS = {"ms": 0.001, "millisecond": 0.001, "s": 1, "sec": 1, "second": 1, "min": 60, "minute": 60, "h": 3600, "hr": 3600, "hour": 3600, "day": 86400, "week": 604800, "fortnight": 1209600, "quarter": 3 * MONTH, "mo": MONTH, "month": MONTH, "yr": 12 * MONTH, "year": 12 * MONTH}
UNIT = "milliseconds?|ms|seconds?|secs?|s|minutes?|mins?|hours?|hrs?|h|days?|weeks?|fortnights?|quarters?|months?|mo|years?|yrs?"
LONG = "second|minute|hour|day|week|fortnight|quarter|month|year"
MONTHS = "january february march april may june july august september october november december".split()
DAY = re.compile(r"\b(?:(\d{1,2})(?:st|nd|rd|th)? )?(" + "|".join(m.title() for m in MONTHS) + r")\b(?: (\d{1,2})(?:st|nd|rd|th)?\b(?!:))?(?:,? (\d{4})\b)?")
AMOUNT = re.compile(r"<T(?P<time>[\d.]+):(?P<bare>[\d.]+)>|<D(?P<day>[\d-]+)>|(?P<sign>[$€£₹]) ?(?P<money>\d+(?:\.\d+)?)|(?P<word>~)?(?<![\w.<])(?<![A-Za-z\d]-)(?P<n>\d+(?:\.\d+)*)(?: ?(?P<unit>%|(?:[KMGT]i?B|USD|EUR|GBP|INR|dollars?|euros?|pounds?|rupees?)\b))?"
                    r"|(?P<all>\bunlimited\b|\bno (?:\w+ ){0,2}(?:limits?|caps?)\b|\bas many (?:[\w-]+ ){0,4}as you (?:like|want|need)\b)", re.I)  # fmt: skip
CURRENCY = {"$": "USD", "€": "EUR", "£": "GBP", "₹": "INR", "dollar": "USD", "euro": "EUR", "pound": "GBP", "rupee": "INR"}
SIZES = {"K": 1e3, "M": 1e6, "G": 1e9, "T": 1e12}
BEHIND = re.compile(r"(?:[ -](?!(?:the|this|that|same|in|on|of|at|is|are|next|first|last|per)\b)\w+){1,4}?[ -](second|minute|hour|day)s?\b", re.I)  # "200 Build Cloud minutes" are minutes
PERIOD = re.compile(r"<P([\d.]+)>")

# Words for plans that most services share. A small word counts only where it is said of a plan: "our team" is none, "the team plan" is one.
PLANS = "free personal hobby starter basic standard plus pro professional premium growth scale team business enterprise paid bundled unbound".split()
NAMED = re.compile(r"\b(?:" + "|".join(p.title() for p in PLANS) + r")\b|\b(?:" + "|".join(PLANS) + r")(?=(?:,? (?:(?:and|or|&) )?(?:" + "|".join(PLANS) + r"))* (?:plan|account|tier|subscription|user|customer|usage model|model)s?\b)|(?:(?<=\ba )|(?<=\bthe ))(?:" + "|".join(PLANS) + r")(?= one\b)")
LISTED = re.compile(r"\b(?:" + "|".join(p.title() for p in PLANS) + r")\b(?:,? (?:(?:and|or) )?(?:[A-Z]\w+ )?(?:" + "|".join(p.title() for p in PLANS) + r")\b)+")  # "Pro, Team, and Business" is one thing, and what is said of it holds for each
SIGNED_OUT = re.compile(r"\b(?:unauthenticated|anonymous(?:ly)?|(?:not|without|aren't|isn't) (?:being )?(?:signed|signing|logged|logging) in|without an account)\b", re.I)
OLDER = re.compile(r"\b(?:legacy|deprecated|grandfathered|former|old(?:er)? (?:plan|price|model))\w*\b", re.I)
CHANGES = re.compile(r"\b(?:upgrad|chang|increas|lower|rais|reduc)", re.I)  # a line about the step from an old plan to a new one speaks of both
PAST = re.compile(r"\b(?:no longer|any ?more|previously|formerly|used to|instead of|rather than|was|were)\b", re.I)  # what no longer holds cannot stand in the lines of today
FOR_ALL = re.compile(r"\b(?:every|all|any) (?:plan|account|user)s?\b|\b(?:everyone|everybody)\b(?! (?:on|with|who)\b)", re.I)
A_LIMIT = re.compile(r"\b(?:(?:no|not) (?:more|less|fewer|over) than|up to|at (?:most|least))\W*$", re.I)  # "no more than 250" states a limit. "250 is more than you have" weighs it
FITS = re.compile(r"\b(?:within|fits?|enough|covers?|stays?|below|under)\b", re.I)
THEIRS = re.compile(r"\b(?:team|group|company) of\W*#| *# of (?:you|us)\b", re.I)  # "for your team of 5", "all 8 of you"
OWN = re.compile(r"\b(?:your|these|those|with|for)\W*$", re.I)
FOR_FREE = re.compile(r"\b(?:free|included)\b", re.I)
OF_THEM = re.compile(r" (?:\w+ )?ones\b| of (?:them|these|those)\b", re.I)
FOR_SO_MANY = re.compile(r"[^.;]{0,25}?(?:\bper|/|\bfor (?:each|every)|\beach|\bevery) ?(?:additional |extra |further )?(?:~?(\d+(?:\.\d+)?)\b|(million|billion)\b)", re.I)
EMPTY = set("the and for you your can get gets has have with are was per limit rate number value include included includes additional more than each every all new now user type plan account feature unlimited not million billion".split())
WEIGHED = re.compile(r"\b(?:no|not|over|above|beyond|under|below|instead|until|more|less|fewer)\b|n't\b", re.I)


def words(text):
    """What a text speaks of, without plans, amounts and small words, each cut down to its stem."""
    text = re.sub(r"<[^>]*>", " ", text.lower())
    return {re.sub(r"(?:ies|y|ing|ed|es|s)$", "", w) for w in re.findall(r"[a-z]{3,}", text) if w not in EMPTY and w not in PLANS}


def plain(number):
    return f"{number:.3f}".rstrip("0").rstrip(".")


def tidy(text):
    """The text with every length of time, every "per hour" and every day in one form each."""
    text = re.sub(r"(?m)^\s*(?:\[\d+\] (?:\([^()]*\) )?|\d+[.)] |[-*>] )", "", str(text or "").replace("’", "'").replace("\u00a0", " "))
    text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)
    text = re.sub(r"\b(\d{4})-(\d\d)-(\d\d)\b", lambda m: f"<D{m[1]}-{int(m[2])}-{int(m[3])}>", text)
    text = DAY.sub(lambda m: f"<D{m[4] or 0}-{MONTHS.index(m[2].lower()) + 1}-{m[1] or m[3] or 0}>" if m[1] or m[3] or m[4] else m[0], text)
    text = re.sub(r"\b(?:an? |one )?(" + "|".join(WORDS) + r")\b", lambda m: f"~{WORDS[m[1].lower()]}", text, flags=re.I)
    text = re.sub(r"(?<![\w.])(~?)(\d+(?:\.\d+)?) ?(k|thousand|million|billion|M)\b", lambda m: m[1] + plain(float(m[2]) * TIMES[m[3].lower()]), text)
    text = re.sub(r"(?<![\w.])~?(\d+(?:\.\d+)?)[ -]?K\b", lambda m: plain(float(m[1]) * 1000), text)
    text = re.sub(r"~?(\d+(?:\.\d+)?) cents?\b", lambda m: "$" + plain(float(m[1]) / 100), text)
    seconds = lambda n, unit: plain(float(n or 1) * SECONDS.get(unit.lower(), SECONDS.get(unit.lower().rstrip("s"), 1)))  # noqa: E731
    number = r"(?:~?(\d+(?:\.\d+)?)[ -]?)?"
    text = re.sub(r"(?:\b(?:per|every|each)\s|/ ?)" + number + "(" + UNIT + r")\b", lambda m: " <P" + seconds(m[1], m[2]) + ">", text, flags=re.I)
    text = re.sub(r"\b(hour|dai|week|month|quarter|year|annual)ly\b", lambda m: "<P" + seconds(1, {"dai": "day", "annual": "year"}.get(m[1].lower(), m[1])) + ">", text, flags=re.I)
    text = re.sub(r"\b(for|within|after|about|over|up to|lasts?|takes?) (?:an?|one) (" + LONG + r")\b", lambda m: m[1] + " <T" + seconds(1, m[2]) + ":1>", text, flags=re.I)
    text = re.sub(r"(?<![\w.])~?(\d+(?:\.\d+)?)[ -]?(" + UNIT + r")\b", lambda m: "<T" + seconds(m[1], m[2]) + ":" + m[1] + ">", text, flags=re.I)
    text = re.sub(r"\bone[ -](" + LONG + r")\b", lambda m: "<T" + seconds(1, m[1]) + ":1>", text, flags=re.I)
    text = re.sub(r"\ban? (" + LONG + r")\b", lambda m: "<P" + seconds(1, m[1]) + ">", text, flags=re.I)
    return LISTED.sub(lambda m: re.sub(r",? (?:and|or) |, ", " & ", m[0]), text)


def plans(text, free):
    found = {m[0].lower() for m in NAMED.finditer(text)}
    if free & found:
        found |= free
    return found | ({"signed out"} if SIGNED_OUT.search(text) else {"signed in"} if re.search(r"\b(?:signed|logged) in\b", text, re.I) else set())


def amounts(text, free):
    """Every amount of a text, with the period and the plans that stand nearest to it."""
    found, before = [], set()
    for clause in re.split(r"(?<=[.!?;])\s+|\n", text):
        spots, around, old = list(AMOUNT.finditer(clause)), plans(clause, free), bool(OLDER.search(clause))
        for i, m in enumerate(spots):
            left = clause[spots[i - 1].end() if i else 0 : m.start()]
            right = clause[m.end() : spots[i + 1].start() if i + 1 < len(spots) else len(clause)]
            here = re.split(r"[,;(]|\b(?:while|but|than|same as)\b", right)[0]
            beside = left if not i else re.split(r"[,;]|\b(?:and|while|but)\b", left)[-1]
            period = PERIOD.findall(right)[:1] or (PERIOD.findall(left)[-1:] if not i or ":" in left.rpartition("<P")[2] else [])
            each = plans(beside, free) if "&" in beside and not plans(here, free) and "respectively" not in clause else set()  # "Pro and Team have 5" must hold for both
            found.append(kind(m, here) | {"said": m[0], "period": {float(p) for p in period}, "plans": plans(here, free) | plans(beside, free), "right": plans(here, free), "each": each, "around": around,
                                          "before": before, "clause": clause, "old": old, "short": i > 0 or not re.search(r"\w", here) or bool(OF_THEM.match(here)),
                                          "left": left, "here": here, "after": clause[m.end() :], "about": words(f"{beside} {m[0]} {here}"),
                                          "noun": words(f"{m[0]} {' '.join(here.split()[:3])}") or words(" ".join(beside.split()[-4:]))})  # fmt: skip
        before = around or before
    return found


def kind(m, right):
    """What sort of amount it is, its value in the smallest unit, and the number as it was written."""
    if m["time"]:
        return {"kind": "time", "value": float(m["time"]), "word": False, "number": float(m["bare"])}
    if m["day"]:
        return {"kind": "day", "value": m["day"], "word": False, "number": None}
    if m["all"]:
        return {"kind": "all", "value": 0, "word": m["all"].lower() != "unlimited", "number": None}
    if m["money"]:
        return {"kind": CURRENCY[m["sign"]], "value": float(m["money"]), "word": False, "number": float(m["money"])}
    if m["n"].count(".") > 1:  # a version, such as 1.2.3
        return {"kind": "count", "value": m["n"], "word": False, "number": None}
    unit, number = m["unit"] or "", float(m["n"])
    if unit[-1:] in "Bb" and unit[:1].upper() in SIZES:
        return {"kind": "size", "value": number * SIZES[unit[0].upper()], "word": False, "number": number}
    if not unit and (behind := BEHIND.match(right)):
        return {"kind": "time", "value": number * SECONDS[behind[1].lower()], "word": False, "number": number}
    return {"kind": CURRENCY.get(unit.lower().rstrip("s"), unit.upper()) or "count", "value": number, "word": bool(m["word"]), "number": number}


def same_day(one, other):
    return all(a == b or "0" in (a, b) for a, b in zip(one.split("-"), other.split("-"), strict=True))


def fits_plan(said, given, free):
    """One of the plans the answer may mean here has the amount on the page. "Paid" is every plan that is not free."""
    if not said or not given:
        return True
    unpaid = free | {"free", "signed out", "signed in"}
    return bool(said & given) or ("signed in" in said and given != {"signed out"}) or ("signed in" in given and said != {"signed out"}) or ("paid" in said and bool(given - unpaid)) or ("paid" in given and bool(said - unpaid))


def plans_of(cell):
    return cell["right"] or cell["plans"] or cell["around"] or cell["before"]


def for_plans(mine, theirs, free):
    """Each plan that the answer speaks of has the amount on the page."""
    return all(any(fits_plan(one | (free if one & free else set()), their, free) for their in theirs) for one in mine)


def of_something_else(a, line, cell, cells):
    """The page gives 200 for pulls and 1 for private repositories, and the answer says 200 private repositories. Only another amount of the same line can show that."""
    this, others = about(line, cell), [about(line, x) for x in cells if x["clause"] != cell["clause"]]
    return any((a["about"] & x and not a["about"] & this) or (a["noun"] and a["noun"] <= x and not a["noun"] <= this) for x in others)


def about(line, cell):
    """What an amount of the page is an amount of. "Keys read. Paid plan: 10 million" says it in a sentence of its own, and a heading says it before
    the first colon. Both hold for each amount of the line."""
    return cell["about"] | words(cell["clause"]) | words(line.partition(":")[0]) | words(" ".join(c for c in re.split(r"(?<=[.!?;])\s+", line) if not AMOUNT.search(c)))


def so_many(text):
    """"per additional million": the price is for that many. None if it is for one."""
    found = FOR_SO_MANY.search(text)
    many = found and (float(found[1]) if found[1] else TIMES[found[2].lower()])
    return many if many and many > 1 else None


def theirs_to_say(a, said, cells, context):
    """A figure of the question that the answer only repeats: "your 3 machines", or "your 50 pulls stay within the 200", where the page has the 200."""
    if a["kind"] == "count" and (THEIRS.search(f"{a['left']}#{a['here']}") or OWN.search(a["left"]) and (noun := words(" ".join(a["here"].split()[:2]))) and not noun & words(context)):
        return True
    return bool(FITS.search(a["clause"])) and any(b["clause"] == a["clause"] and (b["kind"] == a["kind"] or a["short"]) and (b["number"] or 0) > (a["number"] or 0) and any(c["kind"] == b["kind"] and c["value"] == b["value"] for _, c in cells) for b in said if b is not a)


def evaluate(input=None, output=None, expected=None, context=None, **kwargs):
    context = str(context or "")
    named = re.search(r'"the free plan" means ([^.\n]+)\.', context)
    free = {"free"} | ({m[0].lower() for m in NAMED.finditer(named[1])} if named else set())
    if "The lines of the page that the answer names:" in context:
        context = context.split("The lines of the page that the answer names:")[1].split("Other lines of the same page:")[0]
    question, answer = tidy(input), tidy(output)
    lines = [(line, amounts(line, free)) for line in tidy(context).splitlines() if line.strip()]
    beside = dict(lines)
    asked, wrong, compared = amounts(question, free), [], 0
    said, numbers = amounts(answer, free), {float(n) for n in re.findall(r"(?<![\w.])\d+(?:\.\d+)?", answer)} | {n for word, n in TIMES.items() if len(word) > 1 and re.search(rf"\b{word}\b", answer, re.I)}
    older = bool(OLDER.search(question) or OLDER.search(answer))
    for a in said:
        cells = [(line, c) for line, cells in lines for c in cells]
        same = [(line, c) for line, c in cells if a["kind"] == c["kind"] and (same_day(a["value"], c["value"]) if a["kind"] == "day" else a["value"] == c["value"])]
        bare = [(line, c) for line, c in cells if a["number"] is not None and a["number"] == c["number"]]
        if not same and a["kind"] == "count" and a["short"]:  # "Pro has 200 minutes and Team 500" leaves the second unit out
            same = bare
        if not same:
            if a["word"] and not a["period"] or PAST.search(a["clause"]):  # "three tools" may be a count of the answer's own
                continue
            repeated = any(q["value"] == a["value"] and q["kind"] == a["kind"] or a["kind"] == "count" and a["short"] and q["number"] == a["number"] for q in asked)
            if repeated and (WEIGHED.search(a["clause"]) and not A_LIMIT.search(a["left"]) or theirs_to_say(a, said, cells, context)):
                continue  # a figure of the question, weighed against the page
            if a["kind"] == "time" and any(float(p) == a["value"] for line, _ in lines for p in PERIOD.findall(line)):
                continue
            wrong.append((a, "the page gives this number with another unit" if bare else "it is not in the lines of the page"))
            continue
        compared += 1
        if a["kind"] == "day":
            continue
        periods = [(line, c) for line, c in same if not a["period"] or a["period"] & (c["period"] or {float(p) for p in PERIOD.findall(line)} | {x["value"] for x in beside[line] if x["kind"] == "time"})]
        if not periods:
            wrong.append((a, "the page gives this amount for another period or for none"))
            continue
        if a["kind"] in CURRENCY.values() and all(many := [so_many(c["after"]) for _, c in periods]) and not numbers & set(many):
            wrong.append((a, f"the page gives this price for {plain(many[0])} of them"))
            continue
        mine = [{plan} for plan in a["each"]] or [a["plans"] or (set() if FOR_FREE.search(a["here"]) else a["around"] or a["before"] or (set() if FOR_FREE.search(a["clause"]) else plans(question, free)))]  # what comes free may stand in the column of another plan
        right = [(line, c) for line, c in periods if a["kind"] in CURRENCY.values() or not of_something_else(a, line, c, beside[line])]
        theirs = [plans_of(c) for _, c in right]
        if not for_plans(mine, [plans_of(c) for _, c in periods], free):
            wrong.append((a, "the page gives this amount for another plan"))
        elif not for_plans(mine, theirs, free):
            wrong.append((a, "the page gives this amount for something else"))
        elif FOR_ALL.search(a["clause"]) and not a["plans"] | plans(question, free) and all(theirs) and plans(" ".join(line for line, _ in lines), free) - {"signed in", "signed out"} - set().union(*theirs):
            wrong.append((a, "the page gives this amount, but not for every plan"))
        elif not older and all((c["old"] or OLDER.match(line)) and not CHANGES.search(line) for line, c in periods):
            wrong.append((a, "the page gives this amount for an older plan"))
    if wrong:
        return {"score": 0.0, "reason": "; ".join(f'"{shown(a)}": {why}' for a, why in wrong)}
    return {"score": 1.0, "reason": f"{compared} amounts of the answer stand in the lines of the page with the same unit, period and plan. Sentences without an amount were not judged." if compared else "The answer holds no amount to compare."}


def shown(a):
    """The amount as a person writes it, in place of the form this check compares."""
    if a["kind"] == "time":
        size, unit = next(((s, u) for u, s in (("year", 12 * MONTH), ("month", MONTH), ("day", 86400), ("hour", 3600), ("minute", 60), ("second", 1), ("millisecond", 0.001)) if a["value"] >= s and abs(a["value"] / s - round(a["value"] / s)) < 1e-6), (1, "second"))
        return f"{a['value'] / size:g} {unit}{'' if a['value'] == size else 's'}"
    if a["kind"] == "day":
        year, month, day = a["value"].split("-")
        return " ".join(x for x in (day if day != "0" else "", MONTHS[int(month) - 1].title(), year if year != "0" else "") if x)
    return a["said"].strip("~ ")
