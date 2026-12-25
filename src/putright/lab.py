"""Sealed lab: one Docker image per library release. Untrusted code never runs outside it."""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import urllib.request
import uuid
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path

from .decide import USUAL, Days

ROOT = Path(__file__).resolve().parents[2]
DOCKER, CACHE = ROOT / "docker", ROOT / ".cache"
# Fixed when the program starts, so editing the lab files cannot pull the image from under a running repair.
RECIPE = b"".join((DOCKER / name).read_bytes().replace(b"\r", b"") for name in ("Dockerfile", "probe.py", "inside.py", "stub.py"))
SEAL = [
    "--rm", "-i", "--pull", "never", "--network", "none", "--read-only", "--tmpfs", "/tmp:size=64m,mode=1777", "--memory", "1500m", "--memory-swap", "1500m",
    "--cpus", "2", "--pids-limit", "256", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
    "--user", "65534:65534",
]  # fmt: skip


MOST_ADDED, LEAST_FREE = int(os.getenv("PUTRIGHT_ADDED_IMAGES", "12")), 5_000_000_000
MOST_OUTPUT = 50_000_000  # bytes. The index of a large library is a few million
SLOTS = threading.BoundedSemaphore(int(os.getenv("PUTRIGHT_LABS", "3")))  # containers this program runs at once
PROBED: dict[tuple[str, tuple[str, str]], str] = {}  # {(image, import): verdict}. A release never changes

ONE_BY_ONE = threading.Lock()  # on Windows a file cannot be replaced while another thread reads it
ADDING = threading.Lock()


class LabError(RuntimeError):
    """The lab could not give an answer. Callers must report 'could not check', never 'fine'."""


class LabDown(RuntimeError):
    """Docker itself failed. This says nothing about the answer, so it is never shown to the model as a result."""


def _write(path: Path, value: object) -> None:
    """Write in one step, so another process never reads half a file."""
    draft = path.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
    draft.write_text(json.dumps(value), encoding="utf-8")
    os.replace(draft, path)


# What a run reports. The code could write such a report itself, so nothing here is trusted, and every part has the type the gate reads.
REPORT = {"ok": bool, "error": (str, type(None)), "printed": str, "lines": list, "model_calls": int, "code_lines": list, "entered": list, "raised": list, "code_calls": int, "files": list, "idle": dict, "ignored": list, "absent": list,
          "hollow": list, "sides_not_taken": list, "models": list, "real_replies": int, "stand_in_replies": int}  # fmt: skip


def _whole(report: object) -> bool:
    return isinstance(report, dict) and all(k in report and isinstance(report[k], kind) for k, kind in REPORT.items())


def _why(output: str) -> str:
    """The installer's own reason, without the recipe that Docker prints around it."""
    lines = [re.sub(r"^#?\d+ [\d.]+\s*", "", line).strip(" ×╰─▶") for line in output.splitlines()]
    return " ".join(line for line in lines if re.match(r"(And b|B)ecause |No solution|Failed to", line))[-600:] or output[-300:]


def _make_room() -> None:
    """Every set of added packages is an image of one or two gigabytes. The newest stay, and an older one is built again when it is needed."""
    if shutil.disk_usage(ROOT).free < LEAST_FREE:
        raise LabError("there is too little room on this computer to add packages")
    names = subprocess.run(["docker", "image", "ls", "--format", "{{.Repository}}:{{.Tag}}", "--filter", "reference=putright-lab:*-with-*"], capture_output=True, text=True).stdout.split()  # the newest first
    for old in names[MOST_ADDED:]:
        subprocess.run(["docker", "image", "rm", old], capture_output=True)  # one that is in use stays


