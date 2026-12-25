"""`putright demo`: the recorded run as the same plain files that any web host would serve. site.py writes them, and the browser of a visitor remembers what they decide.
So nobody meets another one's clicks, and nothing a visitor does costs anything or reaches a model."""
from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from . import site
from .settings import ROOT
from .web import HEADERS

FOLDER = ROOT / ".cache" / "demo"
MADE_FROM = (Path(__file__).parent, ROOT / "data", ROOT / "evidence")
KINDS = {".html": "text/html", ".js": "text/javascript", ".mjs": "text/javascript", ".wasm": "application/wasm", ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png", ".woff2": "font/woff2", ".txt": "text/plain", ".mp4": "video/mp4", ".vtt": "text/vtt"}  # Windows may call a script plain text, and a browser then refuses it


def fingerprint() -> str:
    """Changes with every file that the site is made from. Their times alone would not do: an older version from Git has a new time, and an older time can come with a copied folder."""
    files = sorted(f for place in MADE_FROM for f in place.rglob("*") if f.is_file() and "__pycache__" not in f.parts)
    return hashlib.sha256("\n".join(f"{f} {f.stat().st_size} {f.stat().st_mtime_ns}" for f in files).encode()).hexdigest()


def ready(folder: Path = FOLDER, say=print) -> Path:
    """The site, written again only if something it is made from has changed."""
    note, now = folder.with_name(f"{folder.name}.made-from"), fingerprint()
    if not (folder / "index.html").is_file() or not note.is_file() or note.read_text(encoding="utf-8") != now:
        say("Writing the recorded run into plain files. This takes about 15 seconds, and only the first time.")
        note.unlink(missing_ok=True)  # first, so a run that is cut off is done again
        shutil.rmtree(folder, ignore_errors=True)
        folder.parent.mkdir(parents=True, exist_ok=True)
        site.export(folder)
        note.write_text(now, encoding="utf-8")
    return folder


def serve(folder: Path) -> FastAPI:
    """The files under the addresses they have on a web host: /desk is desk.html, and what is not there is the page 404.html."""
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    # Listed once, and an address is only looked up here. Joined to the folder, "\\\\host\\share" would be another computer to Windows, which then asks that one for the file
    there = {f.relative_to(folder).as_posix(): f for f in folder.rglob("*") if f.is_file() and f.name != "vercel.json"}

    @app.get("/health")
    def health() -> dict:
        return {"ok": True}

    @app.api_route("/{path:path}", methods=["GET", "HEAD"])
    def file(path: str, request: Request) -> Response:
        path = path or "index"
        if found := there.get(path) or there.get(f"{path}.html"):
            return FileResponse(found, headers=HEADERS, media_type=KINDS.get(found.suffix, "application/octet-stream"))
        if (lost := folder / "404.html").is_file() and "text/html" in request.headers.get("accept", ""):
            return FileResponse(lost, 404, headers=HEADERS, media_type="text/html")
        return JSONResponse({"detail": "Not Found"}, 404, headers=HEADERS)

    @app.exception_handler(405)
    def nothing_is_sent(request: Request, problem: HTTPException) -> JSONResponse:
        return JSONResponse({"detail": "This is a recorded run. What you decide stays in your browser, so nothing is sent to a server."}, 405, headers=HEADERS)

    return app
