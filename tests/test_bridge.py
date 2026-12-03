"""Unit tests for the AZER Bridge allowlisted command lifecycle.

Run with: python -m unittest discover -s tests -v
"""
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import HTTPException
from pydantic import ValidationError

from backend import bridge
from termux import azer_bridge_agent


class LocalApprovalTests(unittest.TestCase):
    def test_only_exact_yes_approves(self):
        self.assertTrue(azer_bridge_agent.request_local_approval(
            "id-1", "pwd", "inspect working directory", input_fn=lambda _: "YES"
        ))
        for answer in ("yes", "y", " YES PLEASE", "", "no"):
            with self.subTest(answer=answer):
                self.assertFalse(azer_bridge_agent.request_local_approval(
                    "id-1", "pwd", "inspect working directory", input_fn=lambda _, a=answer: a
                ))

    def test_eof_rejects_without_approval(self):
        def no_input(_):
            raise EOFError
        self.assertFalse(azer_bridge_agent.request_local_approval(
            "id-1", "pwd", "inspect working directory", input_fn=no_input
        ))


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.old_values = {
            "DB_PATH": bridge.DB_PATH,
            "ADMIN_TOKEN": bridge.ADMIN_TOKEN,
            "DEVICE_TOKEN": bridge.DEVICE_TOKEN,
            "DEVICE_ID": bridge.DEVICE_ID,
        }
        bridge.DB_PATH = str(Path(self.temp_dir.name) / "bridge.sqlite3")
        bridge.ADMIN_TOKEN = "test-admin-token"
        bridge.DEVICE_TOKEN = "test-device-token"
        bridge.DEVICE_ID = "test-device"

    def tearDown(self):
        for name, value in self.old_values.items():
            setattr(bridge, name, value)
        self.temp_dir.cleanup()

    def test_only_allowlisted_actions_can_be_requested(self):
        for action in sorted(bridge.ACTIONS):
            request = bridge.CommandRequest(action=action, reason="approved diagnostic")
            self.assertEqual(request.action, action)
        with self.assertRaises(ValidationError):
            bridge.CommandRequest(action="shell", reason="run arbitrary command")

    def test_admin_authentication_requires_bearer_scheme(self):
        request = bridge.CommandRequest(action="pwd", reason="check working directory")
        for header in ("test-admin-token", "Bearer wrong", None):
            with self.subTest(header=header):
                with self.assertRaises(HTTPException) as raised:
                    bridge.enqueue_command(request, authorization=header)
                self.assertEqual(raised.exception.status_code, 401)

    def test_device_authentication_and_identity_are_required(self):
        with self.assertRaises(HTTPException) as raised:
            bridge.next_command("test-device", authorization="Bearer wrong")
        self.assertEqual(raised.exception.status_code, 401)
        with self.assertRaises(HTTPException) as raised:
            bridge.next_command("other-device", authorization="Bearer test-device-token")
        self.assertEqual(raised.exception.status_code, 403)

    def test_command_lifecycle(self):
        request = bridge.CommandRequest(
            action="system_info",
            reason="inspect local operating system",
            device_id="test-device",
        )
        queued = bridge.enqueue_command(request, authorization="Bearer test-admin-token")
        self.assertEqual(queued["state"], "queued")

        command = bridge.next_command("test-device", authorization="Bearer test-device-token")
        self.assertEqual(command["command_id"], queued["command_id"])
        self.assertEqual(command["action"], "system_info")

        result = bridge.CommandResult(
            command_id=queued["command_id"],
            state="done",
            output="Android / Termux test result",
        )
        submitted = bridge.submit_result(
            result,
            device_id="test-device",
            authorization="Bearer test-device-token",
        )
        self.assertEqual(submitted["state"], "done")

        status = bridge.command_status(
            queued["command_id"],
            authorization="Bearer test-admin-token",
        )
        self.assertEqual(status["state"], "done")
        self.assertEqual(status["output"], "Android / Termux test result")

    def test_running_command_is_not_delivered_twice(self):
        request = bridge.CommandRequest(
            action="pwd", reason="check working directory", device_id="test-device"
        )
        queued = bridge.enqueue_command(request, authorization="Bearer test-admin-token")
        first = bridge.next_command("test-device", authorization="Bearer test-device-token")
        second = bridge.next_command("test-device", authorization="Bearer test-device-token")
        self.assertEqual(first["command_id"], queued["command_id"])
        self.assertEqual(second.status_code, 204)

    def test_expired_running_command_rejects_late_result(self):
        request = bridge.CommandRequest(
            action="pwd", reason="check working directory", device_id="test-device"
        )
        queued = bridge.enqueue_command(request, authorization="Bearer test-admin-token")
        bridge.next_command("test-device", authorization="Bearer test-device-token")
        expired = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
        conn = bridge._db()
        try:
            conn.execute(
                "UPDATE bridge_commands SET expires_at=? WHERE id=?",
                (expired, queued["command_id"]),
            )
            conn.commit()
        finally:
            conn.close()

        result = bridge.CommandResult(command_id=queued["command_id"], state="done", output="late")
        with self.assertRaises(HTTPException) as raised:
            bridge.submit_result(
                result, device_id="test-device",
                authorization="Bearer test-device-token",
            )
        self.assertEqual(raised.exception.status_code, 404)

    def test_empty_queue_returns_no_content_response(self):
        response = bridge.next_command("test-device", authorization="Bearer test-device-token")
        self.assertEqual(response.status_code, 204)


if __name__ == "__main__":
    unittest.main()
