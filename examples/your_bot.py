"""Connect a bot you already have. It makes three calls: one after each answer it gives, one to collect what a person approved, and one just before it sends a letter.

    PUTRIGHT_BOT_KEY=... uv run python examples/your_bot.py        `uv run putright serve` prints the key when it starts

The recorded run takes no calls, neither on the website nor from `uv run putright demo`. `uv run putright serve` starts a copy that does. Without the key of an AI provider it keeps the answers, but reads and corrects none about a page.
"""
import json
import os
import zlib
from pathlib import Path

import httpx

KEY = os.getenv("PUTRIGHT_BOT_KEY", "")
putright = httpx.Client(base_url=os.getenv("PUTRIGHT", "http://127.0.0.1:8017"), headers={"x-bot-key": KEY}, timeout=30)
answers = {"How many images can I pull with a free account?": "Signed in with a free account, you can pull 40 images per hour."}  # what your bot says, wherever you keep it. Docker announced this limit in 2025 and never applied it


def remember(person: str, question: str, answer: str, open: bool = True, day: str | None = None) -> dict:
    """Call this after each answer. From now on Putright watches over it. When the conversation is closed, call it once more with open=False:
    then this person only hears of a change within the first 30 days, or 180 if it is about money or a figure went down. Returns how many answers were taken, and how many it had already.
    day: such as "2026-12-24", for an answer of an earlier day. Left out, the answer counts as given today. The same answer is kept once for each day, so do not send old ones without it."""
    return putright.post("/api/answers", json=[{"person": person, "question": question, "answer": answer, "open": open, "date": day}]).raise_for_status().json()


def replace(question: str, old: str, new: str, part: str = "") -> None:
    """The bot stops repeating the old answer. new is empty if it was taken back: then the bot has no answer to this question, and a person should give one.
    part: if only some words of a longer answer were wrong, one line for each place. new stands for them alone, and the rest of the answer stays."""
    places, rest = part.split("\n"), old
    for words in places if part else []:
        rest = rest.replace(f"{words} ", "").replace(words, "")
    for asked, said in answers.items():
        only_part = bool(part) and all(words in said for words in places)
        if part and new and said and said == rest.strip() and asked == question:  # these words were taken back before, and now there is something to say in their place
            answers[asked] = f"{new} {said}"
        elif said == old or asked == question and (not said or only_part or old in said):  # any other answer to this question is newer than the old one
            if only_part:
                for words in places[1:] if new else places:
                    said = said.replace(f"{words} ", "").replace(words, "")
                answers[asked] = said.replace(places[0], new).strip()
            else:
                answers[asked] = said.replace(old, new) if said and new else new


def mine(number: int, sent: bool = True) -> bool:
    """Ask for a letter just before sending it. If your helpdesk has asked for it before, the answer is no, and nobody gets it twice. sent=False gives it back."""
    reply = putright.post("/api/sent", json={"numbers": [number], "channel": "bot", "sent": sent}).raise_for_status()
    return number in reply.json()["yours"]


def collect(send, saved: Path) -> None:
    """Call this every few minutes. send(person, message) is how your bot writes to somebody. saved is a small file: how far the bot got, the letter it is about to send, and its answers.
    If sending fails or the program stops in the middle, the next call gives that letter back and goes on from there, and nobody before it is written to twice.
    Only if the program was killed at the very moment of sending, nobody can know whether that one letter went out. Then it is sent again."""
    kept = {"done": 0, "sending": 0} | (json.loads(saved.read_text(encoding="utf-8")) if saved.exists() else {})

    def keep(**now: int) -> None:
        kept.update(now, answers=answers)
        fresh = saved.with_suffix(".new")
        fresh.write_text(json.dumps(kept, indent=1), encoding="utf-8")
        fresh.replace(saved)  # in one step, so the file is never half written

    if stopped := kept["sending"]:
        mine(stopped, sent=False)
    for change in putright.get("/api/corrections", params={"after": kept["done"]}).raise_for_status().json():
        if change["number"] != stopped:  # else the bot has the new answer already
            replace(change["question"], change["old_answer"], change["new_answer"], change.get("part", ""))
        if change["send"]:  # most changes are for the bot alone
            keep(sending=change["number"])
            if mine(change["number"]):
                send(change["person"], change["message"])
        keep(done=change["number"], sending=0)


if __name__ == "__main__":
    saved = Path(f"your-bot-{zlib.crc32(KEY.encode())}.json")  # every ledger counts for itself, and has a key of its own
    if saved.exists():
        answers.update(json.loads(saved.read_text(encoding="utf-8"))["answers"])  # as they were corrected
    for asked, said in answers.items():
        if said:  # nothing is left of an answer that was taken back
            print(f"The bot said: {said}\nPutright replied: {remember('user-42', asked, said)}\n")
    collect(lambda person, message: print(f"To {person}:\n\n{message}\n"), saved)
    print(answers)
