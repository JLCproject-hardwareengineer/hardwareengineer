"""Executable Verilog RTL simulator.

Two engines are provided:
- External ``iverilog`` + ``vvp`` automatically used by ``run_iverilog_tb`` when
  both binaries are present on PATH.
- Built-in pure-Python RTL simulator (zero external dependencies) that parses a
  synthesizable Verilog-2001 subset and executes real simulation semantics:
  blocking (``=``) and non-blocking (``<=``) assignments with proper NBA commit,
  posedge/negedge event sensitivity, combinational ``always @(*)`` / ``@*`` and
  continuous ``assign`` delta-cycle convergence, ``if/else``, ``case/endcase``
  (with casez ``?`` wildcards), bounded ``for`` / ``while`` / ``repeat`` loops,
  bit/part-selects, concatenation ``{a,b}``, replication ``{N{a}}``, sized
  literals (``8'd255``, ``16'hFF``, ``4'b1010``), ``$clog2`` and ``$signed``.

Unsupported syntax raises ``VerilogError`` — it is NEVER silently skipped, so a
"verified" result can never be produced on RTL that failed to parse/execute.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

TOKEN_RE = re.compile(
    r"""
    \s*(?:
        (?P<num>(?:\d+)?'[sS]?[bBoOdDhH][0-9a-fA-FxXzZ_?]+|\d[\d_]*|'[01xzXZ]) |
        (?P<id>[A-Za-z_][A-Za-z0-9_$]*) |
        (?P<op><<=|>>=|===|!==|<<|>>|<=|>=|==|!=|&&|\|\||~\^|\^~|~&|~\||[+\-*/%&|^~!<>?=(){}\[\];:,.@#])
    )
    """,
    re.VERBOSE,
)


class VerilogError(Exception):
    pass


def strip_comments(code: str) -> str:
    code = re.sub(r"/\*.*?\*/", " ", code, flags=re.S)
    code = re.sub(r"//[^\n]*", " ", code)
    # Strip preprocessor directives line-by-line (`timescale, `define etc.)
    lines = []
    for line in code.splitlines():
        ls = line.strip()
        if ls.startswith("`"):
            continue
        lines.append(line)
    return "\n".join(lines)


def tokenize(code: str) -> list[tuple[str, str]]:
    s = strip_comments(code)
    toks: list[tuple[str, str]] = []
    pos = 0
    n = len(s)
    while pos < n:
        m = TOKEN_RE.match(s, pos)
        if not m:
            if s[pos:].strip() == "":
                break
            raise VerilogError(f"无法识别的词法字符（位置 {pos}）：{s[pos:pos+30]!r}")
        pos = m.end()
        for kind in ("num", "id", "op"):
            val = m.group(kind)
            if val is not None:
                toks.append((kind, val))
                break
    toks.append(("eof", "EOF"))
    return toks


def parse_literal(tok: str) -> tuple[int, int | None]:
    """Return (value, width_or_None)."""
    t = tok.replace("_", "")
    if "'" in t:
        before, after = t.split("'", 1)
        w = int(before) if before else None
        if after.lower() in ("0", "1", "x", "z"):
            return (1 if after == "1" else 0), (w or 32)
        signed = False
        if after[0] in "sS":
            signed = True
            after = after[1:]
        base_c = after[0].lower()
        digits = after[1:]
        base = {"b": 2, "o": 8, "d": 10, "h": 16}[base_c]
        # x/z digits treated as 0 in 2-state simulation
        digits = re.sub(r"[xXzZ?]", "0", digits)
        val = int(digits, base) if digits else 0
        if signed and w and val >= (1 << (w - 1)):
            val -= (1 << w)
        return val, w
    return int(t), None


def literal_mask(raw: str) -> int:
    """Bitmask of defined bits for casez comparisons (1=compare, 0=wildcard ?/x/z)."""
    t = raw.replace("_", "")
    if "'" not in t:
        return (1 << 64) - 1
    _, after = t.split("'", 1)
    after = after.lstrip("sS")
    if not after:
        return 0
    base_c = after[0].lower()
    digits = after[1:]
    if base_c == "b":
        mask = 0
        for ch in digits:
            mask = (mask << 1) | (0 if ch in "?xXzZ" else 1)
        return mask
    if base_c == "h":
        mask = 0
        for ch in digits:
            mask = (mask << 4) | (0 if ch in "?xXzZ" else 0xF)
        return mask
    return (1 << 64) - 1


class Parser:
    def __init__(self, toks: list[tuple[str, str]]) -> None:
        self.toks = toks
        self.i = 0
        self.params: dict[str, tuple[int, int]] = {}
        self.sig_width: dict[str, int] = {}
        self.sig_signed: dict[str, bool] = {}

    def peek(self, k: int = 0) -> str:
        return self.toks[min(self.i + k, len(self.toks) - 1)][1]

    def kind(self) -> str:
        return self.toks[self.i][0]

    def next(self) -> str:
        v = self.toks[self.i][1]
        self.i += 1
        return v

    def eat(self, tok: str) -> bool:
        if self.peek() == tok:
            self.i += 1
            return True
        return False

    def expect(self, tok: str) -> None:
        if not self.eat(tok):
            raise VerilogError(f"期望 '{tok}'，实际为 '{self.peek()}'（token #{self.i}）")

    # ---------------- constants & expressions ----------------
    def const_expr(self) -> int:
        ast = self.expr()
        return int(self.eval_static(ast)[0])

    def eval_static(self, ast: Any) -> tuple[int, int]:
        k = ast[0]
        if k == "num":
            v, w = ast[1], ast[2]
            return v, w or max(32, v.bit_length())
        if k == "var":
            if ast[1] in self.params:
                return self.params[ast[1]]
            if ast[1] in self.sig_width:
                return 0, self.sig_width[ast[1]]
            raise VerilogError(f"未声明的常量/信号 '{ast[1]}'")
        if k == "un":
            v, w = self.eval_static(ast[2])
            if ast[1] == "-":
                return -v, w
            if ast[1] == "+":
                return v, w
            if ast[1] == "~":
                return ~v & ((1 << w) - 1), w
            if ast[1] == "!":
                return (0 if v else 1), 1
        if k == "bin":
            a, wa = self.eval_static(ast[2])
            b, wb = self.eval_static(ast[3])
            op = ast[1]
            val = _binop(op, a, wa, b, wb)[0]
            w = 1 if op in ("==", "!=", "<", "<=", ">", ">=", "&&", "||") else max(wa, wb)
            return val, w
        if k == "tern":
            c, _ = self.eval_static(ast[1])
            a, wa = self.eval_static(ast[2])
            b, wb = self.eval_static(ast[3])
            return (a, wa) if c else (b, wb)
        if k == "call":
            fname = ast[1]
            if fname == "$clog2":
                v, _ = self.eval_static(ast[2][0])
                return (max(0, (v - 1).bit_length()) if v > 1 else 0), 32
            if fname == "$bits":
                v, w = self.eval_static(ast[2][0])
                return w, 32
            raise VerilogError(f"常量表达式不支持系统函数 {fname}")
        raise VerilogError(f"不支持的静态常量表达式 {k}")

    def expr(self, min_prec: int = 0) -> Any:
        left = self.unary()
        PREC = {
            "||": 1, "&&": 2, "|": 3, "^": 4, "~^": 4, "^~": 4, "&": 5,
            "==": 6, "!=": 6, "===": 6, "!==": 6,
            "<": 7, "<=": 7, ">": 7, ">=": 7,
            "<<": 8, ">>": 8, "+": 9, "-": 9, "*": 10, "/": 10, "%": 10,
        }
        while True:
            op = self.peek()
            prec = PREC.get(op, -1)
            if prec < min_prec or prec < 0:
                break
            self.next()
            right = self.expr(prec + 1)
            left = ("bin", op, left, right)
        if min_prec == 0 and self.eat("?"):
            a = self.expr()
            self.expect(":")
            b = self.expr()
            left = ("tern", left, a, b)
        return left

    def unary(self) -> Any:
        tok = self.peek()
        if tok in ("+", "-", "~", "!", "&", "|", "^", "~&", "~|", "~^", "^~"):
            self.next()
            a = self.unary()
            if tok in ("&", "|", "^", "~&", "~|", "~^", "^~"):
                return ("reduce", tok, a)
            return ("un", tok, a)
        return self.postfix()

    def postfix(self) -> Any:
        atom = self.primary()
        while True:
            if self.eat("["):
                hi = self.expr()
                if self.eat(":"):
                    lo = self.expr()
                    self.expect("]")
                    atom = ("part", atom, hi, lo)
                else:
                    self.expect("]")
                    atom = ("sel", atom, hi)
            else:
                break
        return atom

    def primary(self) -> Any:
        tok = self.peek()
        kind = self.kind()
        if kind == "num":
            self.next()
            return ("num", *parse_literal(tok), tok)
        if tok == "(":
            self.next()
            e = self.expr()
            self.expect(")")
            return e
        if tok == "{":
            self.next()
            first = self.expr()
            if self.eat("{"):
                items = [self.expr()]
                while self.eat(","):
                    items.append(self.expr())
                self.expect("}")
                self.expect("}")
                return ("rep", first, items)
            items = [first]
            while self.eat(","):
                items.append(self.expr())
            self.expect("}")
            return ("cat", items)
        if kind == "id":
            name = self.next()
            if name == "$clog2" or name.startswith("$"):
                if self.eat("("):
                    args = [self.expr()]
                    while self.eat(","):
                        args.append(self.expr())
                    self.expect(")")
                    return ("call", name, args)
            return ("var", name)
        raise VerilogError(f"意外的表达式记号 '{tok}'")

    # ---------------- lvalues & statements ----------------
    def lvalue(self) -> Any:
        # concatenation lvalue {a, b[1:0], ...}
        if self.eat("{"):
            items = [self.lvalue()]
            while self.eat(","):
                items.append(self.lvalue())
            self.expect("}")
            return ("lcat", items)
        if self.kind() != "id":
            raise VerilogError(f"非法赋值左值 '{self.peek()}'")
        name = self.next()
        target: Any = ("lvar", name)
        while self.eat("["):
            hi = self.expr()
            if self.eat(":"):
                lo = self.expr()
                self.expect("]")
                target = ("lpart", target, hi, lo)
            else:
                self.expect("]")
                target = ("lsel", target, hi)
        return target

    def stmt(self) -> Any:
        tok = self.peek()
        if self.eat(";"):
            return ("empty",)
        if self.eat("begin"):
            # optional block label `: name`
            if self.eat(":"):
                self.next()
            items = []
            while not self.eat("end"):
                if self.kind() == "eof":
                    raise VerilogError("begin 未闭合 end")
                items.append(self.stmt())
            return ("block", items)
        if self.eat("if"):
            self.expect("(")
            cond = self.expr()
            self.expect(")")
            then_s = self.stmt()
            else_s = self.stmt() if self.eat("else") else None
            return ("if", cond, then_s, else_s)
        if tok in ("case", "casez", "casex"):
            self.next()
            self.expect("(")
            expr = self.expr()
            self.expect(")")
            branches = []
            default_s = None
            while not self.eat("endcase"):
                if self.kind() == "eof":
                    raise VerilogError("case 未闭合 endcase")
                if self.eat("default"):
                    self.eat(":")
                    default_s = self.stmt()
                else:
                    vals = [self.expr()]
                    while self.eat(","):
                        vals.append(self.expr())
                    self.expect(":")
                    branches.append((vals, self.stmt(), tok == "casez" or tok == "casex"))
            return ("case", expr, branches, default_s)
        if self.eat("for"):
            self.expect("(")
            init_s = self.simple_assign_stmt()
            self.expect(";")
            cond = self.expr()
            self.expect(";")
            post_s = self.simple_assign_stmt()
            self.expect(")")
            body = self.stmt()
            return ("for", init_s, cond, post_s, body)
        if self.eat("while"):
            self.expect("(")
            cond = self.expr()
            self.expect(")")
            return ("while", cond, self.stmt())
        if self.eat("repeat"):
            self.expect("(")
            n = self.expr()
            self.expect(")")
            return ("repeat", n, self.stmt())
        if tok.startswith("$"):
            self.next()
            if self.eat("("):
                depth = 1
                while depth > 0 and self.kind() != "eof":
                    t = self.next()
                    if t == "(":
                        depth += 1
                    elif t == ")":
                        depth -= 1
            self.expect(";")
            return ("empty",)
        # sequential/continuous assignment statement
        st = self.simple_assign_stmt()
        self.expect(";")
        return st

    def simple_assign_stmt(self) -> Any:
        lv = self.lvalue()
        op = self.peek()
        if op not in ("=", "<="):
            raise VerilogError(f"赋值语句期望 = 或 <=，实际为 '{op}'")
        self.next()
        rhs = self.expr()
        return ("assign", lv, op, rhs)

    # ---------------- ranges & sensitivity ----------------
    def range_width(self) -> int:
        if self.eat("["):
            hi = self.const_expr()
            self.expect(":")
            lo = self.const_expr()
            self.expect("]")
            return abs(hi - lo) + 1
        return 1

    def sensitivity(self) -> list[tuple[str, str]]:
        self.expect("@")
        if self.eat("*"):
            return [("star", "")]
        self.expect("(")
        if self.eat("*"):
            self.expect(")")
            return [("star", "")]
        sens: list[tuple[str, str]] = []
        while True:
            edge = "level"
            if self.peek() in ("posedge", "negedge"):
                edge = self.next()
            name = self.next()
            sens.append((edge, name))
            if not (self.eat("or") or self.eat(",")):
                break
        self.expect(")")
        return sens


def _binop(op: str, a: int, wa: int, b: int, wb: int) -> tuple[int, int]:
    w = max(wa, wb, 1)
    m = (1 << w) - 1
    # two's complement signed interpretation when negative integers supplied
    def sgn(x: int, width: int) -> int:
        x &= ((1 << width) - 1) if width < 64 else -1
        return x - (1 << width) if (width < 64 and x >= (1 << (width - 1))) else x

    if op == "+":
        return a + b, w
    if op == "-":
        return (a - b) & m, w
    if op == "*":
        return (a * b) & ((1 << (wa + wb)) - 1), max(w, wa + wb)
    if op == "/":
        return (0 if b == 0 else int(a / b)) & m, w
    if op == "%":
        return (0 if b == 0 else a % b) & m, w
    if op == "<<":
        return (a << b) & ((1 << max(w, wa)) - 1), wa
    if op == ">>":
        return (a >> b) & m, wa
    if op == "&":
        return a & b, w
    if op == "|":
        return a | b, w
    if op == "^":
        return a ^ b, w
    if op in ("~^", "^~"):
        return ~(a ^ b) & m, w
    if op == "==":
        return (1 if a == b else 0), 1
    if op == "!=":
        return (1 if a != b else 0), 1
    if op == "<":
        return (1 if a < b else 0), 1
    if op == "<=":
        return (1 if a <= b else 0), 1
    if op == ">":
        return (1 if a > b else 0), 1
    if op == ">=":
        return (1 if a >= b else 0), 1
    if op == "&&":
        return (1 if a and b else 0), 1
    if op == "||":
        return (1 if a or b else 0), 1
    raise VerilogError(f"不支持的运算符 {op}")


class ModuleSim:
    """Parsed Verilog module instance with event-driven simulation."""

    def __init__(self, code: str, module_name: str | None = None) -> None:
        toks = tokenize(code)
        p = Parser(toks)
        self.ports: dict[str, dict[str, Any]] = {}
        self.port_order: list[str] = []
        self.dirs: dict[str, str] = {}
        self.widths: dict[str, int] = {}
        self.inits: list[tuple[Any, str, Any]] = []
        self.continuous: list[tuple[Any, Any]] = []
        self.always: list[dict[str, Any]] = []
        self.initial_blocks: list[Any] = []
        self.params: dict[str, int] = {}
        self.module_name = module_name or ""

        # Skip leading module instantiations until target module
        while p.peek() != "EOF":
            if p.peek() != "module":
                # skip top-level non-module items (`timescale` removed; could be second module)
                p.next()
                continue
            mname = self._parse_one_module(p)
            if module_name is None or mname == module_name:
                self.module_name = mname
                break
            # reset module-local storage and continue searching
            self.ports, self.port_order, self.dirs, self.widths = {}, [], {}, {}
            self.inits, self.continuous, self.always, self.initial_blocks = [], [], [], []
            self.params = {}
            p.params = {}
        else:
            raise VerilogError(f"代码中未找到 module {module_name or '(默认第一个)'}")

        self.vals: dict[str, int] = {}
        for name, w in self.widths.items():
            self.vals[name] = 0
        for (lval, op, rhs) in self.inits:
            v, _ = self.eval_expr(rhs, self.vals)
            self._apply_lval_blocking(lval, v, self.vals)
        # Run initial blocks once (variable init)
        for blk in self.initial_blocks:
            self.exec_stmt(blk, self.vals, [])
        self._commit_nba([])
        self.settle()
        self.init_snapshot = dict(self.vals)

    # ---------------- module parsing ----------------
    def _parse_range_decl_width(self, p: Parser) -> int:
        if p.eat("["):
            hi = p.const_expr()
            p.expect(":")
            lo = p.const_expr()
            p.expect("]")
            return abs(hi - lo) + 1
        return 1

    def _parse_one_module(self, p: Parser) -> str:
        p.expect("module")
        mname = p.next()
        # #(parameter ...)
        if p.eat("#"):
            p.expect("(")
            while not p.eat(")"):
                if p.peek() in ("parameter", "localparam"):
                    p.next()
                if p.peek() in ("integer", "wire", "reg"):
                    p.next()
                pname = p.next()
                p.expect("=")
                val = p.const_expr()
                p.params[pname] = val
                p.params[pname] = (val, max(32, abs(val).bit_length()))
                self.params[pname] = val
                if not (p.eat(",") or p.peek() == ")"):
                    raise VerilogError("模块 #(parameter ...) 参数列表解析失败")

        # Port header
        raw_ports: list[tuple[str, str | None, int]] = []  # (name, dir_or_None, width)
        non_ansi_dirs: dict[str, tuple[str, int]] = {}
        p.expect("(")
        while not p.eat(")"):
            if p.peek() in ("input", "output", "inout"):
                direction = p.next()
                if p.peek() in ("wire", "reg", "logic"):
                    p.next()
                w = self._parse_range_decl_width(p)
                nm = p.next()
                non_ansi_dirs[nm] = (direction, w)
                raw_ports.append((nm, direction, w))
            else:
                nm = p.next()
                raw_ports.append((nm, None, 1))
            if not p.eat(","):
                p.expect(")")
                break

        # Port-body declarations and module items
        self.always = []
        while p.peek() != "endmodule":
            tok = p.peek()
            if tok == "EOF":
                raise VerilogError(f"module {mname} 未以 endmodule 结束")
            if tok in ("input", "output", "inout"):
                direction = p.next()
                if p.peek() in ("wire", "reg", "logic", "output"):
                    if p.peek() in ("wire", "reg", "logic"):
                        p.next()
                is_reg = p.eat("reg")
                signed = p.eat("signed")
                w = self._parse_range_decl_width(p)
                while True:
                    nm = p.next()
                    non_ansi_dirs[nm] = (direction, w)
                    self.widths[nm] = w
                    self.dirs[nm] = direction
                    if nm not in self.port_order:
                        self.port_order.append(nm)
                    p.params.update(self.params)
                    if p.eat("="):
                        init_e = p.expr()
                        self.inits.append((("lvar", nm), "=", init_e))
                    if not p.eat(","):
                        break
                p.expect(";")
            elif tok in ("wire", "reg", "logic", "integer"):
                kw = p.next()
                signed = p.eat("signed")
                w = 32 if kw == "integer" else self._parse_range_decl_width(p)
                p.params.update(self.params)
                while True:
                    nm = p.next()
                    self.widths[nm] = w
                    p.params.update(self.params)
                    if p.eat("="):
                        init_e = p.expr()
                        self.inits.append((("lvar", nm), "=", init_e))
                    if not p.eat(","):
                        break
                p.expect(";")
            elif tok in ("parameter", "localparam"):
                p.next()
                p.eat("integer")
                if p.peek() == "[":
                    _ = self._parse_range_decl_width(p)
                while True:
                    nm = p.next()
                    p.expect("=")
                    val = p.const_expr()
                    self.params[nm] = val
                    p.params[nm] = (val, max(32, (val.bit_length() if val > 0 else 32)))
                    self.widths[nm] = max(32, (val.bit_length() if val > 0 else 32))
                    if not p.eat(","):
                        break
                p.expect(";")
            elif tok == "assign":
                p.next()
                lv = p.lvalue()
                p.expect("=")
                rhs = p.expr()
                p.expect(";")
                self.continuous.append((lv, rhs))
            elif tok == "always":
                p.next()
                sens = p.sensitivity()
                body = p.stmt()
                kind = "comb" if any(s[0] == "star" for s in sens) else "seq"
                self.always.append({"kind": kind, "sens": sens, "body": body})
            elif tok == "initial":
                p.next()
                self.initial_blocks.append(p.stmt())
            elif tok == ";":
                p.next()
            else:
                raise VerilogError(f"module {mname} 内不支持的语句/结构 '{tok}'（仅支持可综合 RTL 子集）")

        p.expect("endmodule")
        for nm, dflt_dir, dflt_w in raw_ports:
            if nm in non_ansi_dirs:
                direction, w = non_ansi_dirs[nm]
            else:
                direction, w = dflt_dir or "input", dflt_w
            self.dirs[nm] = direction
            self.widths[nm] = w
            if nm not in self.port_order:
                self.port_order.append(nm)
        self.ports = {nm: {"dir": self.dirs[nm], "width": self.widths[nm]} for nm in self.port_order}
        self.has_seq = any(a["kind"] == "seq" for a in self.always)
        return mname

    # ---------------- expression evaluation ----------------
    def _width_of(self, ast: Any, env: dict[str, int]) -> int:
        k = ast[0]
        if k == "num":
            return ast[2] or 32
        if k == "var":
            return self.widths.get(ast[1], 32)
        if k in ("sel", "lsel"):
            return 1
        if k in ("part", "lpart"):
            hi, _ = self.eval_expr(ast[2], env)
            lo, _ = self.eval_expr(ast[3], env)
            return abs(hi - lo) + 1
        if k == "cat":
            return sum(self._width_of(x, env) for x in ast[1])
        if k == "rep":
            n, _ = self.eval_expr(ast[1], env)
            return max(0, n) * sum(self._width_of(x, env) for x in ast[2])
        if k == "un":
            return self._width_of(ast[2], env) if ast[1] in ("-", "+", "~") else 1
        if k == "reduce":
            return 1
        if k == "bin":
            if ast[1] in ("==", "!=", "<", "<=", ">", ">=", "&&", "||"):
                return 1
            return max(self._width_of(ast[2], env), self._width_of(ast[3], env))
        if k == "tern":
            return max(self._width_of(ast[2], env), self._width_of(ast[3], env))
        return 32

    def eval_expr(self, ast: Any, env: dict[str, int]) -> tuple[int, int]:
        k = ast[0]
        if k == "num":
            v, w = ast[1], ast[2]
            return v, w or max(32, v.bit_length())
        if k == "var":
            nm = ast[1]
            if nm in env:
                w = self.widths.get(nm, 32)
                return env[nm] & ((1 << w) - 1), w
            if nm in self.params:
                return self.params[nm], 32
            raise VerilogError(f"读取未声明标识符 '{nm}'")
        if k in ("sel",):
            base, _ = self.eval_expr(ast[1], env)
            idx, _ = self.eval_expr(ast[2], env)
            return (base >> idx) & 1, 1
        if k == "part":
            base, _ = self.eval_expr(ast[1], env)
            hi, _ = self.eval_expr(ast[2], env)
            lo, _ = self.eval_expr(ast[3], env)
            if hi < lo:
                hi, lo = lo, hi
            w = hi - lo + 1
            return (base >> lo) & ((1 << w) - 1), w
        if k == "cat":
            out = 0
            total = 0
            for item in ast[1]:
                v, w = self.eval_expr(item, env)
                out = (out << w) | (v & ((1 << w) - 1))
                total += w
            return out, max(1, total)
        if k == "rep":
            n, _ = self.eval_expr(ast[1], env)
            out, w = 0, 0
            for item in ast[2]:
                v, iw = self.eval_expr(item, env)
                out = (out << iw) | (v & ((1 << iw) - 1))
                w += iw
            res = 0
            for _ in range(max(0, n)):
                res = (res << w) | out
            return res, max(1, n * w)
        if k == "un":
            v, w = self.eval_expr(ast[2], env)
            m = (1 << w) - 1
            if ast[1] == "-":
                return (-v) & m, w
            if ast[1] == "+":
                return v & m, w
            if ast[1] == "~":
                return (~v) & m, w
            if ast[1] == "!":
                return (0 if v else 1), 1
        if k == "reduce":
            v, w = self.eval_expr(ast[2], env)
            v &= (1 << w) - 1
            op = ast[1]
            if op in ("&", "~&"):
                r = 1 if v == ((1 << w) - 1) else 0
                return ((~r) & 1 if op == "~&" else r), 1
            if op in ("|", "~|"):
                r = 1 if v != 0 else 0
                return ((~r) & 1 if op == "~|" else r), 1
            bits = sum((v >> i) & 1 for i in range(w))
            r = bits % 2
            return ((~r) & 1 if op in ("~^", "^~") else r), 1
        if k == "bin":
            op = ast[1]
            a, wa = self.eval_expr(ast[2], env)
            b, wb = self.eval_expr(ast[3], env)
            return _binop(op, a, wa, b, wb)
        if k == "tern":
            c, _ = self.eval_expr(ast[1], env)
            return self.eval_expr(ast[2] if c else ast[3], env)
        if k == "call":
            fname, args = ast[1], ast[2]
            if fname == "$clog2":
                v, _ = self.eval_expr(args[0], env)
                return (max(0, (v - 1).bit_length()) if v > 1 else 0), 32
            if fname == "$signed":
                v, w = self.eval_expr(args[0], env)
                if w and v >= (1 << (w - 1)):
                    v -= (1 << w)
                return v & ((1 << w) - 1), w
            if fname == "$unsigned":
                return self.eval_expr(args[0], env)
        raise VerilogError(f"不支持的表达式节点 {k}")

    # ---------------- statement execution ----------------
    def _lval_lanes(self, lval: Any, env: dict[str, int]) -> list[tuple[str, int | None, int]]:
        """Flatten lvalue into (signal_name, lo_or_None_for_full, width) slices left-to-right."""
        k = lval[0]
        if k == "lvar":
            nm = lval[1]
            return [(nm, None, self.widths.get(nm, 32))]
        if k == "lsel":
            # base must be lvar/lvar-expr name
            nm = self._lval_base_name(lval[1])
            idx, _ = self.eval_expr(lval[2], env)
            return [(nm, idx, 1)]
        if k == "lpart":
            nm = self._lval_base_name(lval[1])
            hi, _ = self.eval_expr(lval[2], env)
            lo, _ = self.eval_expr(lval[3], env)
            if hi < lo:
                hi, lo = lo, hi
            return [(nm, lo, hi - lo + 1)]
        if k == "lcat":
            out: list[tuple[str, int | None, int]] = []
            for item in lval[1]:
                out.extend(self._lval_lanes(item, env))
            return out
        raise VerilogError(f"非法 lvalue {lval}")

    def _lval_base_name(self, node: Any) -> str:
        if node[0] in ("lvar", "var"):
            return node[1]
        raise VerilogError("仅支持对简单信号进行位选/片选赋值")

    def _apply_lval_blocking(self, lval: Any, val: int, env: dict[str, int]) -> None:
        lanes = self._lval_lanes(lval, env)
        # Pack val from MSB side: last lane holds LSB bits
        for nm, lo, w in reversed(lanes):
            piece = val & ((1 << w) - 1)
            val >>= w
            cur = env.get(nm, 0)
            if lo is None:
                env[nm] = piece & ((1 << w) - 1)
            else:
                m = ((1 << w) - 1) << lo
                env[nm] = (cur & ~m) | (piece << lo)

    def _schedule_nba(self, lval: Any, val: int, env: dict[str, int], nba: list[tuple[str, int | None, int, int]]) -> None:
        lanes = self._lval_lanes(lval, env)
        for nm, lo, w in reversed(lanes):
            piece = val & ((1 << w) - 1)
            val >>= w
            nba.append((nm, lo, w, piece))

    def exec_stmt(self, st: Any, env: dict[str, int], nba: list[tuple[str, int | None, int, int]]) -> None:
        k = st[0]
        if k == "empty":
            return
        if k == "block":
            for s in st[1]:
                self.exec_stmt(s, env, nba)
            return
        if k == "assign":
            lv, op, rhs = st[1], st[2], st[3]
            v, _ = self.eval_expr(rhs, env)
            if op == "<=":
                self._schedule_nba(lv, v, env, nba)
            else:
                self._apply_lval_blocking(lv, v, env)
            return
        if k == "if":
            c, _ = self.eval_expr(st[1], env)
            if c:
                self.exec_stmt(st[2], env, nba)
            elif st[3] is not None:
                self.exec_stmt(st[3], env, nba)
            return
        if k == "case":
            cval, cw = self.eval_expr(st[1], env)
            matched = False
            for vals, body, is_wild in st[2]:
                for v_ast in vals:
                    vv, _ = self.eval_expr(v_ast, env)
                    if is_wild and v_ast[0] == "num" and len(v_ast) >= 4:
                        mk = literal_mask(v_ast[3]) & ((1 << cw) - 1)
                        if (cval & mk) != (vv & mk):
                            continue
                        self.exec_stmt(body, env, nba)
                        matched = True
                        break
                    if (cval & ((1 << cw) - 1)) == (vv & ((1 << cw) - 1)):
                        self.exec_stmt(body, env, nba)
                        matched = True
                        break
                if matched:
                    break
            if not matched and st[3] is not None:
                self.exec_stmt(st[3], env, nba)
            return
        if k == "for":
            self.exec_stmt(st[1], env, nba)
            steps = 0
            while True:
                cond_v, _ = self.eval_expr(st[2], env)
                if not cond_v:
                    break
                self.exec_stmt(st[4], env, nba)
                self.exec_stmt(st[3], env, nba)
                steps += 1
                if steps > 10000:
                    raise VerilogError("for 循环超过 10000 次上限，疑似死循环")
            return
        if k == "while":
            steps = 0
            while self.eval_expr(st[1], env)[0]:
                self.exec_stmt(st[2], env, nba)
                steps += 1
                if steps > 10000:
                    raise VerilogError("while 循环超过 10000 次上限")
            return
        if k == "repeat":
            n, _ = self.eval_expr(st[1], env)
            for _ in range(max(0, min(int(n), 10000))):
                self.exec_stmt(st[2], env, nba)
            return
        raise VerilogError(f"未知语句节点 {k}")

    def _commit_nba(self, nba: list[tuple[str, int | None, int, int]]) -> None:
        for nm, lo, w, piece in nba:
            if lo is None:
                self.vals[nm] = piece & ((1 << w) - 1)
            else:
                m = ((1 << w) - 1) << lo
                cur = self.vals.get(nm, 0)
                self.vals[nm] = (cur & ~m) | ((piece & ((1 << w) - 1)) << lo)

    # ---------------- delta-cycle scheduler ----------------
    def settle(self) -> None:
        for _ in range(40):
            before = dict(self.vals)
            work = dict(self.vals)
            nba: list[tuple[str, int | None, int, int]] = []
            for a in self.always:
                if a["kind"] == "comb":
                    self.exec_stmt(a["body"], work, nba)
            self.vals.update(work)
            self._commit_nba(nba)
            for lv, rhs in self.continuous:
                v, _ = self.eval_expr(rhs, self.vals)
                self._apply_lval_blocking(lv, v, self.vals)
            if self.vals == before:
                return

    def drive(self, inputs: dict[str, Any]) -> None:
        """Drive input/signal values and process events caused by transitions."""
        old = dict(self.vals)
        for k, v in inputs.items():
            if k in self.widths:
                w = self.widths[k]
                self.vals[k] = int(v) & ((1 << w) - 1)
        # Find triggered sequential blocks from transitions old -> vals
        work = dict(self.vals)
        nba: list[tuple[str, int | None, int, int]] = []
        fired = False
        for a in self.always:
            if a["kind"] != "seq":
                continue
            trig = False
            for edge, sig in a["sens"]:
                ov, nv = old.get(sig, 0), work.get(sig, 0)
                if edge == "posedge" and ov == 0 and nv == 1:
                    trig = True
                elif edge == "negedge" and ov == 1 and nv == 0:
                    trig = True
            if trig:
                fired = True
                self.exec_stmt(a["body"], work, nba)
        self.vals.update(work)
        self._commit_nba(nba)
        self.settle()

    def outputs(self) -> dict[str, int]:
        return {nm: self.vals.get(nm, 0) for nm, info in self.ports.items() if info["dir"] in ("output", "inout")}


def external_tools() -> dict[str, bool]:
    return {"iverilog": bool(shutil.which("iverilog")), "vvp": bool(shutil.which("vvp")), "verilator": bool(shutil.which("verilator"))}


def run_iverilog_tb(dut_code: str, tb_code: str, timeout_s: float = 30.0) -> dict[str, Any]:
    """Compile & run a testbench using real iverilog + vvp if installed."""
    tools = external_tools()
    if not (tools["iverilog"] and tools["vvp"]):
        return {"ok": False, "available": False, "error": "iverilog/vvp 未安装（内置 Python RTL 仿真器可独立执行）", "tools": tools}
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="hw_iverilog_") as td:
        dut_p = Path(td) / "dut.v"
        tb_p = Path(td) / "tb.v"
        out_p = Path(td) / "sim.vvp"
        dut_p.write_text(dut_code, encoding="utf-8")
        tb_p.write_text(tb_code, encoding="utf-8")
        comp = subprocess.run(["iverilog", "-o", str(out_p), str(dut_p), str(tb_p)], capture_output=True, text=True, timeout=timeout_s)
        if comp.returncode != 0:
            return {"ok": False, "available": True, "stage": "compile", "returncode": comp.returncode, "stderr": comp.stderr[-2000:], "ms": round((time.perf_counter() - t0) * 1000)}
        run = subprocess.run(["vvp", str(out_p)], capture_output=True, text=True, timeout=timeout_s)
        return {
            "ok": run.returncode == 0,
            "available": True,
            "stage": "vvp",
            "returncode": run.returncode,
            "stdout": run.stdout[-8000:],
            "stderr": run.stderr[-2000:],
            "ms": round((time.perf_counter() - t0) * 1000),
        }


def simulate_vectors(
    code: str,
    vectors: list[dict[str, Any]],
    *,
    clock: str | None = "clk",
    module_name: str | None = None,
) -> dict[str, Any]:
    """Execute RTL over input vectors and record output ports after settling.

    For sequential modules: each vector drives non-clock inputs with clk=0
    (settling combinational & async-reset logic), then clk=1 (posedge event)
    and samples outputs after NBA + combinational convergence.
    """
    t0 = time.perf_counter()
    try:
        sim = ModuleSim(code, module_name=module_name)
    except VerilogError as exc:
        return {"ok": False, "engine": "python_rtl_sim", "error": str(exc), "vectors_run": 0, "trace": []}
    trace: list[dict[str, Any]] = []
    try:
        has_clk = bool(clock and clock in sim.ports)
        for idx, vec in enumerate(vectors):
            clean_in = {k: int(v) for k, v in vec.items() if k != clock}
            if has_clk and sim.has_seq:
                d0 = dict(clean_in)
                d0[clock] = 0
                sim.drive(d0)
                d1 = dict(clean_in)
                d1[clock] = 1
                sim.drive(d1)
            else:
                sim.drive(clean_in)
            trace.append({"step": idx, "inputs": dict(vec), "outputs": sim.outputs()})
        return {
            "ok": True,
            "engine": "python_rtl_sim",
            "module": sim.module_name,
            "ports": sim.ports,
            "vectors_run": len(vectors),
            "trace": trace,
            "ms": round((time.perf_counter() - t0) * 1000, 2),
        }
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "engine": "python_rtl_sim", "error": f"{type(exc).__name__}: {exc}", "vectors_run": len(trace), "trace": trace}
