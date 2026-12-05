# Settings and operating modes

Settings live in `<workspace>/.hw-audit/settings.json`.

```powershell
hw-audit settings modes
hw-audit settings get
hw-audit settings set auto_build true
hw-audit settings set mode manufacture
hw-audit settings reset
```

## Modes

| Mode | Intent |
| --- | --- |
| `wish` | research + generate + real JLC build + 3D; no purchase |
| `fast` | minimal research, no build/3D |
| `balanced` | research + 3D, no build by default |
| `deep` | more research and steps, build + 3D |
| `manufacture` | build + 3D + purchase URL |
| `offline` | no network, no build; deterministic file checks |
| `debug` | verbose research/build diagnostics |

## Keys

`language`, `default_engine`, `auto_research`, `auto_build`, `auto_purchase`, `auto_3d`, `route`, `layers`,
`research_limit`, `max_steps`, `temperature`, `out`, `overwrite`, `open_when_done`, `keep_session`, `verbose`,
`confirm_writes`, `fallback_to_keywords`, `allow_network`, `allow_npx`, `mode`.

API keys are **not** stored here. Use `hw-audit model setup` (`.hw-audit/models.json` + `secrets.json`) or environment
variables `HW_AUDIT_<PROVIDER>_API_KEY`.
