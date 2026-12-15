"""One open file: its Text widget and per-file state."""

import os
import tkinter as tk
from tkinter import ttk
from pygments.lexers import get_lexer_by_name

from .config import INDENT, SYNTAX_TAGS, THEME
from .languages import language_for
from .widgets import LineNumbers


class Doc:
    """One open file: its editor widgets and per-file state."""

    def __init__(self, app, path=None, untitled_no=0):
        self.app = app
        self.path = path
        self.untitled_no = untitled_no
        self.dirty = False
        self.hover = False
        self.loading = False
        self.tab = None
        self.hl_job = None
        self.check_job = None
        self.autosave_job = None
        self.error = None   # (line, message) of the first syntax error
        self.indent = INDENT
        self._lexer = (None, None)     # (alias, lexer instance)

        self.frame = tk.Frame(app.editor_stack, bg=THEME['bg'])
        self.text = tk.Text(
            self.frame, wrap='word' if app.wrap_var.get() else 'none',
            undo=True, autoseparators=True, maxundo=-1,
            font=app.font, bg=THEME['bg'], fg=THEME['fg'], insertbackground=THEME['cursor'],
            insertwidth=2, selectbackground=THEME['select_bg'], selectforeground='#ffffff',
            inactiveselectbackground=THEME['select_inactive'],
            relief='flat', bd=0, padx=8, pady=4, highlightthickness=0,
            tabs=(app.font.measure(INDENT),),
        )
        self.gutter = LineNumbers(self.frame, self.text, app.font)
        self.vbar = ttk.Scrollbar(self.frame, orient='vertical', command=self.text.yview)
        self.hbar = ttk.Scrollbar(self.frame, orient='horizontal', command=self.text.xview)
        self.text.configure(yscrollcommand=self._yscroll, xscrollcommand=self.hbar.set)

        self.frame.grid_rowconfigure(0, weight=1)
        self.frame.grid_columnconfigure(1, weight=1)
        self.gutter.grid(row=0, column=0, sticky='ns')
        self.text.grid(row=0, column=1, sticky='nsew')
        self.vbar.grid(row=0, column=2, sticky='ns')
        self.hbar.grid(row=1, column=1, sticky='ew')

        t = self.text
        # Tag creation order = priority (later wins), selection always on top
        t.tag_configure('curline', background=THEME['curline'])
        t.tag_configure('error_line', background=THEME['error_bg'])
        for name in SYNTAX_TAGS:
            t.tag_configure(name, foreground=THEME[name])
        t.tag_configure('find_match', background=THEME['find_match'])
        t.tag_configure('find_current', background=THEME['find_current'])
        t.tag_configure('bracket', background=THEME['bracket'])
        t.tag_raise('sel')

    def _yscroll(self, first, last):
        self.vbar.set(first, last)
        self.gutter.redraw()

    @property
    def name(self):
        if self.path:
            return os.path.basename(self.path)
        return f'Untitled-{self.untitled_no}.py'

    @property
    def is_python(self):
        if not self.path:
            return True
        return self.path.lower().endswith(('.py', '.pyw'))

    @property
    def lang(self):
        return language_for(self.path)

    @property
    def lexer(self):
        alias = self.lang['lexer']
        if alias != self._lexer[0]:
            self._lexer = (alias, get_lexer_by_name(alias, stripnl=False, ensurenl=False)
                           if alias else None)
        return self._lexer[1]

    def set_indent(self, indent):
        self.indent = indent
        width = INDENT if indent == '\t' else indent
        self.text.configure(tabs=(self.app.font.measure(width),))


# ---------- Main application ----------
