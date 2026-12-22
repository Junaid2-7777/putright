"""Sealed lab: one Docker image per library release. Untrusted code never runs outside it."""
from __future__ import annotations

import hashlib
import json
import subprocess
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOCKER, CACHE = ROOT / "docker", ROOT / ".cache"
# Fixed when the program starts, so editing the lab files cannot pull the image from under a running repair.
RECIPE = b"".join((DOCKER / name).read_bytes().replace(b"\r", b"") for name in ("Dockerfile", "probe.py", "inside.py", "stub.py"))
SEAL = [
    "--rm", "-i", "--network", "none", "--read-only", "--tmpfs", "/tmp:size=64m,mode=1777", "--memory", "1500m",
    "--cpus", "2", "--pids-limit", "256", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
    "--user", "65534:65534",
]  # fmt: skip


class LabError(RuntimeError):
    """The lab could not give an answer. Callers must report 'could not check', never 'fine'."""


class LabDown(RuntimeError):
    """Docker itself failed. This says nothing about the answer, so it is never shown to the model as a result."""


@dataclass(frozen=True)
class Lab:
    package: str  # name on PyPI, for example llama-index-core
    root: str  # import path, for example llama_index.core
    version: str
    extras: tuple[str, ...] = ()  # add-on packages the answers also use, at the versions of that day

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

    def find(self, name: str) -> dict:
        return self._do({"do": "find", "package": self.root, "name": name})

    def index(self) -> dict[str, list[list[str]]]:
        """Cached on disk: walking a whole library takes several seconds and a release never changes."""
        extras = hashlib.sha256(repr(self.extras).encode()).hexdigest()[:6]
        kept = CACHE / f"index-{self.package}-{self.version}-{extras}.json"
        if not kept.exists():
            CACHE.mkdir(exist_ok=True)
            kept.write_text(json.dumps(self._do({"do": "index", "package": self.root.split(".")[0], "skip": "llama_index.legacy"})), encoding="utf-8")
        return json.loads(kept.read_text(encoding="utf-8"))

    def outline(self, module: str) -> dict[str, str]:
        return self._do({"do": "outline", "module": module})

    def read(self, module: str, name: str = "", limit: int = 9000) -> dict:
        return self._do({"do": "read", "module": module, "name": name, "limit": limit})

    def run(self, code: str, stub: bool = False) -> dict:
        """Run a proof. With stub=True, calls to OpenAI reach a pretend provider inside the container."""
        return self._do({"do": "run", "code": code, "stub": stub}, timeout=90)
