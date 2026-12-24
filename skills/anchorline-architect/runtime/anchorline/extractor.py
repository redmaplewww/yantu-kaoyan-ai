"""Deterministic 4-mode source extractor (file / file_markers / python AST / TS-JS lexical) and side-by-side line diff."""

from __future__ import annotations

import ast
import difflib
import re
from pathlib import Path
from typing import Any

EXTRACT_STATUSES = ("OK", "SOURCE_MISSING", "SYMBOL_MISSING", "SYNTAX_ERROR", "UNBOUND")

_PY_EXTENSIONS = {".py", ".pyw"}
_TS_JS_EXTENSIONS = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts"}


def _result(
    status: str,
    mode: str,
    path: str = "",
    symbol: str = "",
    text: str = "",
    line_start: int | None = None,
    line_end: int | None = None,
    error: str = "",
) -> dict[str, Any]:
    return {
        "status": status,
        "mode": mode,
        "path": path,
        "symbol": symbol,
        "text": text,
        "line_start": line_start,
        "line_end": line_end,
        "error": error,
    }


def infer_extraction_mode(binding: dict[str, Any] | None, path: str = "") -> str:
    """Infer the extraction mode while remaining backward compatible with V1 bindings."""
    bind = binding or {}
    explicit = str(bind.get("mode") or "").strip()
    if explicit in ("file", "file_markers", "python_ast_symbol", "ts_js_symbol"):
        return explicit

    symbol = str(bind.get("symbol") or bind.get("marker_symbol") or "").strip()
    suffix = Path(path or str(bind.get("path") or "")).suffix.lower()
    if symbol:
        if suffix in _PY_EXTENSIONS:
            return "python_ast_symbol"
        if suffix in _TS_JS_EXTENSIONS:
            return "ts_js_symbol"
        return "file"
    if str(bind.get("start_marker") or "").strip():
        return "file_markers"
    return "file"


def _line_number_at(text: str, index: int) -> int:
    return text.count("\n", 0, max(0, index)) + 1


def _line_number_end(text: str, end_index: int) -> int:
    """1-based line number containing the last consumed character before end_index."""
    if end_index <= 0:
        return 1
    end_index = min(len(text), end_index)
    if end_index > 0 and text[end_index - 1] == "\n":
        return max(1, text.count("\n", 0, end_index))
    return text.count("\n", 0, end_index) + 1


# ---------------------------------------------------------------------------
# Python AST mode
# ---------------------------------------------------------------------------

def _restore_python_string(node: ast.AST | None, source: str) -> str | None:
    """Statically restore a string-valued Python expression (Constant/JoinedStr/BinOp Add)."""
    if node is None:
        return None
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        chunks: list[str] = []
        for value in node.values:
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                chunks.append(value.value)
            elif isinstance(value, ast.FormattedValue):
                try:
                    expr_src = ast.unparse(value.value)
                except Exception:
                    expr_src = "<expr>"
                chunks.append("{" + expr_src + "}")
            else:
                segment = ast.get_source_segment(source, value)
                if segment is None:
                    return None
                chunks.append(segment)
        return "".join(chunks)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _restore_python_string(node.left, source)
        right = _restore_python_string(node.right, source)
        if left is None or right is None:
            return None
        return left + right
    return None


def _source_span(text: str, start_line: int, end_line: int) -> str:
    lines = text.splitlines()
    if start_line < 1 or start_line > len(lines):
        return ""
    safe_end = min(max(end_line, start_line), len(lines))
    return "\n".join(lines[start_line - 1 : safe_end])


def _node_span_with_decorators(node: ast.AST) -> tuple[int, int]:
    start_line = int(getattr(node, "lineno", 1) or 1)
    for dec in getattr(node, "decorator_list", []) or []:
        start_line = min(start_line, int(getattr(dec, "lineno", start_line) or start_line))
    end_line = int(getattr(node, "end_lineno", start_line) or start_line)
    return start_line, end_line


def _match_assignment_target(node: ast.Assign | ast.AnnAssign, name: str) -> bool:
    if isinstance(node, ast.AnnAssign):
        target = node.target
        return isinstance(target, ast.Name) and target.id == name
    for target in node.targets:
        if isinstance(target, ast.Name) and target.id == name:
            return True
        if isinstance(target, ast.Attribute) and target.attr == name:
            return True
    return False


