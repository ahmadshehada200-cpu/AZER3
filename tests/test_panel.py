"""Security-focused unit tests for the AZER Control panel.

Run with: python -m unittest discover -s tests -v
"""
import os
import unittest
from unittest.mock import patch

from collections import deque

from fastapi import HTTPException, Request, Response

from backend import panel


def make_request(headers=None, client=("127.0.0.1", 12345)):
    headers = headers or {}
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "https",
        "path": "/control",
        "raw_path": b"/control",
        "query_string": b"",
        "root_path": "",
        "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
        "client": client,
        "server": ("azer.example", 443),
    }
    return Request(scope)


class PanelSecurityTests(unittest.TestCase):
    def setUp(self):
        panel._login_failures.clear()
        self.env = patch.dict(os.environ, {
            "AZER_PANEL_PASSWORD": "unit-test-panel-password",
            "AZER_BRIDGE_ADMIN_TOKEN": "unit-test-admin-token",
        })
        self.env.start()

    def tearDown(self):
        panel._login_failures.clear()
        self.env.stop()

    def test_signed_session_round_trip_and_tamper_rejection(self):
        cookie, csrf = panel._new_session()
        request = make_request({"cookie": f"{panel.COOKIE_NAME}={cookie}"})
        self.assertEqual(panel._session(request), csrf)

        tampered = cookie[:-1] + ("A" if cookie[-1] != "A" else "B")
        request = make_request({"cookie": f"{panel.COOKIE_NAME}={tampered}"})
        self.assertIsNone(panel._session(request))

    def test_csrf_token_must_match_signed_session(self):
        cookie, csrf = panel._new_session()
        good = make_request({
            "cookie": f"{panel.COOKIE_NAME}={cookie}",
            "x-azer-csrf": csrf,
        })
        self.assertEqual(panel._require_csrf(good), csrf)

        bad = make_request({
            "cookie": f"{panel.COOKIE_NAME}={cookie}",
            "x-azer-csrf": "wrong-token",
        })
        with self.assertRaises(HTTPException) as raised:
            panel._require_csrf(bad)
        self.assertEqual(raised.exception.status_code, 403)

    def test_origin_requires_https_and_matching_host(self):
        panel._same_origin(make_request({
            "host": "azer.example",
            "origin": "https://azer.example",
        }))
        for origin in ("http://azer.example", "https://evil.example"):
            with self.subTest(origin=origin):
                with self.assertRaises(HTTPException) as raised:
                    panel._same_origin(make_request({
                        "host": "azer.example",
                        "origin": origin,
                    }))
                self.assertEqual(raised.exception.status_code, 403)

    def test_origin_header_is_mandatory(self):
        with self.assertRaises(HTTPException) as raised:
            panel._same_origin(make_request({"host": "azer.example"}))
        self.assertEqual(raised.exception.status_code, 403)

    def test_login_failure_tracking_is_bounded_and_prunes_expired_ips(self):
        now = 100000.0
        for index in range(panel.MAX_TRACKED_LOGIN_IPS + 50):
            panel._login_bucket(f"client-{index}", now)
        self.assertLessEqual(len(panel._login_failures), panel.MAX_TRACKED_LOGIN_IPS)

        panel._login_failures.clear()
        stale = deque([now - panel.LOGIN_WINDOW_SECONDS - 1])
        panel._login_failures["stale-client"] = stale
        panel._login_bucket("fresh-client", now)
        self.assertNotIn("stale-client", panel._login_failures)
        self.assertIn("fresh-client", panel._login_failures)

    def test_successful_login_sets_secure_http_only_session_cookie(self):
        request = make_request({
            "host": "azer.example",
            "origin": "https://azer.example",
        })
        response = Response()
        result = panel.login(
            panel.LoginRequest(password="unit-test-panel-password"),
            request,
            response,
        )
        self.assertTrue(result["ok"])
        cookie = response.headers["set-cookie"].lower()
        self.assertIn("httponly", cookie)
        self.assertIn("secure", cookie)
        self.assertIn("samesite=strict", cookie)
        self.assertIn("path=/control", cookie)

    def test_login_lockout_after_five_failed_attempts(self):
        request = make_request({
            "host": "azer.example",
            "origin": "https://azer.example",
        })
        for _ in range(panel.LOGIN_MAX_FAILURES):
            with self.assertRaises(HTTPException):
                panel.login(panel.LoginRequest(password="incorrect"), request, Response())
        with self.assertRaises(HTTPException) as raised:
            panel.login(panel.LoginRequest(password="incorrect"), request, Response())
        self.assertEqual(raised.exception.status_code, 429)

    def test_login_rejects_wrong_password_and_counts_failure(self):
        request = make_request({
            "host": "azer.example",
            "origin": "https://azer.example",
        })
        with self.assertRaises(HTTPException) as raised:
            panel.login(panel.LoginRequest(password="incorrect"), request, Response())
        self.assertEqual(raised.exception.status_code, 401)
        self.assertEqual(len(panel._login_failures["127.0.0.1"]), 1)


if __name__ == "__main__":
    unittest.main()
