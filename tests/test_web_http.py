"""HTTP behaviour of the assembled Studio app: compression and browser caching.

Requests go straight through the ASGI app (no server, no httpx), so these run wherever the web extra is
installed.
"""
from __future__ import annotations

import asyncio
import gzip
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rapidfoam.geometry.stl import write_stl  # noqa: E402
from rapidfoam.web.app import create_app  # noqa: E402
from rapidfoam.web.routers import stl as stl_router  # noqa: E402

STATIC = Path(__file__).resolve().parents[1] / "src" / "rapidfoam" / "web" / "static"


def _request(app, method: str, path: str, headers: dict[str, str] | None = None) -> tuple[int, dict[str, str], bytes]:
    """One HTTP request through the ASGI app: (status, lower-cased headers, body)."""
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method,
        "scheme": "http", "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": "",
        "headers": [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()],
        "client": ("127.0.0.1", 50000), "server": ("127.0.0.1", 8000),
    }
    messages: list[dict] = []
    sent = False

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": b"", "more_body": False}
        await asyncio.sleep(3600)  # the client stays connected; cancelled when the response is done

    async def send(message):
        messages.append(message)

    asyncio.run(app(scope, receive, send))
    start = next(m for m in messages if m["type"] == "http.response.start")
    head = {k.decode().lower(): v.decode() for k, v in start["headers"]}
    body = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    return start["status"], head, body


def get(app, path: str, headers: dict[str, str] | None = None) -> tuple[int, dict[str, str], bytes]:
    """One GET through the ASGI app: (status, lower-cased headers, body)."""
    return _request(app, "GET", path, headers)


class LocalSecurityMiddlewareTest(unittest.TestCase):
    def setUp(self):
        self.app = create_app()

    def test_blocks_non_local_host_dns_rebinding(self):
        status, _, _ = _request(self.app, "GET", "/api/app/info", {"Host": "evil.example:8000"})
        self.assertEqual(status, 403)

    def test_blocks_cross_origin_and_cross_site_mutations(self):
        s1, _, _ = _request(
            self.app, "POST", "/api/cluster/disconnect",
            {"Host": "127.0.0.1:8000", "Origin": "https://evil.example"},
        )
        self.assertEqual(s1, 403)
        s2, _, _ = _request(
            self.app, "POST", "/api/cluster/disconnect",
            {"Host": "127.0.0.1:8000", "Sec-Fetch-Site": "cross-site"},
        )
        self.assertEqual(s2, 403)

    def test_allows_local_host_and_sets_hardening_headers(self):
        status, head, _ = _request(self.app, "GET", "/api/app/info", {"Host": "127.0.0.1:8000"})
        self.assertEqual(status, 200)
        self.assertEqual(head.get("x-content-type-options"), "nosniff")
        self.assertEqual(head.get("referrer-policy"), "no-referrer")

    def test_vendor_scripts_are_bundled_locally_with_no_cdn_scripts(self):
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        self.assertNotIn('<script src="https://', html)
        for name in ("three.min.js", "OrbitControls.js", "STLLoader.js", "chart.umd.min.js"):
            status, _, body = get(self.app, f"/vendor/{name}", {"Host": "127.0.0.1:8000"})
            self.assertEqual(status, 200, name)
            self.assertGreater(len(body), 1000, name)


class StaticFrontEndTest(unittest.TestCase):
    def setUp(self):
        self.app = create_app()

    def test_scripts_are_gzipped_and_always_revalidated(self):
        status, head, body = get(self.app, "/js/app.js", {"Accept-Encoding": "gzip, deflate"})
        self.assertEqual(status, 200)
        self.assertEqual(head.get("content-encoding"), "gzip")
        self.assertEqual(head.get("cache-control"), "no-cache")
        original = (STATIC / "js" / "app.js").read_bytes()
        self.assertEqual(gzip.decompress(body), original)
        self.assertLess(len(body), len(original) / 3)

    def test_unchanged_script_is_a_304(self):
        _, head, _ = get(self.app, "/js/app.js")
        status, again, body = get(self.app, "/js/app.js", {"If-None-Match": head["etag"]})
        self.assertEqual(status, 304)
        self.assertEqual(body, b"")
        self.assertEqual(again.get("cache-control"), "no-cache")

    def test_index_and_plain_clients(self):
        status, head, body = get(self.app, "/")
        self.assertEqual(status, 200)
        self.assertEqual(head.get("cache-control"), "no-cache")
        self.assertNotIn("content-encoding", head)  # no Accept-Encoding: sent as is
        self.assertEqual(body, (STATIC / "index.html").read_bytes())

    def test_small_responses_are_not_compressed(self):
        with patch.object(stl_router, "PROJECT_ROOT", Path(tempfile.mkdtemp())):
            status, head, body = get(self.app, "/api/stl/list", {"Accept-Encoding": "gzip"})
        self.assertEqual(status, 200)
        self.assertLess(len(body), 1024)
        self.assertNotIn("content-encoding", head)
        self.assertTrue(body.startswith((b"[", b"{")))


class StlResponseTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        tris = [((0.0, 0.0, 1.0), (i * 0.1, 0.0, 0.0), (i * 0.1 + 0.1, 0.0, 0.0), (i * 0.1, 0.1, 0.0))
                for i in range(100)]
        write_stl(self.root / "stl" / "wing.stl", "wing", tris)
        self.app = create_app()

    def test_stl_is_not_gzipped_and_is_revalidated(self):
        with patch.object(stl_router, "PROJECT_ROOT", self.root):
            status, head, body = get(self.app, "/api/stl/file/wing.stl", {"Accept-Encoding": "gzip"})
        self.assertEqual(status, 200)
        self.assertNotIn("content-encoding", head)
        self.assertEqual(head.get("cache-control"), "no-cache")
        self.assertEqual(body, (self.root / "stl" / "wing.stl").read_bytes())

    def test_preview_copy_is_revalidated_too(self):
        with patch.object(stl_router, "PROJECT_ROOT", self.root), \
                patch.object(stl_router, "PREVIEW_MIN_BYTES", 0), \
                patch.object(stl_router, "_PREVIEW_DIR", self.root / "previews"):
            status, head, _ = get(self.app, "/api/stl/file/wing.stl", {"Accept-Encoding": "gzip"})
        self.assertEqual(status, 200)
        self.assertNotIn("content-encoding", head)
        self.assertEqual(head.get("cache-control"), "no-cache")
        self.assertIn("x-rapidfoam-preview", head)


if __name__ == "__main__":
    unittest.main()