def _find_python_symbol(tree: ast.Module, symbol: str) -> ast.AST | None:
    """Resolve dotted Python symbols, including classes/functions nested in control-flow blocks."""
    parts = [p for p in symbol.split(".") if p]
    if not parts:
        return None

    def iter_scope(body: list[ast.stmt]):
        """Yield statements in this scope, descending into if/try/with/for/while blocks."""
        for node in body:
            yield node
            if isinstance(node, ast.If):
                yield from iter_scope(node.body)
                yield from iter_scope(node.orelse)
            elif isinstance(node, (ast.For, ast.AsyncFor, ast.While)):
                yield from iter_scope(node.body)
                yield from iter_scope(node.orelse)
            elif isinstance(node, (ast.With, ast.AsyncWith)):
                yield from iter_scope(node.body)
            elif isinstance(node, ast.Try):
                yield from iter_scope(node.body)
                yield from iter_scope(node.orelse)
                yield from iter_scope(node.finalbody)
                for handler in node.handlers:
                    yield from iter_scope(handler.body)

    def find_in_body(body: list[ast.stmt], name: str) -> ast.AST | None:
        for node in iter_scope(body):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == name:
                return node
            if isinstance(node, (ast.Assign, ast.AnnAssign)) and _match_assignment_target(node, name):
                return node
        return None

    node = find_in_body(tree.body, parts[0])
    for part in parts[1:]:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            node = find_in_body(node.body, part)
        else:
            return None
        if node is None:
            return None
    return node


def _extract_python_ast_symbol(source: str, symbol: str) -> dict[str, Any]:
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return _result(
            "SYNTAX_ERROR",
            "python_ast_symbol",
            symbol=symbol,
            error=f"Python 语法解析失败: {exc.msg} (line {exc.lineno})",
        )

    node = _find_python_symbol(tree, symbol)
    if node is None:
        return _result("SYMBOL_MISSING", "python_ast_symbol", symbol=symbol, error=f"未找到符号 {symbol}")

    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        start_line, end_line = _node_span_with_decorators(node)
        return _result(
            "OK",
            "python_ast_symbol",
            symbol=symbol,
            text=_source_span(source, start_line, end_line),
            line_start=start_line,
            line_end=end_line,
        )

    if isinstance(node, (ast.Assign, ast.AnnAssign)):
        value = node.value
        restored = _restore_python_string(value, source)
        segment = ast.get_source_segment(source, value) or ""
        return _result(
            "OK",
            "python_ast_symbol",
            symbol=symbol,
            text=restored if restored is not None else segment,
            line_start=int(getattr(node, "lineno", 1) or 1),
            line_end=int(getattr(node, "end_lineno", getattr(node, "lineno", 1)) or 1),
            error="" if restored is not None else "无法静态求值字符串表达式，返回源码片段",
        )

    return _result("SYMBOL_MISSING", "python_ast_symbol", symbol=symbol, error=f"符号 {symbol} 不是受支持的常量或函数")


# ---------------------------------------------------------------------------
# TypeScript / JavaScript lexical mode
# ---------------------------------------------------------------------------

