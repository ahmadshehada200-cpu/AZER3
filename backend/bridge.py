"""Narrow, approval-gated command queue for the AZER Termux bridge.

Only predefined, read-only diagnostics are accepted. Never add a shell/exec action.
"""
import os
import sqlite3
import uuid
import hmac
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal, Optional

from fastapi import APIRouter, Header, HTTPException, Response
from pydantic import BaseModel, Field

router = APIRouter(prefix="/v1/bridge", tags=["AZER Bridge"])

DB_PATH = os.getenv("DATABASE_PATH", "./azer.db")
ADMIN_TOKEN = os.getenv("AZER_BRIDGE_ADMIN_TOKEN", "")
DEVICE_TOKEN = os.getenv("AZER_BRIDGE_DEVICE_TOKEN", "")
DEVICE_ID = os.getenv("AZER_BRIDGE_DEVICE_ID", "android-termux-1")
ACTIONS = {"whoami", "pwd", "system_info", "storage", "lab_tree"}


def _db():
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("""
        CREATE TABLE IF NOT EXISTS bridge_commands (
            id TEXT PRIMARY KEY,
            device_id TEXT NOT NULL,
            action TEXT NOT NULL,
            reason TEXT NOT NULL,
            state TEXT NOT NULL,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            output TEXT,
            finished_at TEXT
        )
    """)
    conn.commit()
    return conn


def _auth(value: Optional[str], expected: str, label: str):
    if not expected:
        raise HTTPException(503, f"{label} is not configured")
    # Require the standard scheme; never accept a bare token.
    if not value or not value.startswith("Bearer "):
        raise HTTPException(401, "Invalid credentials")
    supplied = value[len("Bearer "):].strip()
    if not supplied or not hmac.compare_digest(supplied, expected):
        raise HTTPException(401, "Invalid credentials")


class CommandRequest(BaseModel):
    action: Literal["whoami", "pwd", "system_info", "storage", "lab_tree"]
    reason: str = Field(min_length=3, max_length=300)
    device_id: str = Field(default=DEVICE_ID, min_length=1, max_length=80)


class CommandResult(BaseModel):
    command_id: str = Field(min_length=1, max_length=80)
    state: Literal["done", "error"]
    output: str = Field(default="", max_length=8000)


@router.post("/commands")
def enqueue_command(body: CommandRequest, authorization: Optional[str] = Header(default=None)):
    """Admin endpoint. The trusted ChatGPT connector must obtain explicit user approval before calling."""
    _auth(authorization, ADMIN_TOKEN, "AZER_BRIDGE_ADMIN_TOKEN")
    if body.device_id != DEVICE_ID:
        raise HTTPException(400, "Unknown device")
    command_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    conn = _db()
    try:
        conn.execute(
            "INSERT INTO bridge_commands(id,device_id,action,reason,state,created_at,expires_at) VALUES(?,?,?,?,?,?,?)",
            (command_id, body.device_id, body.action, body.reason, "queued",
             now.isoformat(), (now + timedelta(minutes=5)).isoformat())
        )
        conn.commit()
    finally:
        conn.close()
    return {"command_id": command_id, "state": "queued", "action": body.action, "device_id": body.device_id}


@router.get("/device/next")
def next_command(device_id: str, authorization: Optional[str] = Header(default=None)):
    _auth(authorization, DEVICE_TOKEN, "AZER_BRIDGE_DEVICE_TOKEN")
    if device_id != DEVICE_ID:
        raise HTTPException(403, "Unknown device")
    now = datetime.now(timezone.utc).isoformat()
    conn = _db()
    try:
        # Serialize claim operations so two polling workers cannot claim the same row.
        conn.execute("BEGIN IMMEDIATE")
        # A command has a five-minute total lifetime, including time spent running.
        conn.execute(
            "UPDATE bridge_commands SET state='expired' "
            "WHERE state IN ('queued','running') AND expires_at < ?",
            (now,),
        )
        row = conn.execute(
            "SELECT id, action, reason FROM bridge_commands "
            "WHERE device_id=? AND state='queued' AND expires_at >= ? "
            "ORDER BY created_at LIMIT 1",
            (device_id, now)
        ).fetchone()
        if row is None:
            conn.commit()
            return Response(status_code=204)
        cur = conn.execute(
            "UPDATE bridge_commands SET state='running' WHERE id=? AND state='queued' AND expires_at >= ?",
            (row["id"], now),
        )
        if cur.rowcount != 1:
            conn.rollback()
            return Response(status_code=204)
        conn.commit()
        return {"command_id": row["id"], "action": row["action"], "reason": row["reason"]}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@router.post("/device/result")
def submit_result(body: CommandResult, device_id: str, authorization: Optional[str] = Header(default=None)):
    _auth(authorization, DEVICE_TOKEN, "AZER_BRIDGE_DEVICE_TOKEN")
    if device_id != DEVICE_ID:
        raise HTTPException(403, "Unknown device")
    now = datetime.now(timezone.utc).isoformat()
    conn = _db()
    try:
        cur = conn.execute(
            "UPDATE bridge_commands SET state=?, output=?, finished_at=? "
            "WHERE id=? AND device_id=? AND state='running' AND expires_at >= ?",
            (body.state, body.output[:8000], now, body.command_id, device_id, now)
        )
        conn.commit()
        if cur.rowcount != 1:
            raise HTTPException(404, "Running command not found or expired")
    finally:
        conn.close()
    return {"command_id": body.command_id, "state": body.state}


@router.get("/commands/{command_id}")
def command_status(command_id: str, authorization: Optional[str] = Header(default=None)):
    _auth(authorization, ADMIN_TOKEN, "AZER_BRIDGE_ADMIN_TOKEN")
    conn = _db()
    try:
        row = conn.execute(
            "SELECT id, action, reason, state, created_at, expires_at, output, finished_at FROM bridge_commands WHERE id=?",
            (command_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(404, "Command not found")
        return dict(row)
    finally:
        conn.close()
