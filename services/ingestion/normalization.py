"""Safe, dependency-free normalization for allowlisted official documentation."""

from __future__ import annotations

import re
from html import unescape
from html.parser import HTMLParser


class _DocumentationParser(HTMLParser):
    """Convert meaningful HTML structure into stable plain/Markdown-like source text."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: list[str] = []
        self._ignored_depth = 0
        self._heading: int | None = None
        self._pre_depth = 0
        self._pre_parts: list[str] = []
        self._link_href: str | None = None
        self._link_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "noscript"}:
            self._ignored_depth += 1
            return
        if self._ignored_depth:
            return
        if tag in {"p", "div", "section", "article", "li", "br", "tr"}:
            self._line_break()
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self._line_break()
            self._heading = int(tag[1])
        elif tag == "pre":
            self._line_break()
            self._pre_depth += 1
            self._pre_parts = []
        elif tag == "a":
            self._link_href = dict(attrs).get("href")
            self._link_parts = []

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript"}:
            self._ignored_depth = max(0, self._ignored_depth - 1)
            return
        if self._ignored_depth:
            return
        if tag == "pre" and self._pre_depth:
            self._parts.append("```\n" + "".join(self._pre_parts).strip() + "\n```")
            self._pre_depth -= 1
            self._line_break()
        elif tag == "a" and self._link_href:
            label = "".join(self._link_parts).strip()
            if label:
                self._parts.append(f"[{label}]({self._link_href})")
            self._link_href = None
            self._link_parts = []
        elif tag.startswith("h") and len(tag) == 2 and tag[1].isdigit() and self._heading:
            self._parts.append("\n")
            self._heading = None
        elif tag in {"p", "div", "section", "article", "li", "tr"}:
            self._line_break()

    def handle_data(self, data: str) -> None:
        if self._ignored_depth:
            return
        if self._pre_depth:
            self._pre_parts.append(data)
        elif self._link_href is not None:
            self._link_parts.append(data)
        else:
            if self._heading:
                self._parts.append("#" * self._heading + " ")
                self._heading = None
            self._parts.append(data)

    def _line_break(self) -> None:
        if self._parts and not self._parts[-1].endswith("\n"):
            self._parts.append("\n")

    def value(self) -> str:
        return _clean_text("".join(self._parts))


def normalize_official_documentation(body: str, is_html: bool) -> str:
    """Remove unsafe markup while retaining headings, code blocks, and explicit links."""

    if not is_html:
        return _clean_text(body)
    parser = _DocumentationParser()
    parser.feed(body)
    parser.close()
    return parser.value()


def _clean_text(value: str) -> str:
    unescaped = unescape(value).replace("\r\n", "\n")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in unescaped.splitlines()]
    return "\n".join(line for line in lines if line).strip()
