"""Audit panel: a self-contained HTML report, with an optional EDA iframe hook.

The panel HTML is generated locally and every project, finding and LLM string is escaped. It embeds no API key and no
absolute workspace path. Opening it in the EDA client is attempted only when the caller names an HTML file that the
extension actually serves; a local ``file://`` page is not silently passed off as an EDA panel.
"""

from __future__ import annotations

import html
import json
import time
import webbrowser
from pathlib import Path
from typing import Any

from ..bridge.gateway import BridgeClient, BridgeEndpoint
from ..errors import ActionError
from ..i18n import localize, normalize_lang, tr
from . import common

OPEN_IFRAME = """
const opened = await eda.sys_IFrame.openIFrame(%(file)s, %(width)s, %(height)s, %(id)s, %(props)s);
return { opened: !!opened };
"""

IFRAME_EXISTS = """
const exists = await eda.sys_IFrame.isIFrameAlreadyExist(%(id)s);
return { exists: !!exists };
"""


def _text(value: Any, lang: str) -> str:
    return html.escape(localize(value, lang))


_CSS = """
:root{color-scheme:dark}*{box-sizing:border-box}body{margin:0;background:#0f1216;color:#d7dee7;
font:14px/1.5 ui-sans-serif,system-ui,-apple-system,'Segoe UI',sans-serif}header{padding:24px 28px;
border-bottom:1px solid #253040;background:#121821}h1{margin:0 0 6px;font-size:22px}h2{margin:28px 0 10px;
font-size:16px;color:#9ecbff}.muted{color:#8896a8}.wrap{padding:0 28px 40px}.cards{display:flex;gap:12px;
flex-wrap:wrap;margin-top:16px}.card{background:#161e28;border:1px solid #253040;border-radius:10px;
padding:12px 16px;min-width:120px}.card b{display:block;font-size:22px}.err{color:#ff8f8f}.warn{color:#ffc46b}
.ok{color:#8ee6a8}table{border-collapse:collapse;width:100%;font-size:13px}th,td{border-bottom:1px solid #253040;
padding:8px 10px;text-align:left;vertical-align:top}th{color:#9ecbff;background:#141b24;position:sticky;top:0}
code,pre{font-family:ui-monospace,Consolas,monospace}pre{white-space:pre-wrap;background:#111820;border:1px solid
#253040;border-radius:8px;padding:10px;overflow:auto;max-height:320px}details{margin:6px 0}
summary{cursor:pointer}.pill{display:inline-block;padding:2px 8px;border-radius:999px;font-size:12px;
border:1px solid #2f3d50}.sev-error{border-color:#ff8f8f;color:#ff8f8f}.sev-warning{border-color:#ffc46b;
color:#ffc46b}.sev-info{border-color:#8ab4f8;color:#8ab4f8}.tag{display:inline-block;margin:2px 4px 2px 0;
padding:1px 6px;border-radius:6px;background:#1d2733;font-size:12px}
"""


