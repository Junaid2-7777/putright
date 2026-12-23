"""Connect a bot you already have. It makes two calls: one after each answer it gives, one to collect what an operator approved.

    PUTRIGHT_BOT_KEY=... uv run python examples/your_bot.py        `putright serve` prints the key when it starts
"""
import os

import httpx

putright = httpx.Client(base_url=os.getenv("PUTRIGHT", "http://127.0.0.1:8017"), headers={"x-bot-key": os.getenv("PUTRIGHT_BOT_KEY", "")}, timeout=30)


def remember(person: str, question: str, answer: str) -> None:
    """Call this after each answer. From now on Putright watches over it. The same answer sent twice is kept once."""
    putright.post("/api/answers", json=[{"person": person, "question": question, "answer": answer}]).raise_for_status()


def deliver(send, after: int = 0) -> int:
    """Call this every few minutes. send(person, message) is how your bot writes to somebody. Keep the number for the next call."""
    for correction in putright.get("/api/corrections", params={"after": after}).raise_for_status().json():
        send(correction["person"], correction["message"])
        after = correction["number"]
    return after


if __name__ == "__main__":
    remember("user-42", "How many images can I pull with a free account?", "Signed in with a free account, you can pull 40 images per hour.")
    deliver(lambda person, message: print(f"To {person}:\n\n{message}\n"))
