"""Sealed lab: one Docker image per library release. Untrusted code never runs outside it."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import threading
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOCKER, CACHE = ROOT / "docker", ROOT / ".cache"
# Fixed when the program starts, so editing the lab files cannot pull the image from under a running repair.
RECIPE = b"".join((DOCKER / name).read_bytes().replace(b"\r", b"") for name in ("Dockerfile", "probe.py", "inside.py", "stub.py"))
SEAL = [
    "--rm", "-i", "--network", "none", "--read-only", "--tmpfs", "/tmp:size=64m,mode=1777", "--memory", "1500m", "--memory-swap", "1500m",
    "--cpus", "2", "--pids-limit", "256", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
    "--user", "65534:65534",
]  # fmt: skip


PROBED: dict[tuple[str, tuple[str, str]], str] = {}  # {(image, import): verdict}. A release never changes


class LabError(RuntimeError):
    """The lab could not give an answer. Callers must report 'could not check', never 'fine'."""


class LabDown(RuntimeError):
    """Docker itself failed. This says nothing about the answer, so it is never shown to the model as a result."""


def _write(path: Path, value: object) -> None:
    """Write in one step, so another process never reads half a file."""
    draft = path.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
    draft.write_text(json.dumps(value), encoding="utf-8")
    os.replace(draft, path)


@dataclass(frozen=True)
class Lab:
    package: str  # name on PyPI, for example llama-index-core
    root: str  # import path, for example llama_index.core
    version: str
    extras: tuple[str, ...] = ()  # add-on packages the answers also use, at the versions of that day
    family: tuple[str, ...] = ()  # other packages that count as this library, for example langchain_core
    model: str = 'OpenAI(model="gpt-4o") from llama_index.llms.openai'  # how proof code should ask for a model

    @property
    def roots(self) -> tuple[str, ...]:
        """Top-level packages whose imports are part of this library."""
        return self.family or (self.root.split(".")[0],)

    @property
    def image(self) -> str:
        return f"putright-lab:{self.package}-{self.version}-{hashlib.sha256(RECIPE + repr(self.extras).encode()).hexdigest()[:8]}"

    def cutoff(self) -> str:
        """One day after this release was published."""
        with urllib.request.urlopen(f"https://pypi.org/pypi/{self.package}/{self.version}/json", timeout=30) as page:
            files = json.load(page)["urls"]
        if not files:
            raise LabError(f"{self.package} {self.version} is not on PyPI")
        published = datetime.fromisoformat(min(f["upload_time"] for f in files))
        return (published + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")

    def ready(self) -> Lab:
        if subprocess.run(["docker", "image", "inspect", self.image], capture_output=True).returncode:
            cutoff = self.cutoff()
            # Libraries from before mid-2024 cannot be imported on Python 3.12.4 or later.
            python = "3.11" if cutoff < "2024-06" else "3.12"
            built = subprocess.run(
                ["docker", "build", "-q", "-t", self.image, "--build-arg", f"REQUIREMENT={' '.join([f'{self.package}=={self.version}', *self.extras])}",
                 "--build-arg", f"CUTOFF={cutoff}", "--build-arg", f"PYTHON={python}", str(DOCKER)],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
            )  # fmt: skip
            if built.returncode:
                raise LabError(f"could not build {self.package} {self.version}: {built.stderr[-600:]}")
        return self

    def _do(self, job: dict, timeout: int = 120):
        try:
            done = subprocess.run(
                ["docker", "run", *SEAL, self.image], input=json.dumps(job), capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=timeout,
            )  # fmt: skip
        except subprocess.TimeoutExpired as late:
            raise LabError(f"no answer within {timeout} seconds") from late
        if done.returncode in (125, 126, 127):
            raise LabDown(done.stderr[-400:])
        _, marker, tail = done.stdout.rpartition("\n@@")
        if not marker:
            raise LabError(f"lab stopped without a result (exit {done.returncode}): {done.stderr[-400:]}")
        reply = json.loads(tail)
        if "failed" in reply:
            raise LabError(reply["failed"])
        return reply["result"]

    def probe(self, pairs: list[tuple[str, str]]) -> dict[tuple[str, str], str]:
        pairs = [tuple(p) for p in pairs]
        return dict(zip(pairs, self._do({"do": "probe", "pairs": pairs}), strict=True)) if pairs else {}

    def probe_ahead(self, pairs: list[tuple[str, str]]) -> None:
        """Try many imports in one container and remember the results while the program runs."""
        found = self.probe(sorted({tuple(p) for p in pairs if (self.image, tuple(p)) not in PROBED}))
        PROBED.update({(self.image, pair): verdict for pair, verdict in found.items()})

    def works(self, pair: tuple[str, str]) -> bool:
        self.probe_ahead([pair])
        return PROBED[self.image, tuple(pair)] == "ok"

    def origins(self, pairs: list[tuple[str, str]]) -> dict[tuple[str, str], list[str] | None]:
        """{import: [module that defines it, shortest public path to the same object]}, or None if it is not a class or function."""
        pairs = sorted({tuple(p) for p in pairs})
        return dict(zip(pairs, self._kept({"do": "origins", "pairs": pairs}), strict=True)) if pairs else {}

    def index(self, root: str = "") -> dict[str, list[list[str]]]:
        """Cached on disk: walking a whole library takes several seconds and a release never changes."""
        extras = hashlib.sha256(repr(self.extras).encode()).hexdigest()[:6]
        kept = CACHE / f"index-{self.package}-{self.version}-{extras}{'-' + root if root else ''}.json"
        if not kept.exists():
            CACHE.mkdir(exist_ok=True)
            _write(kept, self._do({"do": "index", "package": root or self.root.split(".")[0], "skip": "llama_index.legacy"}))
        return json.loads(kept.read_text(encoding="utf-8"))

    def names(self) -> dict[str, list[list[str]]]:
        """The index of the library and every package that belongs to it. A release may hold only some of them."""
        if not self.family:
            return self.index()
        found: dict[str, list[list[str]]] = {}
        for root in self.family:
            try:
                part = self.index(root)
            except LabError:
                continue
            for name, places in part.items():
                found.setdefault(name, []).extend(places)
        return found

    def _place(self, job: dict) -> Path:
        return CACHE / "reads" / f"{hashlib.sha256(json.dumps([self.image, job], sort_keys=True).encode()).hexdigest()[:20]}.json"

    def origins_ahead(self, pairs: list[tuple[str, str]]) -> None:
        """Look many names up in one container and keep each result, so later single questions need no container."""
        left = [p for p in sorted({tuple(p) for p in pairs}) if not self._place({"do": "origins", "pairs": [p]}).exists()]
        for pair, found in self.origins(left).items():
            _write(self._place({"do": "origins", "pairs": [pair]}), [found])

    def _kept(self, job: dict) -> dict:
        """Reading a release gives the same result every time, so each read is done once and kept."""
        kept = self._place(job)
        if not kept.exists():
            kept.parent.mkdir(parents=True, exist_ok=True)
            _write(kept, self._do(job))
        return json.loads(kept.read_text(encoding="utf-8"))

    def outline(self, module: str) -> dict[str, str]:
        return self._kept({"do": "outline", "module": module})

    def read(self, module: str, name: str = "", limit: int = 9000) -> dict:
        return self._kept({"do": "read", "module": module, "name": name, "limit": limit})

    def run(self, code: str, stub: bool = False) -> dict:
        """Run a proof. With stub=True, calls to OpenAI reach a pretend provider inside the container."""
        return self._do({"do": "run", "code": code, "stub": stub}, timeout=90)