def _mask_js_source(source: str, mask_strings: bool) -> str:
    """Return a same-length copy with comments (and optionally string bodies) replaced by spaces.

    Newlines are preserved so character offsets map 1:1 to the original source.
    """
    chars = list(source)
    n = len(source)
    i = 0
    while i < n:
        c = source[i]
        nxt = source[i + 1] if i + 1 < n else ""
        if c == "/" and nxt == "/":
            j = i
            while j < n and source[j] != "\n":
                chars[j] = " "
                j += 1
            i = j
            continue
        if c == "/" and nxt == "*":
            j = i
            while j < n:
                if source[j] == "*" and j + 1 < n and source[j + 1] == "/":
                    chars[j] = " "
                    chars[j + 1] = " "
                    j += 2
                    break
                if source[j] != "\n":
                    chars[j] = " "
                j += 1
            i = j
            continue
        if c in ("'", '"', "`"):
            quote = c
            j = i + 1
            while j < n:
                if source[j] == "\\":
                    if mask_strings:
                        chars[j] = " "
                        if j + 1 < n and source[j + 1] != "\n":
                            chars[j + 1] = " "
                    j += 2
                    continue
                if source[j] == quote:
                    j += 1
                    break
                if quote == "`" and source[j] == "$" and j + 1 < n and source[j + 1] == "{":
                    # Skip a balanced interpolation so nested quotes/braces do not end the template.
                    if mask_strings:
                        chars[j] = " "
                        chars[j + 1] = " "
                    depth = 1
                    j += 2
                    while j < n and depth > 0:
                        ch = source[j]
                        if ch == "{":
                            depth += 1
                        elif ch == "}":
                            depth -= 1
                        elif ch in ("'", '"', "`"):
                            inner_quote = ch
                            j += 1
                            while j < n:
                                if source[j] == "\\":
                                    j += 2
                                    continue
                                if source[j] == inner_quote:
                                    break
                                j += 1
                        if mask_strings and ch != "\n":
                            chars[j] = " "
                        j += 1
                    continue
                if mask_strings and source[j] != "\n":
                    chars[j] = " "
                j += 1
            i = j
            continue
        i += 1
    return "".join(chars)


def _decode_js_escape(source: str, i: int) -> tuple[str, int]:
    """Decode one backslash escape starting at source[i] == '\\'. Returns (decoded, next_index)."""
    n = len(source)
    if i + 1 >= n:
        return "\\", i + 1
    esc = source[i + 1]
    simple = {
        "n": "\n",
        "r": "\r",
        "t": "\t",
        "b": "\b",
        "f": "\f",
        "v": "\v",
        "0": "\0",
        "\\": "\\",
        "'": "'",
        '"': '"',
        "`": "`",
        "$": "$",
    }
    if esc in simple:
        return simple[esc], i + 2
    if esc == "x" and i + 3 < n:
        try:
            return chr(int(source[i + 2 : i + 4], 16)), i + 4
        except ValueError:
            return "x", i + 2
    if esc == "u" and i + 5 < n:
        try:
            return chr(int(source[i + 2 : i + 6], 16)), i + 6
        except ValueError:
            return "u", i + 2
    if esc == "\n":
        return "", i + 2
    return esc, i + 2


def _parse_js_string_literal(source: str, start: int) -> tuple[str, int] | None:
    """Parse a JS/TS string literal (quoted or template) at ``start``. Returns (text, end_index)."""
    n = len(source)
    i = start
    while i < n and source[i] in " \t\r\n":
        i += 1
    if i >= n or source[i] not in ("'", '"', "`"):
        return None
    quote = source[i]
    i += 1
    chunks: list[str] = []
    while i < n:
        ch = source[i]
        if ch == "\\":
            decoded, i = _decode_js_escape(source, i)
            chunks.append(decoded)
            continue
        if ch == quote:
            return "".join(chunks), i + 1
        if quote == "`" and ch == "$" and i + 1 < n and source[i + 1] == "{":
            depth = 1
            j = i + 2
            while j < n and depth > 0:
                cj = source[j]
                if cj == "{":
                    depth += 1
                elif cj == "}":
                    depth -= 1
                j += 1
            chunks.append(source[i:j])
            i = j
            continue
        chunks.append(ch)
        i += 1
    return None


def _skip_js_ws_and_comments(source: str, start: int) -> int:
    n = len(source)
    i = start
    while i < n:
        if source[i] in " \t\r\n":
            i += 1
            continue
        if source[i] == "/" and i + 1 < n and source[i + 1] == "/":
            while i < n and source[i] != "\n":
                i += 1
            continue
        if source[i] == "/" and i + 1 < n and source[i + 1] == "*":
            i += 2
            while i < n and not (source[i] == "*" and i + 1 < n and source[i + 1] == "/"):
                i += 1
            i += 2
            continue
        break
    return i


def _parse_js_string_expression(source: str, start: int) -> tuple[str, int] | None:
    """Parse ``"a" + "b" + `c``` style expression. Returns (text, end_index)."""
    first = _parse_js_string_literal(source, start)
    if first is None:
        return None
    text, end = first
    while True:
        j = _skip_js_ws_and_comments(source, end)
        if j >= len(source) or source[j] != "+":
            break
        nxt = _parse_js_string_literal(source, j + 1)
        if nxt is None:
            break
        text += nxt[0]
        end = nxt[1]
    return text, end


