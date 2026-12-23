"""Connect a bot you already have. It makes two calls: one after each answer it gives, one to collect what an operator approved.

    PUTRIGHT_BOT_KEY=... uv run python examples/your_bot.py        `putright serve` prints the key when it starts
"""
import os
import zlib
from pathlib import Path

import httpx

KEY = os.getenv("PUTRIGHT_BOT_KEY", "")
putright = httpx.Client(base_url=os.getenv("PUTRIGHT", "http://127.0.0.1:8017"), headers={"x-bot-key": KEY}, timeout=30)


def remember(person: str, question: str, answer: str) -> None:
    """Call this after each answer. From now on Putright watches over it. The same answer sent twice is kept once."""
    putright.post("/api/answers", json=[{"person": person, "question": question, "answer": answer}]).raise_for_status()


def deliver(send, saved: Path) -> None:
    """Call this every few minutes. send(person, message) is how your bot writes to somebody. saved is a small file with the number of the last one sent,
    written after each message. If send() fails in the middle, the next call goes on from there and nobody before it is written to twice."""
    after = int(saved.read_text()) if saved.exists() else 0
    for correction in putright.get("/api/corrections", params={"after": after}).raise_for_status().json():
        send(correction["person"], correction["message"])
        saved.write_text(str(correction["number"]))


if __name__ == "__main__":
    remember("user-42", "How many images can I pull with a free account?", "Signed in with a free account, you can pull 40 images per hour.")
    deliver(lambda person, message: print(f"To {person}:\n\n{message}\n"), Path(f"your-bot-sent-{zlib.crc32(KEY.encode())}.txt"))  # every ledger counts its own messages, and has a key of its own
