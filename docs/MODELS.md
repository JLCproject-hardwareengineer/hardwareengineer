# AI model framework

hw-audit is fully usable offline. A model is optional and is only used to explain findings, rank repairs, extract
LED/design parameters, and choose among registered read-only agent tools. It never emits free-form JavaScript that is
executed, and it never receives or returns EDA write code.

## Providers

| Provider id | Display name | Env prefix | Default base URL | Structured default |
| --- | --- | --- | --- | --- |
| `deepseek` | DeepSeek | `HW_AUDIT_DEEPSEEK_` | `https://api.deepseek.com` | `json_object` |
| `kimi` | Kimi (Moonshot) | `HW_AUDIT_KIMI_` | `https://api.moonshot.cn/v1` | `json_schema` |
| `glm` | 智谱 GLM | `HW_AUDIT_GLM_` | `https://open.bigmodel.cn/api/paas/v4` | `json_object` |
| `minimax` | MiniMax | `HW_AUDIT_MINIMAX_` | `https://api.minimaxi.com/v1` | `json_object` |
| `mimo` | 小米 MiMo | `HW_AUDIT_MIMO_` | `https://api.xiaomimimo.com/v1` | `json_object` |
| `doubao` | 豆包（火山方舟） | `HW_AUDIT_DOUBAO_` | `https://ark.cn-beijing.volces.com/api/v3` | `json_object` |
| `qwen` | 通义千问（百炼） | `HW_AUDIT_QWEN_` | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `json_schema` |
| `mistral` | Mistral | `HW_AUDIT_MISTRAL_` | `https://api.mistral.ai/v1` | `json_object` |
| `xai` | xAI Grok | `HW_AUDIT_XAI_` | `https://api.x.ai/v1` | `json_object` |
| `openai` | OpenAI | `HW_AUDIT_OPENAI_` | `https://api.openai.com/v1` | `json_schema` |
| `gemini` | Google Gemini | `HW_AUDIT_GEMINI_` | `https://generativelanguage.googleapis.com/v1beta/openai` | `json_object` |
| `cohere` | Cohere | `HW_AUDIT_COHERE_` | `https://api.cohere.ai/compatibility/v1` | `json_object` |

HardwareEngineer does **not** use OpenCode cloud services or free models. Every model must be configured with the
user's own API key. There is no model picker: `model setup --provider <id> --api-key <key>` selects the provider default automatically.

Per provider: `<PREFIX>API_KEY`, `<PREFIX>MODEL`, optional `<PREFIX>BASE_URL`, `<PREFIX>STRUCTURED_MODE`
(`json_object` or `json_schema`), `<PREFIX>TIMEOUT_SECONDS` (clamped 3–120 s).

## Tasks and routes

| Task | Default order |
| --- | --- |
| `explain` | kimi, qwen, deepseek, glm, doubao, minimax, mimo |
| `plan_generation` | deepseek, qwen, kimi, glm, doubao, minimax, mimo |
| `repair_ranking` | glm, doubao, deepseek, qwen, kimi, minimax, mimo |
| `agent_step` | deepseek, qwen, kimi, glm, doubao, minimax, mimo |

Override with `HW_AUDIT_LLM_ROUTE_EXPLAIN`, `..._PLAN_GENERATION`, `..._REPAIR_RANKING`, `..._AGENT_STEP`
(comma-separated provider ids), or store `routes` in `models.json`. The active provider is prepended when no explicit
override exists.

The default provider model ids suggested by `model setup` are starting points and may change upstream; edit the profile
with `model setup --provider <id> --model <exact-model-id>` when your account exposes different names.

## Storage and precedence

1. `HW_AUDIT_*_API_KEY` in the real environment always wins.
2. Otherwise `.hw-audit/secrets.json` (project) or the user profile supplies the key.
3. `<workspace>/.hw-audit/models.json` supplies model/base URL/structured mode/timeout/active provider/routes.
4. `model setup --no-save-key` keeps the key out of disk storage; set the env var instead.

`model status` exposes only `keyConfigured` and a masked hint (`sk-…abcd`). `model env` prints redacted environment
exports unless `--show-secret` is passed. Reports never contain keys.

## Failure behaviour

Every provider failure (missing key, 401/403, 429, 5xx, timeout, connection error, invalid JSON, schema mismatch, empty
response) becomes an attempt record and the next provider is tried. If nothing succeeds, the caller receives
`status: unavailable` and continues; audit and LED generation never fail because the model is offline. `model test`
performs one tiny schema-validated completion and reports latency and attempt errors without printing the key.

## Agent/design safety

`led --ai` asks for a JSON object with `supplyV`, `color`, `currentMA`, `count`, `topology`, `package`, `title` and
`assumptions`. The result is validated against a closed schema and clamped; electrical calculation and file generation
remain deterministic. The guarded agent kernel only executes registered tools; write tools become pending approvals.

