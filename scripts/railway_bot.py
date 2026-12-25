"""The support bot in the public forum of Railway, a hosting service (station.railway.com), and Railway's own pages on the days of its answers. Reads public pages only.

Neither the forum nor the pages have an open licence. The copies stay in .cache/real-bot/railway/. data/real-bot/railway/pages.json names each copy and its fingerprint.
"""
import gzip
import json
import re
import shutil
import time
import urllib.request
from html import unescape

import real_bot

from putright.pages import markdown

ARCHIVE, PAUSE = "https://web.archive.org/web", 1.0  # seconds between two requests to the same site
STRING = r'"(?:[^"\\]|\\.)*"'
COMMENT = re.compile(rf"markdown:({STRING})\}}?,(?:createdBy|author):\$R\[(\d+)\](=\{{)?")
OPEN = re.compile(r"OPEN|AWAITING_\w+")  # the forum's words for a thread that waits for somebody. The others: SOLVED, CLOSED, ARCHIVED, DUPLICATE


def get(address: str) -> str:
    for again in range(4):
        try:
            request = urllib.request.Request(address, headers={"User-Agent": "Mozilla/5.0 (reading only)", "Accept": "text/html"})
            with urllib.request.urlopen(request, timeout=60) as reply:
                body = reply.read()
            time.sleep(PAUSE)
            return (gzip.decompress(body) if body[:2] == b"\x1f\x8b" else body).decode("utf-8", "replace")
        except OSError as error:
            why = error
            time.sleep(5 * (again + 1))
    raise SystemExit(f"{address} could not be read: {why}")


def plain(word: str) -> str:
    """A string as it stands in a script on the page. It knows two ways to write a letter that JSON does not."""
    return json.loads(re.sub(r"\\(x[0-9A-Fa-f]{2}|.)", lambda m: f"\\u00{m[1][1:]}" if len(m[1]) == 3 else m[1] if m[1] in "'`$" else m[0], word, flags=re.S))


def _by_a_bot(html: str, number: str, here: int) -> bool:
    """The page describes each person once and refers to that place afterwards."""
    at = here if here >= 0 else html.find(f"$R[{number}]={{id:")
    found = re.search(r"isBot:!(\d)", html[at : at + 2500]) if at >= 0 else None
    return bool(found) and found[1] == "0"


def comments(html: str) -> list[dict]:
    """The comments of a thread in the order of their time, the first question first. The author is only looked at for the forum's own mark of a bot."""
    began = re.search(rf"thread:\$R\[\d+\]=\{{.*?subject:{STRING},createdAt:\"([^\"]+)\"", html, re.S)
    out = []
    for m in COMMENT.finditer(html):
        first = ",author:" in m[0]
        when = began[1] if first and began else re.search(r'createdAt:"([^"]+)"', html[m.end() : m.end() + 6000])[1]
        out.append({"at": when, "bot": _by_a_bot(html, m[2], m.end() if m[3] else -1), "text": real_bot.as_read(plain(m[1]))})
    return sorted(out, key=lambda c: c["at"])


def answers(address: str) -> list[dict]:
    """Every comment of the bot in a thread."""
    html = get(address)
    title, status = plain(re.search(rf"thread:\$R\[\d+\]=\{{.*?subject:({STRING})", html, re.S)[1]), re.search(r'thread:\$R\[\d+\]=\{.*?status:"([A-Z_]+)"', html, re.S)[1]
    out, before = [], ""
    for c in comments(html):
        if not c["bot"]:
            before = c["text"]
            continue
        out.append({"url": address, "date": c["at"][:10], "open": bool(OPEN.fullmatch(status)), "question": real_bot.asked(title, before), "answer": c["text"]})
    return out


def texts(rows: list[dict]) -> list[dict]:
    """All answers of the bot in the threads of these rows."""
    return [a for address in dict.fromkeys(r["url"] for r in rows) for a in answers(address)]


def words(html: str) -> str:
    """What stands on a page from its title on, without markup. So neither a new entry in the menu nor a change in how the program reads pages alters its fingerprint."""
    text = re.sub(r"(?is)<(script|style|svg|head|template)\b.*?</\1>|<!--.*?-->", " ", html)
    text = text[max(0, text.find("<h1")) :]
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", text)).split())


def raw(address: str, copy: str) -> str:
    """A page as web.archive.org took it at a moment, or "live": as it is now. It is kept, so it is asked for once."""
    file = real_bot.kept("railway") / "raw" / f"{re.sub(r'[^a-z]+', '-', address)}-{copy}.html"
    if not file.exists():
        html = get(f"https://{address}" if copy == "live" else f"{ARCHIVE}/{copy}id_/https://{address}")
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(html, encoding="utf-8", newline="\n")
    return file.read_text(encoding="utf-8")


def fetch_pages() -> list[str]:
    """Build the folder of versions that the program reads, each page turned into Markdown by the program itself. Returns the pages that are not as they were read."""
    folder, plan, other = real_bot.pages("railway"), json.loads((real_bot.held("railway") / "pages.json").read_text(encoding="utf-8")), []
    shutil.rmtree(folder, ignore_errors=True)  # made anew each time, because the program may read pages better by now
    folder.mkdir(parents=True)
    (folder / "service.json").write_bytes((real_bot.held("railway") / "service.json").read_bytes())
    for day, some in plan["versions"].items():
        (folder / day).mkdir()
        for name, copy in some.items():
            page = plan["copies"][copy]
            html = raw(page["address"], page["copy"])
            (folder / day / name).write_text(markdown(html), encoding="utf-8", newline="\n")
            if real_bot.fingerprint(words(html)) != page["fingerprint"]:
                other.append(f"{day}/{name}")
    return other
