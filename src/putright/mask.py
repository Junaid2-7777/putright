"""Private values stay on this computer. Before a question or an answer goes to a model, or into a trace, every e-mail address, phone number, card, bank account, order or ticket number and key in it becomes a word such as [email].

The model that writes a correction sees the word. What it writes back gets the value again, so the letter to the person who gave it reads as it should.
It goes by the form of a value, not by its meaning: a name, a street or an illness is not found. Prices, limits, versions, dates and IP addresses stay, because the checks are about them.
The line of a public page holds nothing private, so it stays as it is, and so does what a model wrote from such lines alone. What people wrote beside them is masked all the same."""
from __future__ import annotations

import base64
import binascii
import dataclasses
import json
import re
from collections import deque
from collections.abc import Callable, Iterator
from functools import lru_cache
from typing import Any

from pydantic import BaseModel
from pydantic_ai.models.wrapper import WrapperModel

from .pages import READ

EMAIL, PHONE, CARD, BANK, NUMBER, KEY, ID = "email", "phone", "card", "bank account", "number", "key", "id number"
WORD = re.compile(rf"\[(?:{'|'.join((EMAIL, PHONE, CARD, BANK, NUMBER, KEY, ID))})(?: [a-z]+)?\]", re.I)
LONG_ENOUGH = 8  # a value of this length is hidden wherever it stands again, also without the words around it
SHORT = 4  # and so is a given number of this length, unless something is counted or paid there

# What a person has not filled in yet, or a program reads from somewhere else
NOT_FILLED_IN = re.compile(r"(?i)your|example|placeholder|change.?me|dummy|insert|redacted|\.\.\.|\*\*\*|xxx|^[<{$%\[(]|^(?:os|process|env|config|settings|self|st|getpass|userdata)\b|getenv|environ|^(?:none|null|true|false|password|secret|token|required|optional|string)\W*$")
NO_THINGS = "is|was|has|as|this|does|its|yes|thanks|because|plus|times|needs|says|shows|gets|comes|goes|arrives|contains|includes|holds|fails|looks|seems|appears|remains|stays|keeps|always|sometimes|perhaps|unless|whereas"  # they end like a plural and count nothing: "order 48213 needs a refund"
COUNTED = re.compile(rf"\s?(?:%|[KMGT]i?B\b|(?:million|billion|thousand|lakh|crore)\b|(?!(?:{NO_THINGS})\b)[a-z]+s\b)")  # the word after an amount, as in "100000000 requests"
OF_MONEY = re.compile(r"(?:[$€£₹]|\b(?:USD|EUR|GBP|INR|Rs\.?))\s?$")


