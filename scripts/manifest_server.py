"""scripts/manifest_server.py — POINTER backend для prompt-static-router.

Отдаёт полные тексты секций по ref `manifest://{hash}#section_id`.
200-токенный manifest в промпте вместо 79K inline. On-demand загрузка секций.

Endpoints (stdlib http.server, no deps):
  GET  /health                          — liveness (fail-open check, <50ms)
  GET  /manifest/{hash}                  — полная запись (summary + section list)
  GET  /manifest/{hash}/{section_id}     — только секция (on-demand pull)
  POST /manifest                         — зарегистрировать секцию
        body: {"name": str, "text": str, "summary": str (optional)}
        returns: {"ref": "manifest://{hash}", "hash": str, "tokens": int, "sections": [...]}

Инварианты (из spec §2):
  I2 fail-open — если server down, prompt_compressor возвращает KEEP (inline полный текст)
  I3 детерминизм — hash = sha256(text)[:12], не PYTHONHASHSEED
  I4 атомарность — in-memory dict + optional JSON dump для restart persistence

Запуск:
  python scripts/manifest_server.py --port 8741 --persist data/manifest_store.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Store
# ---------------------------------------------------------------------------

@dataclass
class SectionEntry:
    name: str
    text: str
    summary: str = ""
    tokens: int = 0
    section_id: str = ""

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "summary": self.summary or _semantic_summary(self.text),
            "tokens": self.tokens or max(1, len(self.text) // 4),
            "section_id": self.section_id or "s1",
        }


def _semantic_summary(text: str) -> str:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    summary = " ".join(parts[:3])
    return summary[:200]


class ManifestStore:
    """In-memory + optional JSON-persist store. Thread-safe (GIL + dict)."""

    def __init__(self, persist_path: Path | None = None):
        self._sections: dict[str, SectionEntry] = {}  # hash -> entry
        self._persist = persist_path
        self._load()

    def _load(self):
        if self._persist and self._persist.exists():
            try:
                data = json.loads(self._persist.read_text(encoding="utf-8"))
                for h, d in data.items():
                    self._sections[h] = SectionEntry(
                        name=d.get("name", "?"),
                        text=d.get("text", ""),
                        summary=d.get("summary", ""),
                        tokens=d.get("tokens", 0),
                        section_id=d.get("section_id", "s1"),
                    )
            except (json.JSONDecodeError, OSError):
                pass  # fail-open: empty store

    def _save(self):
        if not self._persist:
            return
        try:
            self._persist.parent.mkdir(parents=True, exist_ok=True)
            data = {h: {"name": e.name, "text": e.text, "summary": e.summary,
                        "tokens": e.tokens, "section_id": e.section_id}
                    for h, e in self._sections.items()}
            tmp = self._persist.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self._persist)  # atomic (I4)
        except OSError:
            pass  # fail-open: persistence потеряна, server жив

    def register(self, name: str, text: str, summary: str = "") -> dict:
        """Зарегистрировать секцию. Возвращает manifest-запись с ref.

        I3: детерминированный hash (sha256[:12]), не PYTHONHASHSEED.
        """
        digest = hashlib.sha256(text.encode()).hexdigest()[:12]
        if digest not in self._sections:
            self._sections[digest] = SectionEntry(
                name=name, text=text, summary=summary or _semantic_summary(text),
                tokens=max(1, len(text) // 4), section_id="s1",
            )
            self._save()
        entry = self._sections[digest]
        return {
            "ref": f"manifest://{digest}",
            "hash": digest,
            "name": entry.name,
            "tokens": entry.tokens,
            "summary": entry.summary,
            "sections": [{"id": "s1", "title": entry.name, "tokens": entry.tokens}],
        }

    def get_manifest(self, digest: str) -> dict | None:
        entry = self._sections.get(digest)
        if not entry:
            return None
        return {
            "ref": f"manifest://{digest}",
            "hash": digest,
            "name": entry.name,
            "bytes": len(entry.text.encode()),
            "tokens": entry.tokens,
            "summary": entry.summary,
            "sections": [{"id": entry.section_id, "title": entry.name, "tokens": entry.tokens}],
        }

    def get_section(self, digest: str, section_id: str = "s1") -> dict | None:
        entry = self._sections.get(digest)
        if not entry:
            return None
        return {
            "ref": f"manifest://{digest}#{section_id}",
            "hash": digest,
            "section_id": section_id,
            "name": entry.name,
            "text": entry.text,  # on-demand: полный текст только здесь
            "tokens": entry.tokens,
        }

    def health(self) -> dict:
        return {"status": "ok", "sections": len(self._sections), "ts": time.time()}


# ---------------------------------------------------------------------------
# HTTP handler
# ---------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    store: ManifestStore | None = None

    def log_message(self, fmt, *args):  # quiet
        pass

    def _send(self, code: int, payload: dict):
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        try:
            path = self.path.split("?")[0].rstrip("/")
            if path == "/health":
                self._send(200, self.store.health() if self.store else {"status": "no_store"})
                return
            m = re.match(r"^/manifest/([0-9a-f]{12})(?:/([a-zA-Z0-9_-]+))?$", path)
            if not m:
                self._send(404, {"error": "not found: /manifest/{hash}[/{section_id}] or /health"})
                return
            digest, section_id = m.group(1), m.group(2)
            if not self.store:
                self._send(503, {"error": "no store"})
                return
            if section_id:
                hit = self.store.get_section(digest, section_id)
                self._send(200 if hit else 404, hit or {"error": "section not found"})
            else:
                hit = self.store.get_manifest(digest)
                self._send(200 if hit else 404, hit or {"error": "manifest not found"})
        except Exception as e:
            self._send(500, {"error": f"handler: {type(e).__name__}: {e}"})

    def do_POST(self):
        if self.path.split("?")[0].rstrip("/") != "/manifest":
            self._send(404, {"error": "POST /manifest only"})
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length).decode() or "{}")
        except (json.JSONDecodeError, ValueError):
            self._send(400, {"error": "invalid JSON body"})
            return
        if not body.get("text"):
            self._send(400, {"error": "text required"})
            return
        if not self.store:
            self._send(503, {"error": "no store"})
            return
        rec = self.store.register(body.get("name", "unnamed"), body["text"], body.get("summary", ""))
        self._send(201, rec)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Manifest server (POINTER backend, stdlib-only)")
    ap.add_argument("--port", type=int, default=8741, help="listen port (default 8741)")
    ap.add_argument("--persist", default="", help="JSON store path (survives restart)")
    ap.add_argument("--register", nargs=2, metavar=("NAME", "FILE"),
                    help="register a section from file and exit (no server)")
    args = ap.parse_args(argv)

    store = ManifestStore(Path(args.persist) if args.persist else None)

    if args.register:
        name, fpath = args.register
        text = Path(fpath).read_text(encoding="utf-8")
        rec = store.register(name, text)
        print(json.dumps(rec, ensure_ascii=False, indent=2))
        return 0

    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    Handler.store = store
    print(f"manifest_server: listening on 127.0.0.1:{args.port} "
          f"(persist={args.persist or 'memory-only'})", file=sys.stderr)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("manifest_server: stopped", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())