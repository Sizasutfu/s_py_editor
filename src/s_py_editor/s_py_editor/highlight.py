"""Syntax highlighting and syntax checking."""

import re
import ast
import json
from pygments.token import Token

from .config import (
    HIGHLIGHT_DELAY_MS,
    MAX_HIGHLIGHT_SIZE,
    SYNTAX_CHECK_DELAY_MS,
    SYNTAX_TAGS,
)
from .languages import tag_for


class HighlightMixin:
    # =====================================================================
    # modification, highlighting, syntax check
    # =====================================================================

    def _on_modified(self, doc):
        t = doc.text
        if not t.edit_modified():
            return
        t.edit_modified(False)
        if doc.loading:
            return
        self._set_dirty(doc, True)
        self._schedule_highlight(doc)
        self._schedule_check(doc)
        self._schedule_autosave(doc)
        if doc is self.current and self.find_visible:
            if self._find_job is not None:
                self.root.after_cancel(self._find_job)
            self._find_job = self.root.after(250, lambda: self._find_refresh(move=False))

    def _schedule_highlight(self, doc):
        if doc.hl_job is not None:
            self.root.after_cancel(doc.hl_job)
        doc.hl_job = self.root.after(HIGHLIGHT_DELAY_MS, lambda d=doc: self.highlight(d))

    def highlight(self, doc):
        doc.hl_job = None
        if doc not in self.docs:
            return
        t = doc.text
        src = t.get('1.0', 'end-1c')
        lexer = doc.lexer
        if lexer is None or (not doc.is_python and len(src) > MAX_HIGHLIGHT_SIZE):
            for name in SYNTAX_TAGS:
                t.tag_remove(name, '1.0', 'end')
            return

        css = doc.lang['name'] in ('CSS', 'SCSS', 'HTML')
        ranges = {name: [] for name in SYNTAX_TAGS}
        tokens = list(lexer.get_tokens(src))
        line, col = 1, 0
        for i, (ttype, value) in enumerate(tokens):
            nl = value.count('\n')
            if nl:
                end_line = line + nl
                end_col = len(value) - value.rfind('\n') - 1
            else:
                end_line = line
                end_col = col + len(value)
            tag = tag_for(ttype, value)
            if css:      # CSS lexer marks properties as keywords and selectors oddly
                if ttype is Token.Keyword and '<style' not in value and re.fullmatch(r'-{0,2}[a-z][\w-]*', value) \
                        and i + 1 < len(tokens) and tokens[i + 1][1].lstrip().startswith(':'):
                    tag = 'property'
                elif ttype in (Token.Name.Class, Token.Name.Namespace, Token.Name.Decorator):
                    tag = 'selector'
            if ttype is Token.Punctuation and value in ('<', '>', '/', '</', '/>'):
                if doc.lang['name'] in ('HTML', 'XML'):
                    tag = 'punct'
            if tag == 'variable' and i + 1 < len(tokens) and tokens[i + 1][1] == '(':
                tag = 'function'      # name directly followed by "(" is a call
            if tag:
                ranges[tag].extend((f'{line}.{col}', f'{end_line}.{end_col}'))
            line, col = end_line, end_col

        for name in SYNTAX_TAGS:
            t.tag_remove(name, '1.0', 'end')
            pts = ranges[name]
            for k in range(0, len(pts), 4000):
                t.tag_add(name, *pts[k:k + 4000])

    def _schedule_check(self, doc):
        if doc.check_job is not None:
            self.root.after_cancel(doc.check_job)
        doc.check_job = self.root.after(SYNTAX_CHECK_DELAY_MS, lambda d=doc: self._check_syntax(d))

    def _check_syntax(self, doc):
        doc.check_job = None
        if doc not in self.docs:
            return
        t = doc.text
        t.tag_remove('error_line', '1.0', 'end')
        doc.error = None
        if doc.is_python:
            try:
                ast.parse(t.get('1.0', 'end-1c'))
            except SyntaxError as e:
                line = e.lineno or 1
                doc.error = (line, e.msg)
                t.tag_add('error_line', f'{line}.0', f'{line}.end+1c')
            except (ValueError, RecursionError, MemoryError):
                pass
        elif doc.lang['name'] == 'JSON':
            src = t.get('1.0', 'end-1c')
            # tsconfig/jsconfig and VS Code settings allow comments, so don't flag them
            relaxed = re.match(r'(ts|js)config.*\.json$', doc.name) or '.vscode' in (doc.path or '')
            if src.strip() and not relaxed:
                try:
                    json.loads(src)
                except json.JSONDecodeError as e:
                    doc.error = (e.lineno, e.msg)
                    t.tag_add('error_line', f'{e.lineno}.0', f'{e.lineno}.end+1c')
                except (ValueError, RecursionError, MemoryError):
                    pass
        if doc is self.current:
            self._update_problems()