def _luhn(digits: str) -> bool:
    doubled = [int(d) * (1 + n % 2) for n, d in enumerate(reversed(digits))]
    return sum(d // 10 + d % 10 for d in doubled) % 10 == 0


def _is_card(found: str, *_: str) -> bool:
    digits = re.sub(r"\D", "", found)
    return 13 <= len(digits) <= 19 and digits[0] in "23456" and len(set(digits)) > 1 and _luhn(digits)


def _is_iban(found: str, *_: str) -> bool:
    text = re.sub(r"\s", "", found).upper()
    return 15 <= len(text) <= 34 and int("".join(str(int(c, 36)) for c in text[4:] + text[:4])) % 97 == 1


def _is_amount(found: str, before: str, after: str) -> bool:
    """Something that is counted or paid, a moment in Unix time, or a round number or power of two from a program."""
    if COUNTED.match(after) or OF_MONEY.search(before):
        return True
    if not found.isdigit() or len(found) > 20:
        return False
    value = int(found)
    return bool(re.fullmatch(r"1[4-9]\d{8}(?:\d{3})?", found)) or value % 1000 == 0 or any((value + n) & (value + n - 1) == 0 for n in (0, 1))


def _is_loose_number(found: str, before: str, after: str) -> bool:
    return not _is_amount(found, before, after) and not re.fullmatch(r"(?:19|20)\d\d-\d\d-\d\d", found)


# A number that somebody was given: "order 4821 is late", "order #A-5512". A figure of the service may stand beside the same words: "with a Pro account 200 pulls per hour", "in that case 429 comes back"
ONE_OF_MANY = "order|invoice|ticket|case|booking|reservation|shipment|receipt|transaction"
GIVEN = rf"(?:(?:{ONE_OF_MANY}|refund|payment)s?|account|customer|client|member|membership|reference|tracking|contract|policy|subscription)"
A_CODE = r"(?=[A-Za-z_-]*\d)[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*(?![\w-]|[.,]\d)"
MORE_OF = re.compile(r"\s?(?:/|[–—]\s?\d|[x×]\b|(?:per|each|every|more|extra|additional|further|other|new|free|paid|private|public|image|concurrent|separate|different|out of|of (?:\d+|them|the|these|those|our|your)|an? (?:second|minute|hour|day|week|month|year)(?! ago))\b)")  # after an amount: "200 per hour", "200 more pulls", "2 of 5"
A_NAME = re.compile(r"(?i)(?:ISO|IEC|RFC|PEP|KB|CVE|UTF|SHA|MD(?=5)|HTTP|GPT|EN|DIN|SOC|PCI|TLS|SSL|AES|RSA|IPV|[MO](?=365)|H(?=26[45]))-?\d[\w-]*|V\d{1,2}|\d+(?:-[a-z]{2,})+|\d+(?:[KMGT]i?B?|ms|[shdwmyx]|st|nd|rd|th)")  # of a standard, a model or a version, and "30-day", "5GB", "2nd"
A_DAY = re.compile(r"(?i)(?:19[789]|20[0-3])\d(?:-\d\d?){0,2}|\d{1,2}-\d{1,2}-(?:\d\d|\d{4})|(?:\d{1,2}-)?(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*-\d{2,4}")
A_REPLY = re.compile(r"[1-5]\d\d")  # from 100 to 599: what a server answers with, and many limits


def _is_numbered(found: str, before: str, after: str) -> bool:
    """After "order number" or "order #", where hardly anybody writes a limit."""
    return not (COUNTED.match(after) or MORE_OF.match(after) or OF_MONEY.search(before) or A_NAME.fullmatch(found))


def _is_given(found: str, before: str, after: str) -> bool:
    """After the word alone: "order 4821". Round numbers, years and what a server replies with are more often a figure of the service, so they stay."""
    if not _is_numbered(found, before, after) or A_DAY.fullmatch(found) or _is_amount(found, before, after):
        return False
    if found.isdigit():
        return len(found) > 2 and int(found) % 100 != 0 and not A_REPLY.fullmatch(found)
    return len(re.findall(r"\d", found)) > 2 and bool(re.search(r"[A-Z]|[a-z]-\d", found))


def _is_long(found: str, before: str, after: str) -> bool:
    return _is_loose_number(found, before, after) and not A_NAME.fullmatch(found) and not A_DAY.fullmatch(found)


def _is_phone(found: str, before: str, after: str) -> bool:
    return 7 <= len(re.sub(r"\D", "", found)) <= 15 and not _is_amount(found, before, after)


def _is_secret(found: str, *_: str) -> bool:
    return not NOT_FILLED_IN.search(found) and not found.replace(",", "").isdigit()


# What stands before a secret: DB_PASSWORD, PGPASSWORD, clientSecret, AWS_SECRET_ACCESS_KEY, "secret key". PASS in capitals is what a test says
A_KEY = r"(?:secret|access|api|private|account|signing|encryption|master)[ _-]?key"
SECRET = rf"\b(?:\w*(?:password|passwd|passphrase|secret|token|{A_KEY})|(?:\w+_)?pwd|\w+_pass|(?-i:[Pp]ass))"
IS = r"[\"']?\]?\s?[:=]\s?"  # also after a name in quotes, as in JSON

# A name in a program, such as db_password, credentials.token or Optional[str, and a plain word, as in "token: expires after an hour". A name with a digit is one only if its last word says what it holds: api_key2
A_NAME_OR_WORD = re.compile(r"[A-Za-z_]+(?:\.[A-Za-z_]+)*(?:\[.*)?|(?:[A-Za-z_]\w*\.)*(?:[A-Za-z_]\w*_)?[A-Za-z]*(?:pass|password|passwd|pwd|key|token|secret|creds?|credentials?)_?\d{0,2}(?:\[.*)?", re.I)
PASSED_ON = re.compile(r"(?i:(?=.*(?:pass|key|token|secret)))(?:[A-Z_]+|[a-z]+(?:_[a-z]+)+)|.*\..*")
A_LENGTH = re.compile(r"(?:[a-z]+-)*\d+-?[a-z]+|[a-z]+(?:-[a-z]+)*\W*", re.I)  # "4-digit", "30-day" and "case-sensitive!" say what a password is like


def _is_written_out(found: str, before: str, after: str) -> bool:
    """After "=" or ":" without quotes. In a file of settings, where the name is in capitals, any word may be the secret, unless it passes on what is set elsewhere: API_KEY=my_key."""
    if re.search(r"[A-Z]=$", before) and not PASSED_ON.fullmatch(found):
        return _is_secret(found)
    if ":" in before[-2:] and A_LENGTH.fullmatch(found):
        return False
    if (":" in before[-2:] or re.match(r"[ \t]*(?:[\r\n;]|$)", after)) and re.fullmatch(r"[A-Za-z]+\d+", found):  # "password: password1". In a call, as in login(token=token2), it is a name
        return _is_secret(found)
    return _is_secret(found) and not A_NAME_OR_WORD.fullmatch(found)


A_KIND = re.compile(r"(?i)(?:secret)?str(?:ing)?|text|bytes|none|null|undefined|boolean|required|optional|missing|invalid|incorrect|expired|hidden|disabled|enabled|unchanged|forgotten")


def _stands_alone(found: str, *_: str) -> bool:
    """One word after "password:" and nothing behind it is the password, unless it is the name of a kind or of a variable."""
    return _is_secret(found) and not A_KIND.fullmatch(found) and not re.search(r"(?i)pass|pwd|key|token|secret|cred|[._\[]", found)


A_WORD, ABOUT_IT = re.compile(r"[a-z]+", re.I), re.compile(r"(?i)flag|option|argument|parameter|switch|instead|here|too|again|twice")
A_PORT_OR_PATH = re.compile(r"[\d.:]+(?:/tcp|/udp)?|[~./].*", re.S)


def _is_typed(found: str, before: str, after: str) -> bool:
    """In a command, after an option such as --password. Letters alone may be the next word of a sentence about that option."""
    if NOT_FILLED_IN.search(found) or ABOUT_IT.fullmatch(found):
        return False
    return not A_WORD.fullmatch(found) or bool(re.match(r"[ \t]*(?:$|[\\\r\n|&;]|-|[\w-]+\.)", after))


def _is_after_p(found: str, before: str, after: str) -> bool:
    """-p is the password of a login, and a port, a project or a folder in most other commands."""
    return _is_typed(found, before, after) and not A_PORT_OR_PATH.fullmatch(found)


def _is_a_login(found: str, *_: str) -> bool:
    """A name and a password in Base64, as Docker keeps them under "auth" and as a browser sends them after "Basic"."""
    try:
        said = base64.b64decode(found + "=" * (-len(found) % 4), validate=True).decode("ascii")
    except (binascii.Error, ValueError):
        return False
    return said.isprintable() and ":" in said[1:-1]


def _is_told(found: str, *_: str) -> bool:
    return _is_secret(found) and not A_LENGTH.fullmatch(found)


def _is_code(found: str, before: str, after: str) -> bool:
    """Digits after "my PIN is". A number with something counted after it says how long one is."""
    return not re.match(r"[ -]?(?:digits?|characters?|chars?|letters?|numbers?|symbols?|bits?|bytes?|days?|hours?|minutes?|months?|times?)\b", after)


def _looks_random(found: str, *_: str) -> bool:
    """Capitals, small letters and digits all mixed. A checksum has no capitals, and the name of a class has next to no digits."""
    return all(len(re.findall(kind, found)) >= 4 for kind in ("[A-Z]", "[a-z]", "[0-9]")) and not NOT_FILLED_IN.search(found)


RULES: list[tuple[str, re.Pattern, Callable[..., bool] | None]] = [  # `it` is what is hidden, or else all of it. What an earlier rule has hidden is gone for the later ones
    (KEY, re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S), None),
    (KEY, re.compile(r"\b(?:(?:sk|rk|pk)[-_](?=[\w-]*\d)[\w-]{16,}|gh[pousr]_\w{20,}|github_pat_\w{20,}|xox[abeprs]-[\w-]{10,}|(?:AKIA|ASIA)[A-Z0-9]{16}|AIza[\w-]{30,}|(?:hf|npm|whsec|gsk)_(?=\w*\d)\w{20,}|glpat-[\w-]{20,}|dckr_[po]at_[\w-]{20,}|pypi-[\w-]{40,}|SG\.[\w-]{16,}\.[\w-]{16,}|eyJ[\w-]{8,}\.[\w-]{8,}(?:\.[\w-]*)?)"), _is_secret),
    (KEY, re.compile(r"(?i)\bbearer\s+(?P<it>[\w.~+/-]{16,}=*)"), lambda found, *_: _is_secret(found) and bool(re.search(r"\d", found))),
    (KEY, re.compile(r"\b[a-z][a-z+]*://[^\s/:@\"']+:(?P<it>[^\s/@\"']{4,})@"), _is_secret),
    (KEY, re.compile(rf"(?i){SECRET}{IS}(?P<quote>[\"'])(?P<it>[^\s\"']{{6,}})(?P=quote)"), _is_secret),
    (KEY, re.compile(rf"(?i){SECRET}{IS}(?P<it>[^\s\"'(),;]{{6,}})(?=[\s\"',;.)]|$)"), _is_written_out),
    (KEY, re.compile(r"(?i)(?<![^\W_])(?:password|passwd|pwd|passphrase)\s?:[ \t]?(?P<it>[^\s\"'(),;]{6,}?)(?=[.,;]?[ \t]*(?:[\r\n]|$))"), _stands_alone),
    (KEY, re.compile(rf"(?i)\bmy (?:\w+ ){{0,2}}(?:password|passwd|passphrase|secret|token|{A_KEY})\s?[:=]\s?(?P<it>[^\s\"'(),;]{{6,}}?)(?=[.,;!?]?(?:\s|$))"), _stands_alone),
    (KEY, re.compile(rf"(?i)(?<!\S)--(?:[a-z]+-)*(?:password|passwd|pass|token|secret|{A_KEY})[ =]+[\"']?(?P<it>(?!-)[^\s\"'`]{{4,}})"), _is_typed),
    (KEY, re.compile(r"\b(?:login|sshpass)\b[^\n|;&]{0,200}?\s-p[ =]?[\"']?(?P<it>(?!-)[^\s\"'`]{4,})"), _is_after_p),
    (KEY, re.compile(r"\bmysql\w*\b[^\n|;&]{0,200}?\s-p[\"']?(?P<it>(?!-)[^\s\"'`]{4,})"), _is_after_p),
    (KEY, re.compile(r"(?i)\bcurl\b[^\n|;&]{0,300}?\s(?:-u|--user)[ =]?[\"']?[^\s:\"']+:(?P<it>[^\s\"']{4,})"), _is_secret),
    (KEY, re.compile(r"(?i)\becho\s+(?:-n\s+)?[\"']?(?P<it>[^\s\"'|]{4,})[\"']?\s*\|[^\n]{0,100}?--password-stdin"), _is_secret),
    (KEY, re.compile(r"(?<![\w+/-])[A-Za-z0-9+/]{8,}={0,2}(?![\w+/=-])"), _is_a_login),
    (KEY, re.compile(r"(?i)\b(?:(?:password|passcode|passphrase|pin(?: code)?)(?:\s?[:=]\s?| (?:is|was):? )|(?:otp|cvv|cvc|security code)(?: (?:is|was))?[:= ]{1,3})(?P<it>\d{3,12})(?!\w|[.,-]\d)"), _is_code),
    (KEY, re.compile(rf"(?i)\b(?:token|secret|{A_KEY})(?: is)?[:= ]{{1,3}}(?P<it>[0-9a-f]{{24,}})(?!\w)"), _is_secret),
    (KEY, re.compile(rf"(?i)\b(?:password|passphrase|pin|secret|{A_KEY}|token)(?: here)? (?:is|was)[: ]+[\"'`]?(?P<it>(?=[^\s\"'`]*[\d!@#$%^&*])[^\s\"'`,;]{{4,}}[^\s\"'`,;.?])"), _is_told),
    (EMAIL, re.compile(r"(?<![\w.+-])(?!git@)[^\W_][\w.+-]*@(?:[^\W_](?:[\w-]*[^\W_])?\.)+[^\W\d_]{2,}\b"), None),
    (BANK, re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,3})?\b"), _is_iban),
    (CARD, re.compile(r"(?<![\w.,-])\d(?:[ -]?\d){12,18}(?![\w-]|[.,]\d)"), _is_card),
    (ID, re.compile(r"(?i)\b(?:ssn|social security (?:number|no\.?))(?: is)?[:# ]{1,3}(?P<it>\d{3}[ -]?\d{2}[ -]?\d{4})(?!\w)"), None),
    (ID, re.compile(r"(?<![\w-])(?:\d{3}-\d{2}-\d{4}|\d{4} \d{4} \d{4}|[A-Z]{5}\d{4}[A-Z])(?![\w-])"), None),  # of the USA and of India
    (NUMBER, re.compile(r"(?i)\b(?:order|ticket|invoice|account|customer|case|booking|reference|ref|shipment|tracking|contract|policy|member|membership|subscription|transaction|payment|receipt|iban|passport|licen[cs]e)"
                        r"(?: (?:number|no\.?|nr\.?|id|code|ref))?(?: is| was)?[ :#=]{1,3}(?P<it>(?=[\w-]*\d(?:[\w-]*\d){4})[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*)(?![\w-]|[.,]\d)"), _is_long),
    (NUMBER, re.compile(rf"(?i)\b{GIVEN}(?:[ -](?:number|nr|id|code|ref|reference)\b\.?| no(?=[.:]| ?#)\.?)(?: is| was)?[ :#(\"'`*]{{1,5}}(?P<it>{A_CODE})"), _is_numbered),
    (NUMBER, re.compile(rf"(?i)\b{GIVEN}(?: is| was)?[ :(\"'`*]{{0,4}}# ?(?P<it>{A_CODE})"), _is_numbered),
    (NUMBER, re.compile(rf"(?i:(?<![\w/-])(?:(?:{ONE_OF_MANY})s?|account|customer|client|member|membership|reference|tracking|contract|policy|subscription)(?: no)?(?: is| was)?)(?:-(?=\d)|[ :(\"'`*]{{1,5}})(?P<it>{A_CODE})"), _is_given),
    *[(NUMBER, re.compile(rf"\[{NUMBER}(?: [a-z]+)?\](?:,|,? and| or| &) #?(?P<it>{A_CODE})"), _is_given)] * 3,  # "orders 4821, 4822 and 4823"
    (PHONE, re.compile(r"(?<![\w+])\+\d{1,3}(?:[ .-]?\(?\d{1,5}\)?){2,6}(?![\w]|[.,]\d)"), _is_phone),
    (PHONE, re.compile(r"(?<![\w.-])\(?\d{3}\)[ -]?\d{3}[ .-]\d{4}(?![\w-])|(?<![\w.-])\d{3}(?P<between>[-.])\d{3}(?P=between)\d{4}(?![\w-])"), _is_phone),
    (PHONE, re.compile(r"(?<!\d )(?<![\w.,-])[2-9]\d{2} [2-9]\d{2} \d{4}(?![\w-]| \d|[.,]\d)"), _is_phone),
    (PHONE, re.compile(r"(?<![\w.,-])0\d{2,4}[ /-]\d{3,4}[ -]?\d{3,4}(?![\w-])"), _is_phone),
    (PHONE, re.compile(r"(?<![\w.,=-])[6-9]\d{4}[ -]?\d{5}(?![\w-]|[.,]\d)"), _is_phone),
    (PHONE, re.compile(r"(?i)\b(?:phone|mobile|cell|tel|telephone|whatsapp|call me|text me|reach me|ring me)(?: (?:number|no\.?|at|on|is|me|under))*[:. ]+(?P<it>\(?\d[\d ()./-]{5,16}\d)(?!\w)"), _is_phone),
    (NUMBER, re.compile(r"(?<![\w-])(?!(?:ISO|RFC|PEP|KB|CVE|UTF|SHA|HTTP|GPT|IEC|EN|DIN)-)[A-Z]{2,6}-(?:\d{4}-)?\d{5,}(?![\w-])"), None),
    (NUMBER, re.compile(r"(?<![\w.,/=#+-])\d{9,}(?![\w-]|[.,]\d)"), _is_loose_number),
    (KEY, re.compile(r"(?<![\w/.-])[A-Za-z0-9_-]{28,}(?![\w-])"), _looks_random),
]  # fmt: skip


