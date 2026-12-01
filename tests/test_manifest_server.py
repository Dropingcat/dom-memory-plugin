"""Tests for manifest_server.py (POINTER backend) + prompt_compressor POINTER wiring."""
import json
import sys
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from manifest_server import ManifestStore, Handler, _semantic_summary
from prompt_compressor import _register_pointer, _MANIFEST_BASE, compress, PromptSection


class TestManifestStore(unittest.TestCase):
    def test_register_returns_ref(self):
        store = ManifestStore()
        rec = store.register("code_mode_host", "You MUST verify state. You SHOULD log.")
        self.assertIn("ref", rec)
        self.assertTrue(rec["ref"].startswith("manifest://"))
        self.assertEqual(len(rec["hash"]), 12)  # I3: sha256[:12]

    def test_hash_deterministic(self):
        store = ManifestStore()
        a = store.register("a", "same text")
        b = store.register("b", "same text")
        self.assertEqual(a["hash"], b["hash"])  # I3 determinism

    def test_get_manifest_hits(self):
        store = ManifestStore()
        rec = store.register("code_mode", "some content")
        hit = store.get_manifest(rec["hash"])
        self.assertIsNotNone(hit)
        self.assertEqual(hit["name"], "code_mode")
        self.assertIn("summary", hit)

    def test_get_section_returns_full_text(self):
        store = ManifestStore()
        rec = store.register("otel", "OpenTelemetry tracing context propagation")
        hit = store.get_section(rec["hash"], "s1")
        self.assertIsNotNone(hit)
        self.assertEqual(hit["text"], "OpenTelemetry tracing context propagation")  # on-demand

    def test_persist_roundtrip(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "store.json"
            s1 = ManifestStore(p)
            s1.register("skill", "planning skill content v1")
            s2 = ManifestStore(p)  # reload from disk
            self.assertEqual(s2.health()["sections"], 1)


class TestManifestServerHTTP(unittest.TestCase):
    """Live HTTP test on ephemeral port."""

    @classmethod
    def setUpClass(cls):
        cls.store = ManifestStore()
        Handler.store = cls.store
        from http.server import ThreadingHTTPServer
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.port = cls.srv.server_address[1]
        cls.thread = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.thread.start()
        time.sleep(0.05)

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def _get(self, path):
        import urllib.request
        from urllib.error import HTTPError
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}",
                                        timeout=2) as r:
                return json.loads(r.read().decode()), r.status
        except HTTPError as e:
            try:
                body = json.loads(e.read().decode())
            except Exception:
                body = {"error": "http %d" % e.code}
            return body, e.code
        except Exception as e:
            return {"error": str(e)}, 500

    def test_health(self):
        body, code = self._get("/health")
        self.assertEqual(code, 200)
        self.assertEqual(body["status"], "ok")

    def test_register_and_get(self):
        import urllib.request
        body = json.dumps({"name": "test_sec", "text": "section text here"}).encode()
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/manifest",
                                     data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=2) as r:
            rec = json.loads(r.read().decode())
        self.assertEqual(r.status, 201)
        self.assertTrue(rec["ref"].startswith("manifest://"))

        # GET manifest
        body, code = self._get(f"/manifest/{rec['hash']}")
        self.assertEqual(code, 200)
        self.assertEqual(body["name"], "test_sec")

    def test_404_unknown_hash(self):
        _, code = self._get("/manifest/000000000000")
        self.assertEqual(code, 404)


class TestCompressorPointerWiring(unittest.TestCase):
    def test_pointer_action_emits_ref(self):
        s = PromptSection(name="code_mode_host", text="You MUST verify. You SHOULD log.",
                          token_est=12, cacheable=True)
        r = compress(s)
        self.assertEqual(r["action"], "POINTER")
        self.assertTrue(r["text"].startswith("[ref: manifest://"))
        self.assertGreater(r["tokens_saved"], 0)

    def test_pointer_fail_open_when_server_down(self):
        """I2: server down (wrong port) → _register_pointer still returns ref."""
        import prompt_compressor
        saved = prompt_compressor._MANIFEST_BASE
        prompt_compressor._MANIFEST_BASE = "http://127.0.0.1:1"  # nothing listening
        try:
            ref = _register_pointer("x", "some text")
            self.assertTrue(ref.startswith("manifest://"))  # fail-open, no crash
        finally:
            prompt_compressor._MANIFEST_BASE = saved


if __name__ == "__main__":
    unittest.main()