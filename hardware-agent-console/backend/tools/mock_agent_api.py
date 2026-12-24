"""Local OpenAI-compatible mock AI Agent API for demos and E2E verification.

Run:  python backend/tools/mock_agent_api.py --host 127.0.0.1 --port 8788
Then configure the console (AI AGENT -> 配置) with:
  Base URL: http://127.0.0.1:8788/v1
  Model:    mock-hardware-agent
  API Key:  any non-empty key

It implements POST /v1/chat/completions and answers each workflow step with
structured JSON (reply / summary / highlights / risks / suggestions) derived
from the step context sent by the backend.
"""

from __future__ import annotations

import argparse
import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


def _load_context(body: dict[str, Any]) -> dict[str, Any]:
    messages = body.get("messages") or []
    for message in reversed(messages):
        if message.get("role") == "user":
            content = message.get("content") or ""
            try:
                parsed = json.loads(content)
            except ValueError:
                return {}
            return parsed if isinstance(parsed, dict) else {}
    return {}


def _build_content(context: dict[str, Any]) -> str:
    step = context.get("step") or {}
    title = str(step.get("title") or "当前步骤")
    order = step.get("order") or 1
    total = step.get("total") or 1
    user_request = str(context.get("user_request") or "")
    section = context.get("step_output") or {}
    items = section.get("items") or []
    highlights: list[str] = []
    for item in items[:4]:
        if isinstance(item, dict) and item.get("label"):
            highlights.append(f"{item['label']}：{item.get('value', '')}")
    if not highlights:
        highlights = [f"步骤 {order}/{total} 结构化输出已写入生成产物", f"输入请求：{user_request[:48]}"]
    risks: list[str] = []
    if isinstance(context.get("safety_rules"), list):
        risks.append("制造参数差异与 BOM 缺料必须逐行人工确认，本控制台不会自动下单。")
    if order >= total:
        risks.append("已到达审批门：需人工审阅费用快照后才解锁嘉立创外链。")
    elif order == total - 1:
        risks.append("下一步完成即进入审批门，请提前核对差异项。")
    summary = str(section.get("summary") or f"完成第 {order}/{total} 步「{title}」。")
    payload = {
        "reply": (
            f"[mock AI Agent] 已按你的请求完成第 {order}/{total} 步「{title}」。{summary} "
            "我本次只执行了这一步，不会自动推进；请发送下一条请求继续。"
        ),
        "summary": summary,
        "highlights": highlights,
        "risks": risks,
        "suggestions": [],
    }
    return json.dumps(payload, ensure_ascii=False)


class MockAgentHandler(BaseHTTPRequestHandler):
    server_version = "MockHardwareAgent/1.0"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        print(f"[mock-ai] {self.command} {self.path} -> {args[1] if len(args) > 1 else ''}", flush=True)

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:  # noqa: N802
        if self.path.rstrip("/") in {"/v1/models", "/models"}:
            self._send_json(
                200,
                {"object": "list", "data": [{"id": "mock-hardware-agent", "object": "model"}]},
            )
            return
        self._send_json(404, {"error": {"message": "not found"}})

    def do_POST(self) -> None:  # noqa: N802
        if self.path.rstrip("/") not in {"/v1/chat/completions", "/chat/completions"}:
            self._send_json(404, {"error": {"message": "not found"}})
            return
        auth = self.headers.get("Authorization") or ""
        if not auth.startswith("Bearer ") or not auth[7:].strip():
            self._send_json(401, {"error": {"message": "missing bearer api key"}})
            return
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except ValueError:
            self._send_json(400, {"error": {"message": "invalid json body"}})
            return
        context = _load_context(body)
        content = _build_content(context)
        model = str(body.get("model") or "mock-hardware-agent")
        self._send_json(
            200,
            {
                "id": f"chatcmpl-mock-{int(time.time() * 1000)}",
                "object": "chat.completion",
                "created": int(time.time()),
                "model": model,
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": content},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 420,
                    "completion_tokens": 128,
                    "total_tokens": 548,
                },
            },
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Mock OpenAI-compatible AI Agent API")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8788)
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), MockAgentHandler)
    print(f"[mock-ai] listening on http://{args.host}:{args.port}/v1", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