WRITTEN: deque[str] = deque(maxlen=500)  # what a model wrote, if every value in it that looks private stands on a page and nobody else in that conversation gave it


@lru_cache(maxsize=64)
def _words(page: str) -> frozenset[str]:
    """So that a message full of numbers, none of them on a page, is not looked for in every page number by number."""
    return frozenset(re.findall(r"\w+", page))


def _page_lines(value: str) -> Iterator[str]:
    """The lines of all pages read so far that hold a value and say something about it. A number alone could be anybody's."""
    first = re.search(r"\w+", value)
    for page in list(READ.values()):
        at = page.find(value) if first and first[0] in _words(page) else -1
        while at >= 0:
            end = page.find("\n", at)
            if re.search(r"[^\W\d_]{2}", (line := page[page.rfind("\n", 0, at) + 1 : end]).replace(value, "", 1)):
                yield line
            at = page.find(value, end)


def _is_public(text: str, start: int, end: int) -> bool:
    """Does the value at this place belong to the line of a page, or to an answer made of such lines, that stands there from its first word to its last? The same value in somebody's own words does not."""
    value = text[start:end]
    for line in (*_page_lines(value), *(said for said in list(WRITTEN) if value in said)):
        for said in (line, line[:2000], json.dumps(line, ensure_ascii=False)[1:-1]):  # the agent gets no more of a line, and a trace holds it as JSON
            if text.find(said, max(0, end - len(said)), start + len(said)) >= 0:
                return True
    return False


