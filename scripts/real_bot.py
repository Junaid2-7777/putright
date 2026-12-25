"""What the scripts about two real support bots share: where things lie, how a comment is turned into the text that a person reads, and how to tell that it was edited.

The bots' texts have no licence to be copied. So data/real-bot/<service>/ holds the link, the day and at most 25 words of each answer, and the texts stay in .cache/real-bot/<service>/,
which Git ignores. scripts/fetch_real_bot.py fetches them, scripts/measure_real_bot.py uses them.
"""
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVICES = ("railway", "dify")
MOST_WORDS = 25  # of one answer or one page, in a file that everybody may read
FOOTER = re.compile(r"\n+(?:-{3,}\s*\n+)?\s*(?:\*?To (?:continue talking to|reply, just mention)|<sup>\s*(?:Help Dosu learn|\[?Did I)|<sub>|#{2,6} (?:About Dosu|Sources)\b|\*\*Sources\*\*).*\Z", re.S)


def held(service: str) -> Path:
    return ROOT / "data" / "real-bot" / service


def kept(service: str) -> Path:
    return ROOT / ".cache" / "real-bot" / service


def expected(service: str) -> dict:
    """The links, the days, the quotes and what should become of each answer, as it was written down before the first run."""
    return json.loads((held(service) / "expected.json").read_text(encoding="utf-8"))


def pages(service: str) -> Path:
    """The folder with the versions of the pages. Dify's stand in the repository, because their licence allows it. Railway's are fetched."""
    return ROOT / "data" / "pages" / "dify" if service == "dify" else kept(service) / "pages" / service


def fingerprint(text: str) -> str:
    """Tells whether a text is still the one that was read, without repeating it."""
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def as_read(body: str) -> str:
    """The text of a comment as a person reads it: without hidden notes, the marks of its sources, addresses behind links, names of people, and the lines the bot's maker puts below."""
    text = re.sub(r"<!--.*?-->", "", body.replace("\r\n", "\n"), flags=re.S)
    text = FOOTER.sub("", text)
    text = re.sub(r"\s*(?:<sup>)?(?:\[\[\d+\]\]\([^)\s]*\))+(?:</sup>)?", "", text)
    text = re.sub(r"!\[[^\]]*\]\([^)\s]*\)", "", text)
    text = re.sub(r"\[([^\]]*)\]\([^)\s]*\)", r"\1", text)
    text = re.sub(r"</?(?:sup|sub|details|summary|br|p|b|i|a|div|span)\b[^>]*>", "", text)
    text = re.sub(r",?\s*(?<![\w/`.])@[\w-]+(?:\[bot\])?", "", text)
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+\n", "\n", text)).strip()


def asked(title: str, before: str) -> str:
    """The question of an answer: the title of the thread, and what somebody wrote right before it."""
    return title.strip() + (f"\n\n{before[:600]}" if before else "")


def save(file: Path, what: object) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps(what, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
