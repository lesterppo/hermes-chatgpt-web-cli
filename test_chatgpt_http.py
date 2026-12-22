#!/usr/bin/env python3
"""Tests for the HTTP backend + catalog dispatcher (no network).
Run: python3 -m unittest test_chatgpt_http -v"""
import io, json, unittest

import chatgpt


class FakeResp(io.BytesIO):
    headers = {"content-type": "application/json"}
    def __enter__(self): return self
    def __exit__(self, *a): self.close()


def recording_opener(capture, payload=b'{"ok":true}'):
    def _open(req, timeout=None):
        capture.setdefault("calls", []).append(
            (req.get_method(), req.full_url,
             json.loads(req.data) if req.data else None))
        if "/api/auth/session" in req.full_url:
            return FakeResp(b'{"accessToken":"AAA","user":{"email":"x@y.z"}}')
        return FakeResp(payload)
    return _open


class TestParse(unittest.TestCase):
    def test_cookie_header(self):
        c = chatgpt.parse_cookie_jar(
            "__Secure-next-auth.session-token=AAA; cf_clearance=BBB")
        self.assertEqual(c["cf_clearance"], "BBB")

    def test_cookie_netscape_domain_filter(self):
        jar = (".chatgpt.com\tTRUE\t/\tTRUE\t0\t"
               "__Secure-next-auth.session-token\tAAA\n"
               ".example.com\tTRUE\t/\tTRUE\t0\tsid\tZZZ\n")
        c = chatgpt.parse_cookie_jar(jar)
        self.assertIn("__Secure-next-auth.session-token", c)
        self.assertNotIn("sid", c)

    def test_sse_parse(self):
        sse = (
            'data: {"conversation_id":"c1","message":{"id":"m1",'
            '"author":{"role":"assistant"},'
            '"content":{"parts":["Hel"]}}}\n'
            'data: {"conversation_id":"c1","message":{"id":"m1",'
            '"author":{"role":"assistant"},'
            '"content":{"parts":["Hello"]}}}\n'
            'data: [DONE]\n')
        self.assertEqual(chatgpt.parse_conversation_sse(sse),
                         ("Hello", "c1", "m1"))

    def test_cookie_name_repair(self):
        c = chatgpt.parse_cookie_jar(
            "Secure-next-auth.session-token.0=AAA; "
            "__Secure-next-auth.session-token.1=BBB")
        self.assertIn("__Secure-next-auth.session-token.0", c)

    def test_classify(self):
        self.assertEqual(chatgpt.classify_http_error(401), "auth-expired")
        self.assertEqual(chatgpt.classify_http_error(403, "Cloudflare"),
                         "bot-blocked")
        self.assertEqual(chatgpt.classify_http_error(429), "rate-limited")
        self.assertEqual(chatgpt.classify_http_error(
            403, "Unusual activity has been detected"),
            "unusual-activity")


class TestCatalog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = chatgpt.load_catalog()

    def test_counts(self):
        self.assertGreaterEqual(len(self.catalog["operations"]), 400)

    def test_unique(self):
        keys = [(o["method"], o["path"])
                for o in self.catalog["operations"]]
        self.assertEqual(len(keys), len(set(keys)))

    def test_shortcuts_resolve(self):
        for name, path in chatgpt.SHORTCUTS.items():
            if path is None:
                continue
            entry = chatgpt.find_operation(self.catalog, path)
            self.assertEqual(entry["path"], path, name)

    def test_every_operation_dispatches(self):
        failures = []
        for entry in self.catalog["operations"]:
            cap = {}
            client = chatgpt.ChatGPTHTTP(
                auth={"cookies": {"__Secure-next-auth.session-token": "AAA"}},
                opener=recording_opener(cap))
            params = {p: "test-id" for p in entry["path_params"]}
            try:
                chatgpt.call_entry(client, entry, params=params,
                                   query={"limit": 1},
                                   body={"probe": True}, yes=True)
            except Exception as e:
                failures.append((entry["method"], entry["path"], repr(e)))
                continue
            calls = [c for c in cap["calls"]
                     if "/api/auth/session" not in c[1]]
            expected = entry["path"]
            for p in entry["path_params"]:
                expected = expected.replace("{" + p + "}", "test-id")
            if not calls or calls[-1][0] != entry["method"] or \
                    expected not in calls[-1][1]:
                failures.append((entry["method"], entry["path"],
                                 f"got {calls[-1] if calls else None}"))
        self.assertEqual(failures, [])

    def test_destructive_gate(self):
        entry = {"method": "DELETE",
                 "path": "/backend-api/conversation/id/{conversation_id}",
                 "path_params": ["conversation_id"]}
        client = chatgpt.ChatGPTHTTP(auth={"cookies": {}},
                                     opener=recording_opener({}))
        with self.assertRaises(SystemExit):
            chatgpt.call_entry(client, entry,
                               params={"conversation_id": "x"}, yes=False)


if __name__ == "__main__":
    unittest.main()