class Mask:
    """The private values of one conversation, and the word that stands for each. texts: all of it, so that no word is used that somebody typed themselves."""

    def __init__(self, texts: list[str]):
        self.typed, self.words = {w.lower() for text in texts for w in WORD.findall(text)}, {}
        for text in texts:  # all of them first: a number may stand beside the word "phone" in one message, and alone in the next
            self._by_rule(text)

    def _word(self, what: str, value: str) -> str:
        if value not in self.words:
            numbered = (f"[{what}{f' {letters}' if letters else ''}]" for letters in _letters())  # with letters, because a digit could be taken for an amount
            self.words[value] = next(w for w in numbered if w not in self.typed and w not in self.words.values())
        return self.words[value]

    def _by_rule(self, text: str) -> str:
        for what, pattern, is_one in RULES:
            it = "it" if "it" in pattern.groupindex else 0

            def hidden(m: re.Match, what: str = what, is_one: Callable[..., bool] | None = is_one, it: str | int = it) -> str:
                start, end = m.span(it)
                if is_one and not is_one(m[it], m.string[max(0, start - 12) : start], m.string[end : end + 24]):
                    return m[0]
                if m[it] not in self.words and _is_public(m.string, start, end):
                    return m[0]
                return m[0][: start - m.start()] + self._word(what, m[it]) + m[0][end - m.start() :]

            text = pattern.sub(hidden, text)
        return text

    def hide(self, text: str) -> str:
        text = self._by_rule(text)
        # Also in the line of a page, if somebody gave the same value: a model that compares the two has to see that they are the same
        for value in sorted((v for v in self.words if len(v) >= LONG_ENOUGH and v in text), key=len, reverse=True):
            text = re.sub(rf"(?<!\w){re.escape(value)}(?!\w)", lambda _, word=self.words[value]: word, text)
        for value in [v for v, word in self.words.items() if SHORT <= len(v) < LONG_ENOUGH and word.startswith(f"[{NUMBER}") and v in text]:  # "order 4821 is late", and in the next message "4821 is still not here"
            text = re.sub(rf"(?<![\w.,$€£₹-]){re.escape(value)}(?![\w-]|[.,]\d)", lambda m, value=value: self.words[value] if not _is_public(m.string, m.start(), m.end()) and _is_given(value, m.string[max(0, m.start() - 12) : m.start()], m.string[m.end() : m.end() + 24]) else value, text)
        return text

    def show(self, text: str, in_json: bool = False) -> str:
        """The values again, where the model wrote the words."""
        values = {word: value for value, word in self.words.items()}

        def value_of(m: re.Match) -> str:
            value = values.get(m[0].lower(), m[0])
            return json.dumps(value, ensure_ascii=False)[1:-1] if in_json else value

        return WORD.sub(value_of, text) if values else text


