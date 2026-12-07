"""Terminal shell and dashboard: the IDE surface collapsed into one CLI process.

Every capability the old web workbench exposed is reachable from here: file browsing, a small line editor, audits,
finding triage, repair, LED/design generation, knowledge search, troubleshooting, model configuration, the agent chat
and a raw command console.  The shell never hides write confirmations; it calls the same CLI services.
"""

from __future__ import annotations

import json
import os
import shlex
import sys
from pathlib import Path
from typing import Any

from . import ui
from .audit.report import report_dir_for
from .audit.service import run_loaded_audit
from .bridge.gateway import BridgeClient
from .checkall import run_check
from .errors import HwAuditError
from .fixall import run as run_fixall
from .graph import build_graph
from .i18n import localize, normalize_lang, t
from .modelconfig import describe_active, status_rows
from .workspace import detect_project


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _latest_report(workspace: Path, project: Path | None = None) -> dict[str, Any]:
    candidates: list[Path] = []
    if project:
        candidates.append(report_dir_for(project) / "latest.json")
    candidates.append(workspace / ".hw-audit" / "reports" / "latest.json")
    for path in candidates:
        data = _read_json(path)
        if data:
            return data
    return {}


def _human_size(value: int) -> str:
    size = float(value)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{value} B"


class Shell:
    def __init__(self, workspace: str | Path = ".", *, lang: str = "auto", project: str | None = None,
                 bom: str | None = None, source: str = "auto") -> None:
        self.workspace = Path(workspace).expanduser().resolve()
        self.lang = normalize_lang(lang)
        self.project = Path(project).expanduser().resolve() if project else detect_project(self.workspace)
        self.bom = bom
        self.source = source
        self.report: dict[str, Any] = _latest_report(self.workspace, self.project)
        self.history: list[str] = []
        self._install_readline()

    # -----------------------------------------------------------------------------------------------------------
    # navigation
    # -----------------------------------------------------------------------------------------------------------
    def _install_readline(self) -> None:
        try:
            import readline  # noqa: F401
        except Exception:  # noqa: BLE001 - optional on Windows
            pass

    def prompt(self) -> str:
        project = self.project.name if self.project else "no-project"
        color = "ok" if self.project else "warn"
        return (ui.style("hw-audit", "accent", bold=True) + ui.style(" › ", "muted") +
                ui.style(project, color) + ui.style(" ", "muted"))

    def status_box(self) -> str:
        bridge = "unknown"
        try:
            status = BridgeClient(timeout=2.0).status()
            bridge = "connected" if status.get("available") else "offline"
        except Exception:  # noqa: BLE001
            bridge = "offline"
        model = describe_active(self.workspace)
        b = ui.badge("LIVE", "ok") if bridge == "connected" else ui.badge("FILE", "muted")
        m = ui.badge(str(model.get("active") or "NO-AI"), "ok" if model.get("configured") else "warn")
        summary = (self.report.get("summary") if self.report else None) or {}
        counts = (f"errors={summary.get('errors', 0)} warnings={summary.get('warnings', 0)}"
                  if summary else "no audit yet")
        return (ui.kv("workspace", str(self.workspace), key_width=10) + "\n" +
                ui.kv("project", str(self.project) if self.project else "none detected", key_width=10) + "\n" +
                ui.kv("bridge/model", f"{b} {m}", key_width=10) + "\n" +
                ui.kv("last audit", counts, key_width=10))

    def banner(self) -> None:
        print()
        print(ui.banner(subtitle="一个 CLI 里的硬件工程工作台 · no IDE required"))
        print()
        print(ui.box("Session", self.status_box().splitlines(), color="accent2"))
        print(ui.style("  /help 列出命令 · 直接把工程文件夹拖进终端即可打开 · /quit 退出", "muted"))
        print()

    # -----------------------------------------------------------------------------------------------------------
    # rendering
    # -----------------------------------------------------------------------------------------------------------
    def render_report(self, report: dict[str, Any]) -> None:
        summary = report.get("summary") or {}
        print()
        print(ui.section(f"Audit · {report.get('mode', '?')} · source={report.get('source', {}).get('used', '?')}"))
        print(ui.table(
            ["SEVERITY", "RULE", "LOCATION", "MESSAGE"],
            [[finding.get("severity", ""), finding.get("rule", ""),
              self._finding_location(finding), localize(finding.get("title"), self.lang)]
             for finding in (report.get("findings") or [])[:40]],
            aligns=["left", "left", "left", "left"], styles=[None, "info", "muted", None]))
        print()
        print(ui.kv("errors", summary.get("errors", 0), key_width=10) +
              "  " + ui.kv("warnings", summary.get("warnings", 0), key_width=10) +
              "  " + ui.kv("infos", summary.get("infos", 0), key_width=10))
        if not report.get("findings"):
            print(ui.ok("no findings — project is consistent with the configured checks"))

    def render_findings(self, report: dict[str, Any]) -> None:
        findings = report.get("findings") or []
        print()
        print(ui.section("Findings"))
        if not findings:
            print(ui.ok("none; run /audit first or the project has no findings"))
            return
        rows = []
        for finding in findings:
            ev = finding.get("evidence") or {}
            rows.append([finding.get("severity", ""), finding.get("rule", ""),
                         self._finding_location(finding), ui.truncate(finding.get("id", ""), 22),
                         localize(finding.get("title"), self.lang)])
        print(ui.table(["SEV", "RULE", "LOCATION", "ID", "TITLE"], rows,
                       aligns=["left", "left", "left", "left", "left"],
                       styles=[None, "info", "muted", "muted", None]))
        print(ui.hint("use /repair <id> [--confirm] or /fix --confirm"))

    @staticmethod
    def _finding_location(finding: dict[str, Any]) -> str:
        ev = finding.get("evidence") or {}
        parts = []
        if ev.get("designator"):
            parts.append(str(ev["designator"]))
        if ev.get("pin"):
            parts.append(f"pin {ev['pin']}")
        if ev.get("field"):
            parts.append(str(ev["field"]))
        if ev.get("net"):
            parts.append(str(ev["net"]))
        return " ".join(parts) or "-"

    # -----------------------------------------------------------------------------------------------------------
    # commands
    # -----------------------------------------------------------------------------------------------------------
    def help(self) -> None:
        print()
        print(ui.box("Commands", [
            "/open <path>        open a dropped .eprj3 folder / .epro2 file",
            "/files [path]       browse workspace files; /files select|create|upload|scan",
            "/docs [query]       JLC documentation stats/library/search",
            "/cat <file>         read a text file with line numbers",
            "/edit <file>        line editor (replace/insert/delete/save)",
            "/audit [scan|crosscheck]  run the read-only audit",
            "/check              run every task (environment/model/bridge/project/audit/circuit)",
            "/findings           list findings from the last report",
            "/fix [--confirm]    plan/apply all safe automatic repairs",
            "/repair <id>        repair one finding (dry-run unless --confirm)",
            "/led <request>      generate an LED circuit project (e.g. 5V 红色 10mA)",
            "/design <request>   block-level hardware plan",
            "/graph              terminal net/footprint graph",
            "/knowledge <query>  search the local component + handbook index",
            "/troubleshoot       ranked findings with engineering guidance",
            "/chat <message>     guarded agent router (read tools automatic)",
            "/model [list|setup|test|use]  AI model framework configuration",
            "/bridge             Run API Gateway status",
            "/doctor             environment health",
            "/netlist            export the schematic netlist to JSON",
            "/bom [path]         write a BOM CSV from the project",
            "/run <args>         raw hw-audit command (same safety rules)",
            "/clear  /quit       clear screen / leave",
        ], color="accent2", max_width=min(ui.term_width(), 110)))
        print(ui.hint("drop a project path directly: C:\\work\\MyBoard  or  ./MyBoard.epro2"))

    def cmd_open(self, value: str) -> None:
        raw = value.strip().strip('"').strip("'")
        if not raw:
            print(ui.warn("usage: /open <project folder or .eprj3/.epro2 file>"))
            return
        path = Path(raw).expanduser()
        if not path.is_absolute():
            path = (self.workspace / path).resolve()
        if not path.exists():
            print(ui.error(f"path not found: {path}"))
            return
        if path.is_file() and path.suffix.lower() in (".eprj3", ".epro2"):
            self.project = path.parent if path.suffix.lower() == ".eprj3" else path
        else:
            found = detect_project(path)
            if found is None:
                print(ui.error(f"no .eprj3/.epro2 project in {path}"))
                return
            self.project = found
        self.report = _latest_report(self.workspace, self.project)
        print(ui.ok(f"project = {self.project}"))
        if self.project and self.project.is_dir():
            bom = self.project / "bom.csv"
            if bom.is_file():
                self.bom = str(bom)
                print(ui.kv("bom", str(bom), key_width=8))
        print(ui.hint("run /audit or /check"))

    def cmd_files(self, value: str) -> None:
        from .files import choose_folder, create_project, scan_folder, upload_resources

        parts = shlex.split(value.strip()) if value.strip() else []
        action = parts[0].lower() if parts and parts[0].lower() in ("create", "upload", "scan", "select") else ""
        if action:
            target = parts[1] if len(parts) > 1 else ""
            try:
                if action == "select":
                    chosen = choose_folder(target or self.workspace)
                    print(ui.ok(f"selected: {chosen}") if chosen else ui.warn("no folder selected"))
                    return
                if action == "create":
                    result = create_project(target or self.workspace, name=parts[2] if len(parts) > 2 else None)
                elif action == "upload":
                    result = upload_resources(target or self.workspace, workspace=self.workspace)
                else:
                    result = scan_folder(target or self.workspace)
                print(json.dumps(result, ensure_ascii=False, indent=2))
            except Exception as exc:  # noqa: BLE001
                print(ui.error(str(exc)))
            return
        target = (self.workspace / value.strip()).resolve() if value.strip() else self.workspace
        if not target.is_dir():
            print(ui.error(f"not a directory: {target}"))
            return
        entries = sorted(target.iterdir(), key=lambda item: (item.is_file(), item.name.lower()))
        print()
        print(ui.section(f"Files · {target}"))
        for entry in entries[:200]:
            icon = "▸" if entry.is_dir() else "·"
            size = "" if entry.is_dir() else _human_size(entry.stat().st_size)
            print(f"  {ui.style(icon, 'accent')} {ui.pad(entry.name, 40)} {ui.style(size, 'muted')}")
        print(ui.hint("/files create <folder> · /files upload <folder> · /files select · /files scan <folder>"))

    def cmd_free(self, value: str = "") -> None:
        from .modelconfig import model_catalog

        items = model_catalog(free_only=True)
        print(ui.section(f"Free-tier models · {len(items)}"))
        for item in items:
            print(f"  {ui.pad(item['provider'], 12)} {ui.pad(item['model'], 38)} {item['note']}")
        print(ui.hint("Free tiers still require the provider's API key; Ollama is local."))

    def cmd_codeagents(self, value: str = "") -> None:
        from .agents import load

        agents = load(self.workspace)["agents"]
        print(ui.section(f"Code agents · {len(agents)}"))
        for name, spec in agents.items():
            print(f"  {ui.pad(name, 18)} {'enabled' if spec.get('enabled') else 'available':<10} "
                  f"{' '.join(spec.get('command') or [])}")
        print(ui.hint("bind: hardwareengineer agents bind <name> --command <cli>"))

    def cmd_docs(self, value: str) -> None:
        from .jlc import docs_stats, search_docs

        parts = value.strip().split(maxsplit=1)
        action = parts[0].lower() if parts else "stats"
        query = parts[1] if len(parts) > 1 else ""
        if action in ("stats", "status"):
            stats = docs_stats(self.workspace)
            print(ui.section("JLC documentation"))
            print(ui.kv("API types", stats["api_types"], key_width=12))
            print(ui.kv("format types", stats["format_types"], key_width=12))
            print(ui.kv("API details", stats["api_details_cached"], key_width=12))
            print(ui.kv("format details", stats["format_details_cached"], key_width=12))
        else:
            result = search_docs(query or "device", self.workspace, limit=20,
                                 library_only=action in ("library", "device"))
            print(ui.section(f"Docs · {result['query']}"))
            for item in result["results"]:
                print(f"  {ui.style(item['kind'], 'muted'):<8} {ui.pad(item['name'], 38)} {item.get('comment') or ''}")

    def cmd_cat(self, value: str) -> None:
        target = (self.workspace / value.strip()).resolve()
        if not target.is_file():
            print(ui.error(f"not a file: {target}"))
            return
        try:
            text = target.read_text(encoding="utf-8-sig", errors="replace")
        except OSError as exc:
            print(ui.error(str(exc)))
            return
        for index, line in enumerate(text.splitlines()[:400], start=1):
            print(f"{ui.style(f'{index:>4}', 'muted')}  {line}")

    def cmd_edit(self, value: str) -> None:
        target = (self.workspace / value.strip()).resolve()
        if not target.is_file():
            print(ui.error(f"not a file: {target}"))
            return
        lines = target.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        print(ui.section(f"Editor · {target} · {len(lines)} lines"))
        for index, line in enumerate(lines, start=1):
            print(f"{ui.style(f'{index:>4}', 'muted')}  {line}")
        print(ui.hint("replace N text | insert N text | delete N | append text | save | quit"))
        while True:
            try:
                raw = input(ui.style("edit› ", "accent")).strip()
            except (EOFError, KeyboardInterrupt):
                print()
                return
            if not raw or raw == "quit":
                return
            command, _, rest = raw.partition(" ")
            command = command.lower()
            if command == "save":
                target.write_text("\n".join(lines) + "\n", encoding="utf-8")
                print(ui.ok(f"saved {target}"))
                continue
            if command == "replace":
                number_text, _, text = rest.partition(" ")
                try:
                    index = int(number_text) - 1
                    lines[index] = text
                except (ValueError, IndexError):
                    print(ui.warn("usage: replace N text"))
                continue
            if command == "insert":
                number_text, _, text = rest.partition(" ")
                try:
                    lines.insert(max(0, int(number_text) - 1), text)
                except ValueError:
                    print(ui.warn("usage: insert N text"))
                continue
            if command == "delete":
                try:
                    lines.pop(int(rest) - 1)
                except (ValueError, IndexError):
                    print(ui.warn("usage: delete N"))
                continue
            if command == "append":
                lines.append(rest)
                continue
            print(ui.warn("unknown editor command"))

    def cmd_audit(self, value: str) -> None:
        mode = "crosscheck" if value.strip().lower() not in ("scan", "crosscheck") else value.strip().lower()
        if self.project is None:
            print(ui.error("no project; /open <path> first"))
            return
        try:
            report, _loaded = run_loaded_audit(mode=mode, project=str(self.project), bom=self.bom,
                                               source=self.source, bridge=BridgeClient(), llm=None, lang=self.lang)
        except HwAuditError as exc:
            print(ui.error(exc.message.get(self.lang) if isinstance(exc.message, dict) else str(exc)))
            return
        self.report = report
        try:
            from .audit.report import persist_report, report_dir_for

            persist_report(report, report_dir_for(self.project))
        except OSError:
            pass
        self.render_report(report)

    def cmd_check(self) -> None:
        if self.project is None:
            print(ui.warn("no project; checking environment only"))
        print()
        print(ui.section("check-all"))
        payload = run_check(self.workspace, project=str(self.project) if self.project else None,
                            bom=self.bom, source=self.source, lang=self.lang)
        for task in payload["tasks"]:
            print(ui.task_row(task["title"][self.lang], task["status"], task["detail"]))
        print()
        print(ui.kv("overall", payload["overall"], key_width=10) +
              "  " + ui.kv("findings", len(payload.get("findings") or []), key_width=10))
        if payload.get("report"):
            self.report = payload["report"]
            try:
                from .audit.report import persist_report, report_dir_for

                persist_report(self.report, report_dir_for(self.project))
            except OSError:
                pass
        for step in payload.get("next") or []:
            print(ui.hint(step.get(self.lang) or step.get("en")))

    def cmd_findings(self) -> None:
        if not self.report:
            print(ui.warn("no report; run /audit or /check"))
            return
        self.render_findings(self.report)

    def cmd_fix(self, value: str) -> None:
        if self.project is None:
            print(ui.error("no project; /open <path> first"))
            return
        confirm = "--confirm" in value.split()
        payload = run_fixall(self.project, self.bom, source="file" if not confirm else self.source,
                             confirm=confirm)
        from .fixall import render_plan
        print()
        print(ui.section("fix-all · " + ("WRITE" if confirm else "dry-run")))
        print(render_plan(payload, self.lang))
        if confirm and not payload.get("ok"):
            print(ui.error("batch failed and was rolled back; inspect the result above"))

    def cmd_repair(self, value: str) -> None:
        if not value.strip():
            print(ui.warn("usage: /repair <finding-id> [--confirm]"))
            return
        args = ["repair", *([str(self.project)] if self.project else []), "--finding", value.split()[0],
                "--source", self.source]
        if "--confirm" in value.split():
            args.append("--confirm")
        if self.bom:
            args += ["--bom", str(self.bom)]
        self.run_cli(args)

    def cmd_led(self, value: str) -> None:
        text = value.strip()
        if not text:
            text = "5V 红色 LED 10mA 1个"
            print(ui.hint(f"no request; example: {text}"))
        target = self.workspace / "projects"
        self.run_cli(["led", text, "--out", str(target), "--check"])

    def cmd_design(self, value: str) -> None:
        if not value.strip():
            print(ui.warn("usage: /design <one sentence requirement>"))
            return
        self.run_cli(["design", value, "--workspace", str(self.workspace)])

    def cmd_graph(self) -> None:
        if self.project is None:
            print(ui.error("no project; /open <path> first"))
            return
        try:
            loaded = run_loaded_audit(mode="crosscheck", project=str(self.project), bom=self.bom,
                                      source=self.source, bridge=BridgeClient(), lang=self.lang)[1]
            graph = build_graph(loaded.snapshot)
        except HwAuditError as exc:
            print(ui.error(str(exc)))
            return
        nodes = graph.get("nodes") or []
        edges = graph.get("edges") or []
        print()
        print(ui.section(f"Graph · {len(nodes)} nodes · {len(edges)} edges"))
        for edge in edges[:80]:
            print(f"  {ui.style(str(edge.get('from', '?')), 'info')} "
                  f"{ui.style('──', 'muted')} {ui.style(str(edge.get('to', '?')), 'accent')} "
                  f"{ui.style(str(edge.get('net') or edge.get('pin') or edge.get('kind') or ''), 'muted')}")

    def cmd_knowledge(self, value: str) -> None:
        query = value.strip() or "decoupling"
        from .knowledge.db import connect, search_components, search_knowledge, stats
        from .knowledge.importers import seed_knowledge

        conn = connect(workspace=self.workspace)
        try:
            if not stats(conn)["documents"]:
                seed_knowledge(conn)
            components = search_components(conn, query, limit=8)
            knowledge = search_knowledge(conn, query, limit=8)
        finally:
            conn.close()
        print()
        print(ui.section(f"Knowledge · {query}"))
        for item in components:
            print(f"  {ui.style(item.get('lcsc') or '-', 'info'):<12} "
                  f"{ui.pad(item.get('mpn') or '-', 28)} {item.get('package') or '-':<12} "
                  f"{ui.style(item.get('source') or '', 'muted')}")
        for item in knowledge:
            print(f"  {ui.style(item.get('title') or '-', 'accent')} / {item.get('heading') or ''}")
            print(f"     {ui.style(ui.truncate(item.get('snippet') or '', 120), 'muted')}")

    def cmd_troubleshoot(self) -> None:
        args = ["troubleshoot", *([str(self.project)] if self.project else []), "--source", self.source]
        if self.bom:
            args += ["--bom", str(self.bom)]
        self.run_cli(args)

    def cmd_chat(self, value: str) -> None:
        if not value.strip():
            print(ui.warn("usage: /chat <message>"))
            return
        self.run_cli(["chat", value, "--workspace", str(self.workspace)])

    def cmd_model(self, value: str) -> None:
        self.run_cli(["model", *(shlex.split(value) if value.strip() else ["list"])])

    def cmd_bridge(self) -> None:
        self.run_cli(["bridge", "status"])

    def cmd_doctor(self) -> None:
        self.run_cli(["doctor"])

    def cmd_netlist(self) -> None:
        if self.project is None:
            print(ui.error("no project; /open <path> first"))
            return
        self.run_cli(["netlist", str(self.project), "--out", str(self.workspace / "netlist.json")])

    def cmd_bom(self, value: str) -> None:
        if self.project is None:
            print(ui.error("no project; /open <path> first"))
            return
        out = value.strip() or str(self.workspace / "bom-export.csv")
        self.run_cli(["bom", str(self.project), "--out", out])

    def run_cli(self, args: list[str]) -> int:
        from .cli import main

        try:
            code = int(main(args))
        except SystemExit as exc:  # argparse
            code = int(exc.code or 0)
        if code:
            print(ui.style(f"  exit code {code}", "err"))
        return code

    # -----------------------------------------------------------------------------------------------------------
    # loop
    # -----------------------------------------------------------------------------------------------------------
    def dispatch(self, line: str) -> bool:
        """Return False to exit."""
        text = line.strip()
        if not text:
            return True
        if text.strip().lower() in ("free", "/free"):
            self.cmd_free("")
            return True
        if not text.startswith("/"):
            # A dragged path is the most useful default action.
            candidate = Path(text.strip('"').strip("'")).expanduser()
            if candidate.exists():
                self.cmd_open(text)
                return True
            print(ui.warn("unknown input; start with / or drag a project path. /help for commands"))
            return True
        command, _, rest = text.partition(" ")
        command = command.lower()
        if command in ("/quit", "/exit", "quit", "exit"):
            return False
        if command in ("/help", "?", "/?"):
            self.help()
        elif command == "/open":
            self.cmd_open(rest)
        elif command == "/files":
            self.cmd_files(rest)
        elif command == "/free":
            self.cmd_free(rest)
        elif command == "/docs":
            self.cmd_docs(rest)
        elif command == "/cat":
            self.cmd_cat(rest)
        elif command == "/edit":
            self.cmd_edit(rest)
        elif command == "/audit":
            self.cmd_audit(rest)
        elif command == "/check":
            self.cmd_check()
        elif command == "/findings":
            self.cmd_findings()
        elif command == "/fix":
            self.cmd_fix(rest)
        elif command == "/repair":
            self.cmd_repair(rest)
        elif command in ("/led", "/make"):
            self.cmd_led(rest)
        elif command == "/design":
            self.cmd_design(rest)
        elif command == "/graph":
            self.cmd_graph()
        elif command == "/knowledge":
            self.cmd_knowledge(rest)
        elif command in ("/troubleshoot", "/debug"):
            self.cmd_troubleshoot()
        elif command == "/chat":
            self.cmd_chat(rest)
        elif command in ("/model", "/models"):
            self.cmd_model(rest)
        elif command == "/bridge":
            self.cmd_bridge()
        elif command == "/doctor":
            self.cmd_doctor()
        elif command == "/netlist":
            self.cmd_netlist()
        elif command == "/bom":
            self.cmd_bom(rest)
        elif command == "/run":
            if not rest.strip():
                print(ui.warn("usage: /run <hw-audit command>"))
            else:
                self.run_cli(shlex.split(rest))
        elif command == "/clear":
            print("\x1b[2J\x1b[H", end="")
            self.banner()
        else:
            print(ui.warn(f"unknown command {command}; /help"))
        return True

    def run(self) -> int:
        self.banner()
        while True:
            try:
                line = input(self.prompt())
            except (EOFError, KeyboardInterrupt):
                print()
                print(ui.style("bye.", "muted"))
                return 0
            if line.strip():
                self.history.append(line)
            try:
                if not self.dispatch(line):
                    return 0
            except KeyboardInterrupt:
                print()
            except Exception as exc:  # noqa: BLE001 - a shell stays alive
                print(ui.error(f"{type(exc).__name__}: {exc}"))


