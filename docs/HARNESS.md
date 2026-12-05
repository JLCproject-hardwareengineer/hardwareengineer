# DSH-inspired harness (no GUI)

HardwareEngineer 1.1.7 borrows the *architecture ideas* of the MIT-licensed
[DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness), not its Web/Desktop UI or its runtime:

- **plugin seams** → mode/tool registries and MCP contracts;
- **AgentLoop** → `run_loop()`: a strategy that fails does not stop the run; the next strategy is tried until the round
  budget is exhausted;
- **Agent Teams / task board** → `decompose()` builds dependency levels; `dispatch()` runs the 12 specialist agents in
  parallel and hands the plan to the design flow;
- **embedded host** → `LocalService` starts an authenticated localhost HTTP service inside the process (no separate
  daemon EXE, no GUI);
- **DeepSeek first** → the default LLM route starts with DeepSeek for explain/plan/repair/agent-step, then falls back to
  the other direct providers.

Commands:

```powershell
hardwareengineer dispatch "5V LED PCB with enclosure"
hardwareengineer loop "5V RC low-pass" --rounds 2
hardwareengineer service start
hardwareengineer service status
```

`loop` writes each attempt under `.hw-audit/loop/` and reports every failed strategy before the successful one.
`dispatch` reports the dependency graph and parallel groups; no result is fabricated if an external tool is missing.