def _letters() -> Iterator[str]:
    yield ""
    yield from "bcdefghijklmnopqrstuvwxyz"
    n = 0
    while True:
        n += 1
        yield f"{'z' * n}z"


def hide(text: str) -> str:
    """For good. What goes into a trace is never needed as it was."""
    return Mask([text]).hide(text)


def _deep(value: Any, change: Callable[[str], str]) -> Any:
    """Every text inside a message, whatever it is wrapped in."""
    if isinstance(value, str):
        return change(value)
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="json")
    if isinstance(value, dict):
        return {k: _deep(v, change) for k, v in value.items()}
    return [_deep(v, change) for v in value] if isinstance(value, (list, tuple)) else value


def _in_parts(message: Any, change: Callable[[str], str]) -> Any:
    """A message of Pydantic AI with its texts changed. The names of tools and the numbers of calls stay."""
    parts = [dataclasses.replace(part, **{name: _deep(getattr(part, name), change) for name in ("content", "args") if hasattr(part, name)}) for part in message.parts]
    rest = {"instructions": change(message.instructions)} if getattr(message, "instructions", None) else {}
    return dataclasses.replace(message, parts=parts, **rest)


def for_a_request(asked: dict) -> tuple[dict, Mask]:
    """A request to a chat API or to an evaluation as plain JSON, without the private values, and the mask that puts them back into the reply."""
    texts: list[str] = []
    _deep(asked, lambda text: texts.append(text) or text)
    mask = Mask(texts)
    return _deep(asked, mask.hide), mask