def render_panel_html(report: dict[str, Any], lang: str = "en", *, title: str = "HW-Audit") -> str:
    code = normalize_lang(lang)
    summary = report.get("summary") or {}
    project = report.get("project") or {}
    source = report.get("source") or {}
    rows: list[str] = []
    for finding in report.get("findings") or []:
        evidence = finding.get("evidence") or {}
        evidence_text = json.dumps(evidence, ensure_ascii=False, indent=2)
        options = ", ".join(_text(option.get("label"), code) for option in finding.get("repair_options") or [])
        rows.append(
            "<tr>"
            f"<td><span class='pill sev-{html.escape(str(finding.get('severity')))}'>"
            f"{_text(finding.get('severity'), code)}</span></td>"
            f"<td><code>{html.escape(str(finding.get('rule')))}</code><br><span class='muted'>"
            f"{html.escape(str(finding.get('id')))}</span></td>"
            f"<td>{_text(finding.get('title'), code)}<details><summary>{_text('evidence', code)}</summary>"
            f"<pre>{html.escape(evidence_text)}</pre></details>"
            f"{('<div class=muted>' + options + '</div>') if options else ''}</td>"
            "</tr>")
    layers = "".join(
        f"<li><b>{html.escape(str(layer.get('id')))}</b>: {_text(layer.get('status'), code)} "
        f"({html.escape(str(layer.get('checked', 0)))}) {_text(layer.get('message'), code)}</li>"
        for layer in report.get("layers") or [])
    warnings = "".join(f"<li>{_text(warning.get('message'), code)}</li>" for warning in report.get("warnings") or [])
    fallback = source.get("fallback_reason")
    fallback_html = f"<p class='warn'>{_text('report.fallback', code)}: {_text(fallback, code)}</p>" if fallback else ""
    return f"""<!DOCTYPE html>
<html lang="{code}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title><style>{_CSS}</style></head><body>
<header><h1>{html.escape(title)}</h1>
<div class="muted">{_text(project.get('name') or '-', code)} · {html.escape(str(project.get('path') or '-'))}
· {_text('report.source', code)}: {html.escape(str(source.get('requested')))} → {html.escape(str(source.get('used')))}</div>
<div class="cards">
<div class="card"><span class="muted">error</span><b class="err">{summary.get('errors', 0)}</b></div>
<div class="card"><span class="muted">warning</span><b class="warn">{summary.get('warnings', 0)}</b></div>
<div class="card"><span class="muted">info</span><b>{summary.get('infos', 0)}</b></div>
<div class="card"><span class="muted">total</span><b>{summary.get('findings', 0)}</b></div>
</div>{fallback_html}</header>
<div class="wrap"><h2>{_text('report.layers', code)}</h2><ul>{layers or '<li>-</li>'}</ul>
{'<h2>Warnings</h2><ul>' + warnings + '</ul>' if warnings else ''}
<h2>{_text('report.title', code)}</h2>
<table><thead><tr><th>{_text('severity.error', code)}</th><th>Rule / ID</th><th>{_text('evidenceHeading', code)}</th></tr></thead>
<tbody>{''.join(rows) or '<tr><td colspan=3>' + _text('report.no_findings', code) + '</td></tr>'}</tbody></table>
<p class="muted" style="margin-top:24px">Generated by hw-audit · {time.strftime('%Y-%m-%d %H:%M:%S')}</p>
</div></body></html>"""


def write_panel(report: dict[str, Any], out: str | Path, lang: str = "en", *, open_browser: bool = False) -> dict[str, Any]:
    path = Path(out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_panel_html(report, lang), encoding="utf-8")
    url = path.resolve().as_uri()
    if open_browser:
        webbrowser.open(url)
    return {"ok": True, "mode": "local", "path": str(path), "url": url, "opened": bool(open_browser),
            "message": tr("panel.written", path=path.name)}


def open_eda_panel(client: BridgeClient, endpoint: BridgeEndpoint | None = None, *, html_name: str,
                   width: int = 1180, height: int = 760, title: str = "HW-Audit",
                   panel_id: str | None = None) -> dict[str, Any]:
    """Open an extension-served HTML file. The caller is responsible for that file existing in the extension."""
    if not html_name:
        raise ActionError("panel.no_html_name")
    probe = common.probe(client, endpoint)
    checks = probe.get("checks") or {}
    if not checks.get("sys_IFrame.openIFrame"):
        raise ActionError("action.unsupported", methods="sys_IFrame.openIFrame")
    if not html_name.startswith("/"):
        html_name = "/" + html_name
    iframe_id = panel_id or f"hw-audit-{int(time.time())}"
    existed = False
    if checks.get("sys_IFrame.isIFrameAlreadyExist"):
        reply = common.execute(client, IFRAME_EXISTS % {"id": json.dumps(iframe_id)}, endpoint, timeout=30)
        existed = bool(reply.get("exists"))
    if existed:
        return {"ok": True, "mode": "eda", "panelId": iframe_id, "existed": True,
                "message": tr("panel.iframe_existing", id=iframe_id)}
    reply = common.execute(client, OPEN_IFRAME % {
        "file": json.dumps(html_name), "width": int(width), "height": int(height),
        "id": json.dumps(iframe_id), "props": json.dumps({"title": title}, ensure_ascii=False),
    }, endpoint, write=True, timeout=60)
    verified: bool | None = None
    if checks.get("sys_IFrame.isIFrameAlreadyExist"):
        after = common.execute(client, IFRAME_EXISTS % {"id": json.dumps(iframe_id)}, endpoint, timeout=30)
        verified = bool(after.get("exists"))
    return {"ok": bool(reply.get("opened")) and verified is not False, "mode": "eda", "panelId": iframe_id,
            "html": html_name, "existed": False, "verified": verified,
            "message": tr("panel.iframe_opened", id=iframe_id) if reply.get("opened")
            else tr("panel.iframe_failed", id=iframe_id)}
