"""Connect a bot you already have. It makes three calls: one after each answer it gives, one to collect what a person approved, and one just before it sends a letter.

    PUTRIGHT_BOT_KEY=... uv run python examples/your_bot.py        `uv run putright serve` prints the key when it starts
"""
import os
import zlib
from pathlib import Path

import httpx

KEY = os.getenv("PUTRIGHT_BOT_KEY", "")
putright = httpx.Client(base_url=os.getenv("PUTRIGHT", "http://127.0.0.1:8017"), headers={"x-bot-key": KEY}, timeout=30)
answers = {"How many images can I pull with a free account?": "Signed in with a free account, you can pull 40 images per hour."}  # what your bot says, wherever you keep it


def remember(person: str, question: str, answer: str, open: bool = True) -> None:
    """Call this after each answer. From now on Putright watches over it. When the conversation is closed, call it once more with open=False:
    then this person only hears of a change within the first 30 days. The same answer sent twice is kept once."""
    putright.post("/api/answers", json=[{"person": person, "question": question, "answer": answer, "open": open}]).raise_for_status()


def replace(question: str, old: str, new: str, part: str = "") -> None:
    """The bot stops repeating the old answer. new is empty if it was taken back: then the bot has no answer to this question, and a person should give one.
    part: if only these words of a longer answer were wrong, new stands for them alone and the rest stays."""
    for asked, said in answers.items():
        wrong = part if part and part in said else old
        if said == old or asked == question and (not said or wrong in said):  # any other answer to this question is newer than the old one
            answers[asked] = said.replace(wrong, new) if said and new else new


def mine(number: int, sent: bool = True) -> bool:
    """Ask for a letter just before sending it. If your helpdesk has sent it already, the answer is no, and nobody gets it twice. sent=False gives it back."""
    reply = putright.post("/api/sent", json={"numbers": [number], "channel": "bot", "sent": sent}).raise_for_status()
    return number in reply.json()["yours"]


def collect(send, saved: Path) -> None:
    """Call this every few minutes. send(person, message) is how your bot writes to somebody. saved is a small file with the number of the last one done,
    written after each of them. If send() fails in the middle, the next call goes on from there and nobody before it is written to twice."""
    after = int(saved.read_text()) if saved.exists() else 0
    for change in putright.get("/api/corrections", params={"after": after}).raise_for_status().json():
        replace(change["question"], change["old_answer"], change["new_answer"], change.get("part", ""))
        if change["send"] and mine(change["number"]):  # most changes are for the bot alone
            try:
                send(change["person"], change["message"])
            except Exception:
                mine(change["number"], sent=False)
                raise
        saved.write_text(str(change["number"]))


if __name__ == "__main__":
    for asked, said in answers.items():
        remember("user-42", asked, said)
    collect(lambda person, message: print(f"To {person}:\n\n{message}\n"), Path(f"your-bot-sent-{zlib.crc32(KEY.encode())}.txt"))  # every ledger counts for itself, and has a key of its own
    print(answers)