def _balance_js_braces(masked: str, open_index: int) -> int | None:
    depth = 0
    for i in range(open_index, len(masked)):
        ch = masked[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
    return None


def _extract_ts_js_symbol(source: str, symbol: str) -> dict[str, Any]:
    masked = _mask_js_source(source, mask_strings=True)

    # 1) const / let / var declarations (string literal or arrow function)
    decl_pat = re.compile(
        r"(?<![A-Za-z0-9_$])(?:export\s+)?(?:const|let|var)\s+"
        + re.escape(symbol)
        + r"\s*(?::[^=;]+)?=\s*"
    )
    for match in decl_pat.finditer(masked):
        value_start = match.end()
        literal = _parse_js_string_expression(source, value_start)
        if literal is not None:
            text, end = literal
            return _result(
                "OK",
                "ts_js_symbol",
                symbol=symbol,
                text=text,
                line_start=_line_number_at(source, match.start()),
                line_end=_line_number_end(source, end),
            )

        # Arrow function assignment: locate "=>" before a top-level statement terminator.
        arrow_rel = masked.find("=>", value_start)
        if arrow_rel != -1:
            terminator = value_start
            while terminator < arrow_rel and masked[terminator] not in ";":
                terminator += 1
            if terminator >= arrow_rel:
                body_open = masked.find("{", arrow_rel + 2)
                semicolon = masked.find(";", arrow_rel + 2)
                if body_open != -1 and (semicolon == -1 or body_open < semicolon):
                    close = _balance_js_braces(masked, body_open)
                    if close is not None:
                        end = close + 1
                        return _result(
                            "OK",
                            "ts_js_symbol",
                            symbol=symbol,
                            text=source[match.start() : end].strip(),
                            line_start=_line_number_at(source, match.start()),
                            line_end=_line_number_end(source, end),
                        )
                if semicolon != -1:
                    return _result(
                        "OK",
                        "ts_js_symbol",
                        symbol=symbol,
                        text=source[match.start() : semicolon].strip(),
                        line_start=_line_number_at(source, match.start()),
                        line_end=_line_number_end(source, semicolon),
                    )

    # 2) function declarations (including async / export default)
    fn_pat = re.compile(
        r"(?<![A-Za-z0-9_$])(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s+"
        + re.escape(symbol)
        + r"\b"
    )
    fn_match = fn_pat.search(masked)
    if fn_match:
        body_open = masked.find("{", fn_match.end())
        if body_open != -1:
            close = _balance_js_braces(masked, body_open)
            if close is not None:
                end = close + 1
                return _result(
                    "OK",
                    "ts_js_symbol",
                    symbol=symbol,
                    text=source[fn_match.start() : end].strip(),
                    line_start=_line_number_at(source, fn_match.start()),
                    line_end=_line_number_end(source, end),
                )
        line_end_idx = source.find("\n", fn_match.end())
        end = line_end_idx if line_end_idx != -1 else len(source)
        return _result(
            "OK",
            "ts_js_symbol",
            symbol=symbol,
            text=source[fn_match.start() : end].strip(),
            line_start=_line_number_at(source, fn_match.start()),
            line_end=_line_number_end(source, end),
        )

    return _result("SYMBOL_MISSING", "ts_js_symbol", symbol=symbol, error=f"未找到 TS/JS 符号 {symbol}")


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def extract_source_content(project_root: str | Path, binding: dict[str, Any] | None) -> dict[str, Any]:
    """Extract a file / marker slice / Python symbol / TS-JS symbol from the live project tree."""
    root = Path(project_root).resolve()
    bind = binding or {}
    raw_path = str(bind.get("path") or "").strip()
    symbol = str(bind.get("symbol") or "").strip()
    rel_path = raw_path.replace("\\", "/")
    while rel_path.startswith("./"):
        rel_path = rel_path[2:]
    rel_path = rel_path.lstrip("/")
    mode = infer_extraction_mode(bind, rel_path)

    if not rel_path:
        return _result("UNBOUND", mode, path="", symbol=symbol, error="未配置 source_binding.source_anchor.path")

    full_path = root / rel_path
    if not full_path.is_file():
        return _result("SOURCE_MISSING", mode, path=rel_path, symbol=symbol, error=f"源文件不存在: {rel_path}")

    try:
        source = full_path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return _result("SOURCE_MISSING", mode, path=rel_path, symbol=symbol, error=f"源文件读取失败: {exc}")

    if mode == "python_ast_symbol":
        if not symbol:
            return _result("SYMBOL_MISSING", mode, path=rel_path, error="python_ast_symbol 模式必须提供 symbol")
        result = _extract_python_ast_symbol(source, symbol)
        result["path"] = rel_path
        return result

    if mode == "ts_js_symbol":
        if not symbol:
            return _result("SYMBOL_MISSING", mode, path=rel_path, error="ts_js_symbol 模式必须提供 symbol")
        result = _extract_ts_js_symbol(source, symbol)
        result["path"] = rel_path
        return result

    if mode == "file_markers":
        start_marker = str(bind.get("start_marker") or "").strip()
        end_marker = str(bind.get("end_marker") or "").strip()
        if not start_marker:
            return _result("SYMBOL_MISSING", mode, path=rel_path, error="file_markers 模式必须提供 start_marker")
        start_idx = source.find(start_marker)
        if start_idx == -1:
            return _result(
                "SYMBOL_MISSING", mode, path=rel_path, symbol=start_marker, error=f"未找到起始锚点: {start_marker}"
            )
        content_start = start_idx + len(start_marker)
        end_idx = len(source)
        line_end = source.count("\n") + 1
        if end_marker:
            found_end = source.find(end_marker, content_start)
            if found_end != -1:
                end_idx = found_end
                line_end = _line_number_at(source, found_end)
        return _result(
            "OK",
            mode,
            path=rel_path,
            symbol=start_marker,
            text=source[content_start:end_idx],
            line_start=_line_number_at(source, start_idx),
            line_end=line_end,
        )

    # file mode (legacy marker substring compatibility check)
    marker = str(bind.get("marker") or "").strip()
    if marker and marker not in source:
        return _result("SYMBOL_MISSING", mode, path=rel_path, symbol=marker, error=f"未找到兼容锚点标记: {marker}")
    line_count = source.count("\n") + (0 if source.endswith("\n") else 1)
    return _result(
        "OK",
        mode,
        path=rel_path,
        symbol=symbol or marker,
        text=source,
        line_start=1,
        line_end=max(1, line_count),
    )


def build_side_by_side_diff(
    baseline_text: str,
    live_text: str,
    max_rows: int = 300,
) -> list[dict[str, Any]]:
    """Build GitHub-style side-by-side aligned rows using difflib.SequenceMatcher."""
    base_lines = (baseline_text or "").splitlines()
    live_lines = (live_text or "").splitlines()
    matcher = difflib.SequenceMatcher(None, base_lines, live_lines)
    rows: list[dict[str, Any]] = []

    def push(left_no: int | None, left_text: str, right_no: int | None, right_text: str, op: str) -> None:
        if len(rows) >= max_rows:
            return
        rows.append(
            {
                "left_line": left_no,
                "left_text": left_text,
                "right_line": right_no,
                "right_text": right_text,
                "op": op,
            }
        )

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(i2 - i1):
                push(i1 + offset + 1, base_lines[i1 + offset], j1 + offset + 1, live_lines[j1 + offset], "equal")
        elif tag == "delete":
            for offset in range(i2 - i1):
                push(i1 + offset + 1, base_lines[i1 + offset], None, "", "delete")
        elif tag == "insert":
            for offset in range(j2 - j1):
                push(None, "", j1 + offset + 1, live_lines[j1 + offset], "insert")
        else:  # replace
            left_n = i2 - i1
            right_n = j2 - j1
            paired = min(left_n, right_n)
            for offset in range(paired):
                push(i1 + offset + 1, base_lines[i1 + offset], j1 + offset + 1, live_lines[j1 + offset], "replace")
            for offset in range(paired, left_n):
                push(i1 + offset + 1, base_lines[i1 + offset], None, "", "delete")
            for offset in range(paired, right_n):
                push(None, "", j1 + offset + 1, live_lines[j1 + offset], "insert")
        if len(rows) >= max_rows:
            break
    return rows