# ---------------------------------------------------------------------------------------------------------------
# dashboard
# ---------------------------------------------------------------------------------------------------------------
def _getch() -> str:
    if os.name == "nt":
        import msvcrt

        char = msvcrt.getwch()
        if char in ("\x00", "\xe0"):
            msvcrt.getwch()
            return ""
        return char
    import termios
    import tty

    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        return sys.stdin.read(1)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def dashboard(workspace: str | Path = ".", *, lang: str = "auto", interactive: bool | None = None) -> int:
    root = Path(workspace).expanduser().resolve()
    lang_code = normalize_lang(lang)
    project = detect_project(root)
    report = _latest_report(root, project)
    model = describe_active(root)
    bridge = "offline"
    try:
        bridge = "connected" if BridgeClient(timeout=2.0).status().get("available") else "offline"
    except Exception:  # noqa: BLE001
        bridge = "offline"
    tab = 0
    tabs = ["Overview", "Findings", "Files", "Models", "Help"]
    check_state: dict[str, Any] = {"payload": None}

    def overview_lines() -> list[str]:
        summary = (report.get("summary") if report else None) or {}
        lines = [
            ui.kv("project", str(project) if project else "none detected — drag one in", key_width=12),
            ui.kv("bridge", bridge, key_width=12),
            ui.kv("model", f"{model.get('active') or '-'} / {model.get('model') or 'not configured'}", key_width=12),
            ui.kv("last audit", (f"{summary.get('errors', 0)} errors · {summary.get('warnings', 0)} warnings"
                                  if summary else "not run yet"), key_width=12),
            "",
            ui.section("Quick actions"),
            "  [r] run check-all      [f] fix plan        [l] LED circuit",
            "  [a] run crosscheck     [o] open path       [m] model setup",
            "  [q] quit               [1-5] switch tab",
        ]
        if check_state["payload"] is None:
            check_state["payload"] = run_check(root, project=str(project) if project else None, lang=lang_code)
        tasks = check_state["payload"]
        lines.append("")
        for task in tasks["tasks"][:8]:
            lines.append(ui.task_row(task["title"][lang_code], task["status"], task["detail"]))
        return lines

    def findings_lines() -> list[str]:
        findings = (report.get("findings") or []) if report else []
        if not findings:
            return ["no findings in the latest report — press [a] to run a crosscheck"]
        rows = []
        for finding in findings[:18]:
            ev = finding.get("evidence") or {}
            rows.append([finding.get("severity", ""), finding.get("rule", ""),
                         str(ev.get("designator") or ev.get("net") or "-"), finding.get("id", "")])
        return ui.table(["SEV", "RULE", "TARGET", "ID"], rows).splitlines()

    def files_lines() -> list[str]:
        lines = []
        for entry in sorted(root.iterdir(), key=lambda item: (item.is_file(), item.name.lower()))[:22]:
            lines.append(f"  {'▸' if entry.is_dir() else '·'} {entry.name:<42} "
                         f"{'' if entry.is_dir() else _human_size(entry.stat().st_size)}")
        return lines or ["(empty workspace)"]

    def model_lines() -> list[str]:
        rows = status_rows(root)
        rendered = ui.table(["", "PROVIDER", "MODEL", "KEY", "SOURCE"],
                            [["●" if row["active"] else "", row["id"], row["model"] or "-",
                              "set" if row["keyConfigured"] else "-", row["source"]] for row in rows])
        return rendered.splitlines() + ["", "press [m] to run the setup wizard"]

    def help_lines() -> list[str]:
        return [
            "/open /files /cat /edit /audit /check /findings /fix /repair",
            "/led /design /graph /knowledge /troubleshoot /chat /model /bridge /doctor",
            "Drag a project path into the terminal or run `hw-audit shell` for the full REPL.",
            "All writes are dry-run until --confirm; failed batches roll back.",
        ]

    def draw() -> None:
        width = ui.term_width()
        print("\x1b[2J\x1b[H", end="")
        print(ui.banner(compact=True, subtitle="terminal workbench · no IDE required"))
        print(ui.style("  " + "  ".join(
            ui.style(f"[{index + 1}] {name}", "accent" if index == tab else "muted", bold=index == tab)
            for index, name in enumerate(tabs)), "muted"))
        print(ui.hr())
        if tab == 0:
            lines = overview_lines()
        elif tab == 1:
            lines = findings_lines()
        elif tab == 2:
            lines = files_lines()
        elif tab == 3:
            lines = model_lines()
        else:
            lines = help_lines()
        print(ui.box(tabs[tab], lines, color="accent", max_width=width))
        print(ui.style("  [1-5] tabs  [r] check  [a] audit  [f] fix  [l] LED  [m] model  [q] quit", "muted"))

    is_tty = sys.stdin.isatty() and sys.stdout.isatty() if interactive is None else interactive
    if not is_tty:
        print(ui.banner(subtitle="terminal workbench · non-interactive overview"))
        print(ui.box("Overview", overview_lines(), color="accent"))
        return 0
    shell = Shell(root, lang=lang_code)
    try:
        while True:
            draw()
            key = _getch().lower()
            if key in ("q", "\x1b"):
                print()
                return 0
            if key.isdigit() and 1 <= int(key) <= len(tabs):
                tab = int(key) - 1
            elif key == "r":
                print("\x1b[?1049l", end="")
                shell.cmd_check()
                check_state["payload"] = None
                input(ui.style("press Enter to return…", "muted"))
            elif key == "a":
                print("\x1b[?1049l", end="")
                shell.cmd_audit("crosscheck")
                report = shell.report
                input(ui.style("press Enter to return…", "muted"))
            elif key == "f":
                print("\x1b[?1049l", end="")
                shell.cmd_fix("")
                input(ui.style("press Enter to return…", "muted"))
            elif key == "l":
                print("\x1b[?1049l", end="")
                request = input(ui.style("LED request › ", "accent")).strip()
                if request:
                    shell.cmd_led(request)
                input(ui.style("press Enter to return…", "muted"))
            elif key == "m":
                print("\x1b[?1049l", end="")
                shell.cmd_model("setup")
                input(ui.style("press Enter to return…", "muted"))
            elif key == "o":
                print("\x1b[?1049l", end="")
                request = input(ui.style("project path › ", "accent")).strip()
                if request:
                    shell.cmd_open(request)
                input(ui.style("press Enter to return…", "muted"))
    except (EOFError, KeyboardInterrupt):
        print()
        return 0
    finally:
        print("\x1b[?1049l", end="")


__all__ = ["Shell", "dashboard"]

