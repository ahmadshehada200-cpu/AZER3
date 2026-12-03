# AZER Bridge Secure (MVP)

This branch adds a narrow, approval-gated bridge between the AZER API and a Termux agent.

## Safety model

- The API accepts only a fixed set of read-only diagnostic actions: `whoami`, `pwd`, `system_info`, `storage`, and `lab_tree`.
- There is deliberately no shell command, arbitrary executable, file-write, package-install, port-scan, or network-attack endpoint.
- A ChatGPT-side integration must call `POST /v1/bridge/commands` only after the user approves the exact action in the conversation.
- Before every action, the Termux agent displays the exact action, reason, and command ID, then requires the operator to type the exact word `YES` in the Termux console. Any other input, EOF, or interruption rejects the action.
- This is a local Termux confirmation, not approval inside the ChatGPT conversation. The current chat has no connected command action and cannot relay an approval into the phone.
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

The Termux agent independently asks for local confirmation before running each received action. A rejected action is reported as an error and is not executed.

## Termux setup

Install Python if needed, then place `termux/azer_bridge_agent.py` on the phone. Set `AZER_API_BASE` to the deployed HTTPS API URL and set the device token locally in Termux. When the agent receives a request, review the action and reason printed in Termux; type exactly `YES` to approve that one action. Press Enter without typing YES (or type anything else) to reject. Do not expose an SSH daemon or open inbound ports on the phone.

## Current limitation

This API and phone agent do not by themselves create a callable ChatGPT action. A dedicated authenticated ChatGPT connector / custom app must be connected to these endpoints before commands can be requested from this chat. Until that integration exists, the user must not assume this conversation can directly execute commands on Termux.

## Deployment note

The Render service uses SQLite by default. On a free ephemeral filesystem, queued requests and results can be lost on restart or spin-down. Use a persistent database before relying on the bridge for important operations.


## Tests

Run the bridge unit tests locally with:

```bash
python -m pip install "fastapi>=0.115,<1.0" "pydantic>=2,<3"
python -m unittest discover -s tests -v
```

GitHub Actions runs the same unit tests for pull requests that modify the bridge or its tests. These tests cover the allowlist, separate admin/device authentication, device identity, empty queues, the enqueue/poll/result/status lifecycle, and the Termux prompt's exact-YES approval rule.


## Security review hardening

- Both API roles require the explicit `Bearer` authorization scheme; bare tokens are rejected.
- Device polling claims a queued row inside a SQLite `BEGIN IMMEDIATE` transaction to serialize concurrent pollers.
- Commands expire after five minutes, including while running. Results arriving after expiry are rejected, so abandoned work cannot remain active indefinitely.
- The API cannot independently prove that a human approved an action. The local Termux prompt is an additional device-side safeguard, not proof of approval in ChatGPT. A future trusted ChatGPT connector must obtain explicit approval for the exact action before calling the admin endpoint. Do not expose the admin token to the phone or to an untrusted client.
- The current unit tests validate selected API functions directly; they are not a full end-to-end deployment or penetration test.
