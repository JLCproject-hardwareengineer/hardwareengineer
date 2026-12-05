# OpenCode integration

## What is used

[OpenCode](https://github.com/anomalyco/opencode) is the open-source terminal agent whose main UI is a prompt
input box. The packaged `hw-audit.exe` carries a HardwareEngineer-branded build compiled from the supplied
`opencode-dev/opencode-dev` source; it launches directly without an npm install. Source checkouts use the local
binary/runtime by default; npx/download/update are disabled. No subscription, share, telemetry or free-model path is used.
The MIT notice is shipped at `packaging/vendor/OPENCODE-LICENSE.txt`.

## Configure

```powershell
hw-audit model setup
hw-audit opencode --config
hw-audit opencode
```

Files written:

```text
<workspace>/.opencode/opencode.json
<workspace>/.opencode/agent/hardware-engineer.md
<workspace>/AGENTS.md
```

`opencode.json` contains:

- `mcp.servers.hw-audit`: `python -m hw_audit mcp --workspace <workspace>`;
- `mcp.servers.jlc`: `<lceda-pro.exe> --mcp stdio`;
- `default_agent: "hardware-engineer"`;
- `provider.<id>` for every configured hw-audit model, using `{env:HW_AUDIT_<ID>_API_KEY}`;
- `model`: `<active>/<model>`.

The launcher injects only `HW_AUDIT_*_API_KEY` from `.hw-audit/secrets.json` into the OpenCode process; the key is not
written into `opencode.json`.

## Verified

- OpenCode 2.4.4-hardware.2 `mcp list`: `hw-audit` and `jlc` both `connected`.
- OpenCode agent with the user's configured API-key model called the `hw-audit_circuit_engines` MCP tool successfully.
- No OpenCode cloud service and no free model were used.
- `opencode models` listed `deepseek/deepseek-chat` from the generated provider config.
- `hw-audit opencode --mcp-list` is the reproducible status check.

## Commands

```powershell
hw-audit opencode                         # TUI
hw-audit opencode --config                # write config only
hw-audit opencode --mcp-list              # status
hw-audit opencode --run "make a 5V LED"   # one-shot
hw-audit opencode --run "..." --auto
```

OpenCode needs Node.js/npx or an installed `opencode` binary. Offline use the built-in `hw-audit studio` / `shell`
and file-mode audit.

## Languages

`AGENTS.md` instructs the agent to answer in the user's language and lists Chinese, English, Japanese, Korean as
examples; the model handles any language it supports. OpenCode's own menus are controlled by OpenCode, not hw-audit.

## Tool surface

MCP server `hw-audit` exposes the guarded registry plus:

- `circuit_engines`, `circuit_taxonomy`, `circuit_generate`;
- `jlc_status`, `jlc_docs_search`, `jlc_docs_sync`;
- `jlc_open`, `jlc_build`, `jlc_api_call`.

Write tools require `confirm=true`. The MCP server logs to stderr and keeps stdout as pure JSON-RPC.



