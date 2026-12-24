"""Small, deterministic symbol chunks for bounded public source files."""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class CodeChunk:
    """A source excerpt with a symbol name and exact line span."""

    text: str
    locator: str


def chunk_code(source: str, language: str, size: int, overlap: int) -> list[CodeChunk]:
    """Extract basic symbols; fall back to cited line windows when parsing is incomplete."""

    lines = source.splitlines()
    if not lines:
        return []
    spans = _python_spans(source) if language == "python" else _regex_spans(source, language)
    if not spans:
        spans = [("file", 1, len(lines))]
    chunks: list[CodeChunk] = []
    for name, first, last in spans:
        chunks.extend(_line_windows(lines, name, first, last, size, overlap))
    return chunks


def _python_spans(source: str) -> list[tuple[str, int, int]]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    spans: list[tuple[str, int, int]] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            spans.append((node.name, _start_line(node), node.end_lineno or node.lineno))
        elif isinstance(node, ast.ClassDef):
            methods = [
                child
                for child in node.body
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
            ]
            header_end = (
                min(
                    (_start_line(child) for child in methods),
                    default=node.end_lineno or node.lineno,
                )
                - 1
            )
            spans.append((node.name, _start_line(node), max(node.lineno, header_end)))
            spans.extend(
                (f"{node.name}.{child.name}", _start_line(child), child.end_lineno or child.lineno)
                for child in methods
            )
    if spans and spans[0][1] > 1:
        spans.insert(0, ("module", 1, spans[0][1] - 1))
    return spans


def _start_line(node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) -> int:
    return min((decorator.lineno for decorator in node.decorator_list), default=node.lineno)


def _regex_spans(source: str, language: str) -> list[tuple[str, int, int]]:
    masked = _mask_comments_and_strings(source)
    if language == "php":
        pattern = re.compile(
            r"(?m)^[ \t]*(?:(?:final|abstract)\s+)?(?:class|interface|trait)\s+([A-Za-z_]\w*)"
            r"|^[ \t]*(?:public|protected|private|static|final|abstract|\s)*"
            r"function\s+&?\s*([A-Za-z_]\w*)\s*\("
        )
    else:
        pattern = re.compile(
            r"(?m)\b(?:PHP|ZEND)_(?:FUNCTION|METHOD)\s*\(\s*([A-Za-z_]\w*)"
            r"|^[ \t]*[^\n;{}]*?\b(?:static|ZEND_API|PHPAPI|ZEND_FASTCALL|"
            r"zend_always_inline|ZEND_COLD)\b[^\n;{}]*?"
            r"\b((?:zend_|php_)[A-Za-z0-9_]+)\s*\("
        )
    spans: list[tuple[str, int, int]] = []
    for match in pattern.finditer(masked):
        name = match.group(1) or match.group(2)
        first = masked.count("\n", 0, match.start()) + 1
        end = _body_end(masked, match.end())
        last = masked.count("\n", 0, end) + 1
        spans.append((name, first, max(first, last)))
    return spans


def _mask_comments_and_strings(source: str) -> str:
    pattern = re.compile(r"/\*[\s\S]*?\*/|//[^\n]*|#[^\n]*|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'")
    return pattern.sub(lambda match: re.sub(r"[^\n]", " ", match.group()), source)


def _body_end(masked: str, after_name: int) -> int:
    opening = masked.find("{", after_name)
    semicolon = masked.find(";", after_name)
    if opening < 0 or (semicolon >= 0 and semicolon < opening):
        return min(semicolon if semicolon >= 0 else after_name, len(masked) - 1)
    depth = 0
    for index in range(opening, len(masked)):
        if masked[index] == "{":
            depth += 1
        elif masked[index] == "}":
            depth -= 1
            if depth == 0:
                return index
    return len(masked) - 1


def _line_windows(
    lines: list[str], name: str, first: int, last: int, size: int, overlap: int
) -> list[CodeChunk]:
    """Split a symbol on line boundaries and keep every chunk's real line range."""

    result: list[CodeChunk] = []
    cursor = first - 1
    stop = min(last, len(lines))
    while cursor < stop:
        end = cursor
        words = 0
        while end < stop and (words < size or end == cursor):
            words += len(lines[end].split())
            end += 1
        text = "\n".join(lines[cursor:end]).strip()
        if text:
            result.append(CodeChunk(text, f"symbol:{name}:line:{cursor + 1}-{end}"))
        if end == stop:
            break
        rewind = 0
        next_cursor = end
        while next_cursor > cursor + 1 and rewind < overlap:
            next_cursor -= 1
            rewind += len(lines[next_cursor].split())
        cursor = next_cursor
    return result