def _remember(parts: list, mask: Mask) -> None:
    """What this reply says from the lines of a page, so that the second model, an evaluation and the trace read the answer as they read those lines."""
    said: list[str] = []
    for part in parts:
        for name in ("content", "args"):
            value = getattr(part, name, None)
            if name == "args" and isinstance(value, str):
                try:
                    value = json.loads(value)
                except ValueError:  # the model has to write it again
                    continue
            _deep(value, lambda text: said.append(text.strip()) or text)
    bare = lambda words: re.sub(r"\W", "", words).lower()  # noqa: E731
    given = [*filter(None, map(bare, mask.words))]  # so also in another spelling, "555 267 1044" for 555-267-1044, and where no rule would find it: "4821 is on its way"
    for text in said:
        beside = text
        for value in (found := Mask([text]).words):
            beside = beside.replace(value, "")
        if not re.search(r"[^\W\d_]{2}", beside) or any(one in bare(text) or any(bare(value) in one for value in found) for one in given):
            continue  # a value alone would let the same one through in anybody's words
        if found and all(any(_page_lines(value)) for value in found):
            WRITTEN.append(text)


class MaskedModel(WrapperModel):
    """Any chat model, which never sees a private value. The gate, the ledger and the person at the desk see what was really written."""

    async def request(self, messages, model_settings, model_request_parameters):
        texts: list[str] = []
        for message in messages:
            _in_parts(message, lambda text: texts.append(text) or text)
        mask = Mask(texts)
        reply = await self.wrapped.request([_in_parts(m, mask.hide) for m in messages], model_settings, model_request_parameters)
        parts = [dataclasses.replace(part, args=mask.show(part.args, in_json=True)) if isinstance(getattr(part, "args", None), str) else dataclasses.replace(part, **{name: _deep(getattr(part, name), mask.show) for name in ("content", "args") if hasattr(part, name)}) for part in reply.parts]
        _remember(parts, mask)
        return dataclasses.replace(reply, parts=parts)
