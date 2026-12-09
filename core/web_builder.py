# -*- coding: utf-8 -*-
"""
Web Builder & DOM Linter for Life OS v2 (core/web_builder.py).
Compiles modular HTML views and CSS tabs into web/index.html and web/css/tabs_bundle.css
while enforcing unique IDs, balanced HTML tags, and clean markup.
"""
import os
import re
import sys
from html.parser import HTMLParser

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from core.atomic_io import atomic_write_file

WEB_DIR = os.path.join(BASE_DIR, "web")
TEMPLATE_PATH = os.path.join(WEB_DIR, "template.html")
VIEWS_DIR = os.path.join(WEB_DIR, "views")
INDEX_PATH = os.path.join(WEB_DIR, "index.html")
CSS_TABS_DIR = os.path.join(WEB_DIR, "css", "tabs")
TABS_BUNDLE_PATH = os.path.join(WEB_DIR, "css", "tabs_bundle.css")

CANONICAL_VIEWS = ["hub", "calendar", "tasks", "media", "settings"]
CANONICAL_TAB_CSS = ["hub.css", "calendar.css", "tasks.css", "media.css", "settings.css"]
VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}


class DOMAntiPatternChecker(HTMLParser):
    """Detects duplicate IDs, nested labels, and mismatched HTML tags."""

    def __init__(self, filename: str = ""):
        super().__init__()
        self.filename = filename
        self.errors = []
        self.label_stack = []
        self.tag_stack = []
        self.seen_ids = set()

    def handle_starttag(self, tag, attrs):
        attr_dict = dict(attrs)
        el_id = attr_dict.get("id")
        if el_id:
            if el_id in self.seen_ids:
                self.errors.append(f"[{self.filename}] Duplicate ID: '{el_id}'")
            else:
                self.seen_ids.add(el_id)

        t_low = tag.lower()
        if t_low not in VOID_TAGS:
            self.tag_stack.append((t_low, self.getpos()))
        if t_low == "label":
            if self.label_stack:
                self.errors.append(f"[{self.filename}] Nested <label> at line {self.getpos()[0]}")
            self.label_stack.append(self.getpos())

    def handle_endtag(self, tag):
        t_low = tag.lower()
        if t_low in VOID_TAGS:
            return
        if t_low == "label" and self.label_stack:
            self.label_stack.pop()
        if not self.tag_stack:
            self.errors.append(f"[{self.filename}] Unexpected </{t_low}> at line {self.getpos()[0]}")
            return
        top_tag, _ = self.tag_stack[-1]
        if top_tag == t_low:
            self.tag_stack.pop()
        else:
            found_idx = next((i for i in range(len(self.tag_stack) - 1, -1, -1) if self.tag_stack[i][0] == t_low), -1)
            if found_idx != -1:
                unclosed = self.tag_stack.pop()
                self.errors.append(f"[{self.filename}] Unclosed <{unclosed[0]}> from line {unclosed[1][0]} before </{t_low}>")
                while len(self.tag_stack) > found_idx:
                    self.tag_stack.pop()
            else:
                self.errors.append(f"[{self.filename}] Mismatched </{t_low}> at line {self.getpos()[0]}")

    def finalize(self):
        for unclosed, pos in self.tag_stack:
            self.errors.append(f"[{self.filename}] Unclosed <{unclosed}> at line {pos[0]}")
        return self.errors


def build_tabs_css() -> bool:
    parts = ["/* Auto-generated Tab CSS Bundle */\n"]
    for css_file in CANONICAL_TAB_CSS:
        p = os.path.join(CSS_TABS_DIR, css_file)
        if os.path.exists(p):
            with open(p, "r", encoding="utf-8") as f:
                parts.append(f"\n/* === {css_file} === */\n{f.read().strip()}\n")
    return atomic_write_file(TABS_BUNDLE_PATH, "\n".join(parts))


def _inline_local_scripts(html_text: str) -> str:
    """Inlines local web/js/*.js scripts directly into index.html so startup never drops a script load."""
    def _replace(match: re.Match) -> str:
        rel_js = match.group(1)
        js_path = os.path.join(WEB_DIR, rel_js.replace("/", os.sep))
        if not os.path.exists(js_path):
            raise FileNotFoundError(f"Missing JS file referenced by template.html: {js_path}")
        with open(js_path, "r", encoding="utf-8") as jf:
            code = jf.read().replace("</script", r"<\/script")
        return f"<script>\n/* === {rel_js} === */\n{code}\n</script>"

    return re.sub(r'<script src="(js/[^"]+)"></script>', _replace, html_text)


def build_index_html() -> dict:
    build_tabs_css()
    if not os.path.exists(TEMPLATE_PATH):
        raise FileNotFoundError(f"Template not found: {TEMPLATE_PATH}")

    with open(TEMPLATE_PATH, "r", encoding="utf-8") as f:
        template_html = f.read()

    all_errors = []
    views_chunks = []

    for view_name in CANONICAL_VIEWS:
        v_path = os.path.join(VIEWS_DIR, f"{view_name}.html")
        if not os.path.exists(v_path):
            all_errors.append(f"Missing view file: {v_path}")
            continue
        with open(v_path, "r", encoding="utf-8") as vf:
            content = vf.read()
        checker = DOMAntiPatternChecker(f"views/{view_name}.html")
        checker.feed(content)
        all_errors.extend(checker.finalize())
        views_chunks.append(content)

    modals_html = ""
    modals_path = os.path.join(VIEWS_DIR, "modals.html")
    if os.path.exists(modals_path):
        with open(modals_path, "r", encoding="utf-8") as mf:
            modals_html = mf.read()
        checker = DOMAntiPatternChecker("views/modals.html")
        checker.feed(modals_html)
        all_errors.extend(checker.finalize())

    final_html = template_html.replace("<!-- {{VIEWS_PLACEHOLDER}} -->", "\n".join(views_chunks))
    final_html = final_html.replace("<!-- {{MODALS_PLACEHOLDER}} -->", modals_html)

    full_checker = DOMAntiPatternChecker("index.html")
    full_checker.feed(final_html)
    all_errors.extend(full_checker.finalize())

    if all_errors:
        raise ValueError("DOM Lint Errors:\n" + "\n".join(all_errors))

    final_html = _inline_local_scripts(final_html)
    atomic_write_file(INDEX_PATH, final_html)
    return {"status": "ok", "views": len(CANONICAL_VIEWS), "bytes": len(final_html.encode("utf-8"))}


if __name__ == "__main__":
    print(build_index_html())
