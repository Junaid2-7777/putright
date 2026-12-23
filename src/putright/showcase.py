"""The recorded run on a public address. Every browser gets a copy of its own, so anybody can be the operator and nobody meets another one's clicks.
No model, no key and no Docker are involved, so a visitor can cost nothing and reach nothing that is not made up."""
from __future__ import annotations

import re
import secrets
import shutil
import tempfile
from collections import OrderedDict
from contextlib import suppress
from pathlib import Path

from fastapi import Request
from fastapi.responses import JSONResponse

from .web import create, place

COOKIE = "copy"


class Showcase:
    def __init__(self, ledger: Path, traces: Path, most: int = 300, from_one_place: int = 60):
        self.ledger, self.traces, self.most, self.from_one_place = ledger, traces, most, from_one_place
        self.folder = Path(tempfile.mkdtemp(prefix="putright-show-"))
        self.copies: OrderedDict[str, tuple] = OrderedDict()  # {cookie: (app, where from)}, the one used last at the end
        self.untouched = self._copy("untouched")  # what somebody without a cookie reads. It can only be read

    def _copy(self, name: str):
        shutil.copyfile(self.ledger, self.folder / f"{name}.db")
        app = create(self.folder / f"{name}.db", library="demo", traces=self.traces, recorded=True)
        app.state.own_copy = True
        return app

    def _drop(self, name: str) -> None:
        app, _ = self.copies.pop(name)
        app.state.store.db.close()
        with suppress(OSError):
            (self.folder / f"{name}.db").unlink()

    def of(self, name: str, where: str):
        """This browser's copy. The oldest go when there are too many, first those from the same address."""
        if name not in self.copies:
            same = [n for n, (_, place) in self.copies.items() if place == where]
            if len(same) >= self.from_one_place:
                self._drop(same[0])
            elif len(self.copies) >= self.most:
                self._drop(next(iter(self.copies)))
            self.copies[name] = (self._copy(name), where)
        self.copies.move_to_end(name)
        return self.copies[name][0]

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "lifespan":
            while (await receive())["type"] != "lifespan.shutdown":
                await send({"type": "lifespan.startup.complete"})
            shutil.rmtree(self.folder, ignore_errors=True)
            return await send({"type": "lifespan.shutdown.complete"})
        if scope["type"] != "http":
            return
        request = Request(scope)
        name, answer = request.cookies.get(COOKIE, ""), send
        if known := bool(re.fullmatch(r"[0-9a-f]{32}", name)):
            app = self.of(name, place(request))
        elif request.method not in ("GET", "HEAD"):
            return await JSONResponse({"detail": "This demonstration keeps your copy apart with a cookie. Allow it, and load the page again."}, 409)(scope, receive, send)
        else:
            app, name = self.untouched, secrets.token_hex(16)
        safe = "; Secure" if request.url.scheme == "https" else ""

        async def with_cookie(message) -> None:
            if message["type"] == "http.response.start" and not known:
                message["headers"] = [*message["headers"], (b"set-cookie", f"{COOKIE}={name}; HttpOnly; SameSite=Lax; Path=/; Max-Age=86400{safe}".encode())]
            await answer(message)

        headers = [h for h in scope["headers"] if h[0] != b"x-desk-key"]
        await app({**scope, "headers": [*headers, (b"x-desk-key", app.state.desk_key.encode())]}, receive, with_cookie)
