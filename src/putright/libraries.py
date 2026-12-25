"""The libraries the web app can support. Everything that differs from one library to the next is here."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .decide import USUAL, Days
from .fact_gate import Names
from .lab import Lab
from .pages import Pages, service

ROOT = Path(__file__).resolve().parents[2]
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
    embedder: str  # and for embeddings
    add_ons: tuple[str, ...] = ()
    add_ons_from: dict[str, tuple[str, ...]] = field(default_factory=dict)  # more add-ons for one release
    family: tuple[str, ...] = ()  # packages that belong to the library and are imported under their own name
    pages: Path | None = None  # set for a service whose published pages are the source, in place of a library
    names: Names = field(default_factory=Names)  # the words of that service
    where: tuple[str, ...] = ()  # the addresses of those pages, if service.json gives them
    contact: str = ""  # how a customer reaches a person there. For pages service.json says it, and for a library PUTRIGHT_CONTACT, see shared.py
    days: Days = USUAL  # how long after an answer somebody still hears about it, see decide.py
    greeting: str = ""  # of every letter about pages, if service.json names one
    signature: str = ""

    @property
    def live(self) -> bool:
        return bool(self.where)

    def lab(self, version: str) -> Lab | Pages:
        if self.pages:
            return Pages(self.name, self.pages, version, self.names, where=self.where, contact=self.contact, days=self.days, greeting=self.greeting, signature=self.signature)
        return Lab(self.package, self.root, version, (*self.add_ons, *self.add_ons_from.get(version, ())), self.family, self.model, self.embedder, contact=self.contact, days=self.days)


LIBRARIES = {
    "llama-index": Library(
        "LlamaIndex", "llama-index-core", "llama_index.core", ("year-2024", "answers"), {"0.12.52": "2025-07-22", "0.13.0": "2025-07-30", "0.14.26": "2026-11-13"},
        "How do I let an agent search my own documents?", 'OpenAI(model="gpt-4o") from llama_index.llms.openai', "OpenAIEmbedding() from llama_index.embeddings.openai", LLAMA_ADD_ONS,
    ),
    "llama-index-2024": Library(
        "LlamaIndex", "llama-index", "llama_index", ("before-0.10",), {"0.9.48": "2024-02-12", "0.10.1": "2024-02-12"},
        "How do I load my notes and ask questions about them?", 'OpenAI(model="gpt-3.5-turbo") from llama_index.llms', "OpenAIEmbedding() from llama_index.embeddings",
    ),
    "langchain": Library(
        "LangChain", "langchain", "langchain", ("langchain",), {"0.3.27": "2025-07-24", "1.0.0": "2025-10-17"},
        "How do I give a chain a memory of the conversation?", 'ChatOpenAI(model="gpt-4o") from langchain_openai', "OpenAIEmbeddings() from langchain_openai", ("langchain-community", "langchain-openai", "langchain-anthropic", "langchain-ollama"), {"1.0.0": ("langchain-classic",)},
        ("langchain", "langchain_core", "langchain_classic", "langchain_community", "langchain_openai", "langchain_text_splitters"),
    ),
    "ragas": Library(
        "Ragas", "ragas", "ragas", ("ragas",), {"0.1.21": "2024-10-03", "0.2.0": "2024-10-14"},
        "How do I score answers for faithfulness?", 'ChatOpenAI(model="gpt-4o") from langchain_openai', "OpenAIEmbeddings() from langchain_openai", ("nltk", "langchain-openai"),
    ),
}  # fmt: skip


def from_pages(folder: Path) -> Library:
    """Not code. The pages say what the limits are, and each version of the pages is a release."""
    about = service(folder)
    return Library(about["name"], f"{about['name']}, pages of", "", (), about["releases"], about["example"], "", "", pages=folder, names=about["names"], where=about["where"], contact=about["contact"], days=about["days"], greeting=about["greeting"], signature=about["signature"])


LIBRARIES["docker-hub"] = from_pages(ROOT / "data" / "pages" / "docker-hub")
LIBRARIES["demo"] = from_pages(ROOT / "data" / "demo")  # the pages of the recorded run