@dataclass(frozen=True)
class Lab:
    package: str  # name on PyPI, for example llama-index-core
    root: str  # import path, for example llama_index.core
    version: str
    extras: tuple[str, ...] = ()  # add-on packages the answers also use, at the versions of that day
    family: tuple[str, ...] = ()  # other packages that count as this library, for example langchain_core
    model: str = 'OpenAI(model="gpt-4o") from llama_index.llms.openai'  # how proof code should ask for a model
    embedder: str = "OpenAIEmbedding() from llama_index.embeddings.openai"
    added: tuple[str, ...] = ()  # packages one repair asked for, installed on top of the usual image
    contact: str = ""  # how a person is reached. It ends a letter, as it does for a service that has pages
    days: Days = USUAL  # how long after an answer somebody still hears about it

    @property
    def roots(self) -> tuple[str, ...]:
        """Top-level packages whose imports are part of this library."""
        return self.family or (self.root.split(".")[0],)

    @property
    def image(self) -> str:
        usual = f"putright-lab:{self.package}-{self.version}-{hashlib.sha256(RECIPE + repr(self.extras).encode()).hexdigest()[:8]}"
        beside = "_".join(self.added)  # a package name holds no underscore, so langchain and openai are not taken for langchain-openai
        repository, tag = f"{usual}-with-{beside}".split(":")
        tag = tag if len(tag) <= 128 else f"{tag[:115]}_{hashlib.sha256(beside.encode()).hexdigest()[:12]}"  # Docker takes no longer one
        return f"{repository}:{tag}" if self.added else usual

    def plus(self, *packages: str) -> Lab:
        """The same release with more published packages beside it. Only ready-made wheels are taken, so nothing of theirs runs while installing."""
        lab = replace(self, added=tuple(sorted({*self.added, *packages})))
        with ADDING:  # two repairs often want the same package
            if not lab.added or not subprocess.run(["docker", "image", "inspect", lab.image], capture_output=True).returncode:
                return lab
            _make_room()
            usual = replace(self, added=()).ready()
            # Some add-ons need PyTorch only to be imported. Its plain build has no graphics card parts, which saves gigabytes, but its index gives no dates.
            # Chroma needs pypika, which had no ready-made wheel before 2026, so a newer one may be taken.
            recipe = (f"FROM {usual.image}\nUSER root\nRUN uv pip install --system --no-cache --only-binary :all: --torch-backend cpu --exclude-newer-package torch=2099-01-01 --exclude-newer-package pypika=2099-01-01 "
                      f"--exclude-newer {self.cutoff(14)} {self.package}=={self.version} {' '.join(lab.added)}\nUSER 65534\n")  # fmt: skip
            try:
                built = subprocess.run(["docker", "build", "-q", "-t", lab.image, "-"], input=recipe, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240)
            except subprocess.TimeoutExpired as late:
                raise LabError(f"{', '.join(packages)} is too large to add here") from late
            if built.returncode:
                raise LabError(f"{', '.join(packages)} cannot be installed beside {self.package} {self.version}: {_why(built.stderr)}")
            return lab

    def cutoff(self, days: int = 1) -> str:
        """So many days after this release was published. An add-on often follows a few days later."""
        with urllib.request.urlopen(f"https://pypi.org/pypi/{self.package}/{self.version}/json", timeout=30) as page:
            files = json.load(page)["urls"]
        if not files:
            raise LabError(f"{self.package} {self.version} is not on PyPI")
        published = datetime.fromisoformat(min(f["upload_time"] for f in files))
        return (published + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")

    def ready(self) -> Lab:
        if self.added:
            return self.plus()
        if not shutil.which("docker"):
            raise LabDown("the docker program was not found on this computer")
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

    def _sealed(self, job: dict, timeout: int) -> tuple[int, str, str]:
        """One container for one job: (exit code, output, errors). It is always stopped when time or room runs out."""
        name, late, out, errors = f"putright-{uuid.uuid4().hex[:12]}", threading.Event(), bytearray(), bytearray()

        def stop() -> None:
            late.set()
            box.kill()  # first: while nobody reads its output, Docker cannot stop a container that keeps printing
            with contextlib.suppress(subprocess.TimeoutExpired):
                subprocess.run(["docker", "kill", name], capture_output=True, timeout=30)  # ending the docker command does not end the container

        def listen() -> None:
            while part := box.stderr.read1(65536):
                errors.extend(part[: max(0, 100_000 - len(errors))])

        with SLOTS:
            try:
                box = subprocess.Popen(["docker", "run", "--name", name, "--log-driver", "none", *SEAL, self.image], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            except OSError as missing:
                raise LabDown(f"docker could not be started: {missing}") from missing
            clock, ear = threading.Timer(timeout, stop), threading.Thread(target=listen, daemon=True)
            with box:
                clock.start()
                ear.start()
                try:
                    with contextlib.suppress(OSError):
                        box.stdin.write(json.dumps(job).encode())
                        box.stdin.close()
                    while part := box.stdout.read1(65536):
                        out.extend(part)
                        if len(out) > MOST_OUTPUT:
                            stop()
                            raise LabError("the code printed far too much")
                    box.wait()
                except BaseException:
                    stop()
                    raise
                finally:
                    clock.cancel()
                    ear.join(5)
        if late.is_set():
            raise LabError(f"no answer within {timeout} seconds")
        return box.returncode, out.decode("utf-8", "replace"), errors.decode("utf-8", "replace")

    def _do(self, job: dict, timeout: int = 120):
        code, out, errors = self._sealed(job, timeout)
        # The code inside can choose any exit code. Docker is down only if Docker itself does not answer.
        if code and subprocess.run(["docker", "image", "inspect", self.image], capture_output=True).returncode:
            raise LabDown(errors[-400:])
        _, marker, tail = out.rpartition("\n@@")
        if code or not marker:
            raise LabError(f"the lab stopped without a result (exit {code}): {errors[-400:]}")
        try:
            reply = json.loads(tail)
            if "failed" not in reply:
                if job["do"] == "run" and not _whole(reply["result"]):
                    raise ValueError("not what the lab writes")
                return reply["result"]
        except (ValueError, KeyError, TypeError, RecursionError) as error:
            raise LabError("the lab's result could not be read") from error
        raise LabError(str(reply["failed"]))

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
        extras = hashlib.sha256(repr(self.extras + self.added).encode()).hexdigest()[:6]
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

    def kept_answers(self, about: str, questions: list[str]) -> dict[str, object]:
        """Small answers about this release that were looked up before: {question: answer}."""
        with ONE_BY_ONE:
            return {q: json.loads(place.read_text(encoding="utf-8"))[0] for q in set(questions) if (place := self._place({"do": about, "about": q})).exists()}

    def keep_answers(self, about: str, answers: dict[str, object]) -> None:
        with ONE_BY_ONE:
            for question, answer in answers.items():
                place = self._place({"do": about, "about": question})
                if not place.exists():
                    place.parent.mkdir(parents=True, exist_ok=True)
                    _write(place, [answer])

    def outline(self, module: str) -> dict[str, str]:
        return self._kept({"do": "outline", "module": module})

    def read(self, module: str, name: str = "", limit: int = 9000) -> dict:
        return self._kept({"do": "read", "module": module, "name": name, "limit": limit})

    def installs(self, modules: list[str]) -> dict[str, list[str]]:
        """{module: package to install}, empty where the library brings the package itself."""
        return self._kept({"do": "installs", "package": self.package, "modules": sorted(set(modules))}) if modules else {}

    def versions(self, packages: list[str]) -> dict[str, str]:
        """{package: its version in this lab}. One that is not there is left out."""
        kept = self._place({"do": "versions", "packages": sorted(set(packages))})
        if not kept.exists():
            code = f"import json\nfrom importlib import metadata\nhere = {{d.metadata['Name'].lower().replace('_', '-'): d.version for d in metadata.distributions()}}\nprint(json.dumps({{p: here[p] for p in {sorted(set(packages))!r} if p in here}}))"
            kept.parent.mkdir(parents=True, exist_ok=True)
            _write(kept, json.loads(self.run(code)["printed"]))
        return json.loads(kept.read_text(encoding="utf-8"))

    def run(self, code: str, stub: bool = False, replies: dict[str, dict] | None = None, span: tuple[int, int] | None = None) -> dict:
        """Run a proof. With stub=True, calls to a model reach a pretend provider inside the container. replies holds recorded real ones.
        span is the first and last line of the code itself, between setup and check."""
        return self._do({"do": "run", "code": code, "stub": stub, "replies": replies or {}, "span": span, "roots": self.roots}, timeout=90)
