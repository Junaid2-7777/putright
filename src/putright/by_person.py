"""What a person at the desk writes: the answer to a question that stayed open, or an answer of their own instead of a correction.

Nothing here is proven, and whoever reads it is told so. The pages are compared with it for a warning, never for a refusal: the person may know what no page says."""
from __future__ import annotations

from .fact_gate import ALONE, loose
from .lab import Lab, LabDown
from .pages import Pages
from .snippets import answer_imports, blocks_to_use, choices, one_is_enough
from .tie import FINE as STANDS
from .tie import around

MARK = "A person wrote this answer. No program has checked it."
NEEDS = "I gave you an answer that needs correcting."


def signed(text: str) -> str:
    return f"{text.strip()}\n\n{MARK}"


def letter(text: str, answered: str) -> str:
    return f"On {answered} {NEEDS}\n\n{signed(text)}"


def plain(body: str) -> str:
    """The person's own words, without what this program wrote around them. Any other text is returned as it is."""
    if not body.rstrip().endswith(MARK):
        return body
    text = body.rstrip().removesuffix(MARK).rstrip()
    first, _, rest = text.partition("\n\n")
    return rest if first.endswith(NEEDS) else text


def check(text: str, version: str, roots: tuple[str, ...]) -> tuple[str, dict]:
    """What is watched from now on: like an answer that was settled by hand, it is read again as soon as the pages say something new about it. Of code, the imports are looked up on each release."""
    if roots:
        return "imports", {"imports": answer_imports(text, roots), "by_person": True}
    return "pages", {"lines": [], "standing": STANDS, "why": "", "by_hand": version, "by_person": True}


def doubts(text: str, question: str, there: Lab | Pages, roots: tuple[str, ...]) -> list[str]:
    """What the person should look at once more before it goes out, in plain words. An empty list says nothing about whether the text is right.
    That something does not exist is on no page, and it is what most open questions are about, so a person may say it without a warning."""
    if roots:
        try:
            found = one_is_enough(choices(blocks_to_use(text), roots), there.ready().probe(answer_imports(text, roots)))
        except LabDown:
            return ["the test lab is down, so the imports could not be looked up"]
        return [f"{name or module} is not in {module} on {there.version}" if name else f"{module} is not there on {there.version}" for (module, name), verdict in found.items() if verdict == "missing"]
    every = there.ready().statements()
    near = [str(every[i]) for i in around(question, text, there)]
    plain_words = lambda reason: reason.split(". ")[0].replace("none of the statements", "none of the lines I compared it with").replace("no statement", "no line I compared it with").replace("the statements", "the lines")  # noqa: E731
    return [plain_words(reason) for reason in loose(text, near, question, there.names) if ALONE not in reason]


def warning(found: list[str]) -> str:
    return f"Please look at this once more: {'; '.join(found)}. If you know that it is right, send it anyway."
