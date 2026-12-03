#!/usr/bin/env python3
"""AZER Termux Bridge agent. Executes only fixed, read-only diagnostic actions."""
import getpass
import json
import os
import platform
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API_BASE = os.environ.get("AZER_API_BASE", "").rstrip("/")
DEFAULT_ALLOWED_HOST = "azer-api-41i7.onrender.com"
ALLOWED_HOSTS = {item.strip().lower() for item in os.environ.get("AZER_API_ALLOWED_HOSTS", DEFAULT_ALLOWED_HOST).split(",") if item.strip()}
DEVICE_TOKEN = os.environ.get("AZER_BRIDGE_DEVICE_TOKEN", "")
DEVICE_ID = os.environ.get("AZER_BRIDGE_DEVICE_ID", "android-termux-1")
POLL_SECONDS = 4
LAB_DIR = Path.home() / "AZER-CyberLab"



def validate_api_base(value, allowed_hosts):
    """Reject unsafe API origins before attaching the device bearer token."""
    parsed = urllib.parse.urlsplit(value)
    host = (parsed.hostname or "").lower().rstrip(".")
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError("AZER_API_BASE has an invalid port.") from exc
    if parsed.scheme != "https" or not host:
        raise ValueError("AZER_API_BASE must be an HTTPS URL.")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("AZER_API_BASE must not contain credentials, query, or fragment.")
    if parsed.path not in ("", "/") or port not in (None, 443):
        raise ValueError("AZER_API_BASE must be an origin only, without a path or custom port.")
    if host not in allowed_hosts:
        raise ValueError("AZER_API_BASE host is not in AZER_API_ALLOWED_HOSTS.")
    return "https://" + host


def api(method, path, payload=None):
    url = API_BASE + path
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        url, data=data, method=method,
        headers={"Authorization": "Bearer " + DEVICE_TOKEN, "Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            raw = response.read()
            return response.status, json.loads(raw.decode()) if raw else None
    except urllib.error.HTTPError as exc:
        if exc.code == 204:
            return 204, None
        raise RuntimeError("API returned HTTP " + str(exc.code)) from None


def request_local_approval(command_id, action, reason, input_fn=input):
    """Require an explicit, per-command confirmation at the Termux console."""
    print("\nAZER wants to run one read-only diagnostic:")
    print("  Action: " + str(action))
    print("  Reason: " + str(reason))
    print("  Command ID: " + str(command_id))
    try:
        answer = input_fn("Type YES to approve this command, or anything else to reject: ")
    except (EOFError, KeyboardInterrupt):
        print("\nNo approval received; command rejected.")
        return False
    return answer.strip() == "YES"


def execute(action):
    # Deliberately no shell, eval, arbitrary paths, package installs, or network scans.
    if action == "whoami":
        return getpass.getuser()
    if action == "pwd":
        return str(Path.cwd())
    if action == "system_info":
        return platform.platform()
    if action == "storage":
        usage = shutil.disk_usage(Path.home())
        return "total=%s bytes; used=%s bytes; free=%s bytes" % (usage.total, usage.used, usage.free)
    if action == "lab_tree":
        if not LAB_DIR.exists():
            return "AZER-CyberLab directory does not exist yet."
        lines = []
        for path in sorted(LAB_DIR.iterdir()):
            suffix = "/" if path.is_dir() else ""
            lines.append(path.name + suffix)
        return "\n".join(lines[:80]) or "(empty)"
    raise ValueError("Action is not allowlisted")


def main():
    global API_BASE
    try:
        API_BASE = validate_api_base(API_BASE, ALLOWED_HOSTS)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    if not DEVICE_TOKEN:
        raise SystemExit("Set AZER_BRIDGE_DEVICE_TOKEN in the local environment.")
    print("AZER Bridge connected. Waiting for approved, allowlisted diagnostics. Ctrl+C to stop.")
    while True:
        try:
            query = urllib.parse.urlencode({"device_id": DEVICE_ID})
            status, command = api("GET", "/v1/bridge/device/next?" + query)
            if status == 204 or not command:
                time.sleep(POLL_SECONDS)
                continue
            command_id = command["command_id"]
            action = command["action"]
            reason = command.get("reason", "")
            if not request_local_approval(command_id, action, reason):
                output = "Rejected locally: explicit YES confirmation was not received."
                state = "error"
            else:
                print("Local approval received for: " + action)
                try:
                    output = execute(action)
                    state = "done"
                except Exception as exc:
                    output = type(exc).__name__ + ": " + str(exc)
                    state = "error"
            api("POST", "/v1/bridge/device/result?" + query, {
                "command_id": command_id, "state": state, "output": output[:8000]
            })
            print("Result sent to AZER API: " + state)
        except KeyboardInterrupt:
            print("\nAZER Bridge stopped.")
            return
        except Exception as exc:
            print("Bridge connection error: " + str(exc))
            time.sleep(8)


if __name__ == "__main__":
    main()
