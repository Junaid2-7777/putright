"""The libraries the web app can support. Everything that differs from one library to the next is here."""
from __future__ import annotations

from dataclasses import dataclass, field

from .lab import Lab

LLAMA_ADD_ONS = ("llama-index-llms-openai", "llama-index-llms-ollama", "llama-index-llms-anthropic", "llama-index-embeddings-openai", "llama-index-readers-file", "llama-index-multi-modal-llms-openai")


@dataclass(frozen=True)
class Library:
    name: str
    package: str  # on PyPI
    root: str  # import path
    history: tuple[str, ...]  # files in data/ and .cache/ with the bot's public answers
    releases: dict[str, str]  # {version: day it came out}, oldest first. The app starts on the first
    example: str  # shown in the empty question box
    model: str  # how code should ask for a model, so the call reaches the stand-in
    add_ons: tuple[str, ...] = ()
    add_ons_from: dict[str, tuple[str, ...]] = field(default_factory=dict)  # more add-ons for one release
    family: tuple[str, ...] = ()  # packages that belong to the library and are imported under their own name

    def lab(self, version: str) -> Lab:
        return Lab(self.package, self.root, version, (*self.add_ons, *self.add_ons_from.get(version, ())), self.family, self.model)


LIBRARIES = {
    "llama-index": Library(
        "LlamaIndex", "llama-index-core", "llama_index.core", ("year-2024", "answers"), {"0.12.52": "2025-07-22", "0.13.0": "2025-07-30", "0.14.26": "2026-11-13"},
        "How do I let an agent search my own documents?", 'OpenAI(model="gpt-4o") from llama_index.llms.openai', LLAMA_ADD_ONS,
    ),
    "llama-index-2024": Library(
        "LlamaIndex", "llama-index", "llama_index", ("before-0.10",), {"0.9.48": "2024-02-12", "0.10.1": "2024-02-12"},
        "How do I load my notes and ask questions about them?", 'OpenAI(model="gpt-3.5-turbo") from llama_index.llms',
    ),
    "langchain": Library(
        "LangChain", "langchain", "langchain", ("langchain",), {"0.3.27": "2025-07-24", "1.0.0": "2025-10-17"},
        "How do I give a chain a memory of the conversation?", 'ChatOpenAI(model="gpt-4o") from langchain_openai', ("langchain-community", "langchain-openai", "langchain-anthropic", "langchain-ollama"), {"1.0.0": ("langchain-classic",)},
        ("langchain", "langchain_core", "langchain_classic", "langchain_community", "langchain_openai", "langchain_text_splitters"),
    ),
    "ragas": Library(
        "Ragas", "ragas", "ragas", ("ragas",), {"0.1.21": "2024-10-03", "0.2.0": "2024-10-14"},
        "How do I score answers for faithfulness?", 'ChatOpenAI(model="gpt-4o") from langchain_openai', ("nltk", "langchain-openai"),
    ),
}  # fmt: skip
