# AZER Bridge Secure (MVP)

This branch adds a narrow, approval-gated bridge between the AZER API and a Termux agent.

## Safety model

- The API accepts only a fixed set of read-only diagnostic actions: `whoami`, `pwd`, `system_info`, `storage`, and `lab_tree`.
- There is deliberately no shell command, arbitrary executable, file-write, package-install, port-scan, or network-attack endpoint.
- A ChatGPT-side integration must call `POST /v1/bridge/commands` only after the user approves the exact action in the conversation.
- The Termux agent polls over HTTPS and runs only the fixed local action mapping.
- Admin and device tokens are separate Render environment variables. Never put either token in GitHub, an APK, or a chat message.

## Render environment

Set these secrets in the Render service environment (not in the repository):

- `AZER_BRIDGE_ADMIN_TOKEN`: random high-entropy token held only by the future ChatGPT connector.
- `AZER_BRIDGE_DEVICE_TOKEN`: different random high-entropy token held by the Termux agent.
- `AZER_BRIDGE_DEVICE_ID`: `android-termux-1` (or a unique device identifier).

The existing `AZER_API_TOKEN` continues to protect the AZER chat API. Do not reuse it for the bridge.

## API flow

1. After explicit user approval, the ChatGPT connector calls `POST /v1/bridge/commands` with an allowlisted action and a short reason.
2. The phone agent polls `GET /v1/bridge/device/next?device_id=android-termux-1`.
3. The agent runs the fixed local action and posts the result to `POST /v1/bridge/device/result?device_id=android-termux-1`.
4. The connector reads `GET /v1/bridge/commands/{command_id}`.

## Termux setup

Install Python if needed, then place `termux/azer_bridge_agent.py` on the phone. Set `AZER_API_BASE` to the deployed HTTPS API URL and set the device token locally in Termux. Start the agent with Python. Do not expose an SSH daemon or open inbound ports on the phone.

## Current limitation

This API and phone agent do not by themselves create a callable ChatGPT action. A dedicated authenticated ChatGPT connector / custom app must be connected to these endpoints before commands can be requested from this chat. Until that integration exists, the user must not assume this conversation can directly execute commands on Termux.

## Deployment note

The Render service uses SQLite by default. On a free ephemeral filesystem, queued requests and results can be lost on restart or spin-down. Use a persistent database before relying on the bridge for important operations.
