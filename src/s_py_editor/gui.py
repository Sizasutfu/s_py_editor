#!/usr/bin/env python3
"""s-py-editor GUI: a desktop (Tkinter) front-end for the editor."""

import os
import re
import sys
import ast
import codecs
import queue
import keyword
import builtins
import subprocess
import tempfile
import textwrap
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, font as tkfont

try:
    import jedi
except ImportError:
    jedi = None

from pygments.lexers.python import PythonLexer
from pygments.token import Token


# ---------- Config ----------

APP_NAME = 's-py-editor'
INDENT = '    '
OUTPUT_MAX_LINES = 5000
SIDEBAR_WIDTH = 240
OUTPUT_HEIGHT = 200             # starting height of the output panel (px)
OUTPUT_MIN_HEIGHT = 60          # smallest the output panel can be dragged to
EDITOR_MIN_HEIGHT = 120         # editor always keeps at least this much
OUTPUT_STEP = 60                # px per click of the ▲ / ▼ buttons or Ctrl+Alt+Up/Down
SASH_WIDTH = 8                  # thickness of the draggable dividers
AUTOCOMPLETE_DELAY_MS = 60      # pause after a keystroke before the popup updates
MAX_BUFFER_WORDS_SIZE = 300_000  # skip scanning the buffer for words above this size

THEME = {
    'bg': '#1e1e2e',
    'fg': '#d4d4e0',
    'panel': '#181825',
    'panel_fg': '#c0c0d0',
    'gutter_bg': '#181825',
    'gutter_fg': '#6c6c8a',
    'select_bg': '#3a4a8a',
    'cursor': '#ffffff',
    'header_bg': '#2e2e5e',
    'status_bg': '#1f3a8a',
    'status_fg': '#ffffff',
    'output_bg': '#1a1a2a',
    'output_fg': '#dddddd',
    'input_fg': '#8fd3ff',      # color of the text you type into the output panel
    'focus_ring': '#4a7aff',    # border shown when the output panel has keyboard focus
    'sash': '#5a5a8a',
    'comment': '#6a9955',
    'string': '#ce9178',
    'number': '#b5cea8',
    'keyword': '#c586c0',
    'builtin': '#4ec9b0',
    'function': '#dcdcaa',
    'class': '#4fc1ff',
    'decorator': '#d7ba7d',
}

TOKEN_TAGS = [
    (Token.Comment, 'comment'),
    (Token.Literal.String, 'string'),
    (Token.Literal.Number, 'number'),
    (Token.Operator.Word, 'keyword'),
    (Token.Keyword, 'keyword'),
    (Token.Name.Builtin, 'builtin'),
    (Token.Name.Function, 'function'),
    (Token.Name.Class, 'class'),
    (Token.Name.Decorator, 'decorator'),
]
SYNTAX_TAGS = sorted({name for _, name in TOKEN_TAGS})

# Always-available completions (used even when Jedi isn't installed)
PYTHON_WORDS = sorted(set(
    keyword.kwlist + [n for n in dir(builtins) if not n.startswith('_')]
))


def tag_for(ttype):
    for base, name in TOKEN_TAGS:
        if ttype in base:
            return name
    return None


# ---------- Code running helpers ----------

# Executed by the child interpreter: compiles under the real file name so
# tracebacks look right, sets __file__, and strips its own frame.
LAUNCHER = r'''
import sys, linecache, traceback
path, display, filevar = sys.argv[1], sys.argv[2], sys.argv[3]
with open(path, 'r', encoding='utf-8') as f:
    src = f.read()
linecache.cache[display] = (len(src), None, src.splitlines(True), display)
g = {'__name__': '__main__'}
if filevar:
    g['__file__'] = filevar
sys.argv = [filevar or display]
try:
    exec(compile(src, display, 'exec'), g)
except SystemExit:
    raise
except BaseException:
    et, ev, tb = sys.exc_info()
    traceback.print_exception(et, ev, tb.tb_next)
    sys.exit(1)
'''


def enclosing_loop(text, line):
    """Innermost for/while loop containing the 1-based line, or None."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return None

    best = None
    for node in ast.walk(tree):
        if isinstance(node, (ast.For, ast.While, ast.AsyncFor)):
            if node.lineno <= line <= node.end_lineno:
                if best is None or (node.end_lineno - node.lineno) <= (best.end_lineno - best.lineno):
                    best = node
    if best is None:
        return None
    lines = text.split('\n')
    segment = '\n'.join(lines[best.lineno - 1:best.end_lineno])
    return textwrap.dedent(segment), best.lineno


# ---------- Line numbers ----------

class LineNumbers(tk.Canvas):
    def __init__(self, master, text_widget, font):
        super().__init__(master, width=40, highlightthickness=0, bd=0, bg=THEME['gutter_bg'])
        self.text = text_widget
        self.font = font

    def redraw(self):
        self.delete('all')
        t = self.text
        last = int(t.index('end-1c').split('.')[0])
        width = self.font.measure('0' * max(3, len(str(last)))) + 16
        if int(self['width']) != width:
            self.config(width=width)

        i = t.index('@0,0')
        while True:
            info = t.dlineinfo(i)
            if info is None:
                break
            y = info[1]
            num = i.split('.')[0]
            self.create_text(width - 8, y, anchor='ne', text=num,
                             font=self.font, fill=THEME['gutter_fg'])
            nxt = t.index(f'{i}+1line')
            if nxt == i:
                break
            i = nxt


# ---------- Main application ----------

class EditorApp:
    def __init__(self, root, start_path=None):
        self.root = root
        self.path = None
        self.dirty = False
        self.tree_root = os.getcwd()

        # running state
        self.proc = None
        self.running = False
        self.stopped = False
        self.out_queue = queue.Queue()
        self.output_label = ''

        # output panel size state
        self.output_height = OUTPUT_HEIGHT   # remembered between hide/show
        self.output_maximized = False
        self._restore_sash_y = None

        # completion state
        self.comp_items = []
        self.comp_visible = False
        self.comp_navigated = False   # True once the user used Up/Down in the popup
        self._comp_job = None
        self._jedi_error_shown = False
        self._jedi_tip_shown = False

        # tree state
        self.node_path = {}
        self.path_node = {}
        self.open_dirs = set()

        self._hl_job = None

        self._build_fonts()
        self._build_style()
        self._build_ui()
        self._build_menu()
        self._bind_keys()

        if start_path:
            if os.path.isdir(start_path):
                self.tree_root = os.path.abspath(start_path)
            elif os.path.isfile(start_path):
                self.tree_root = os.path.dirname(os.path.abspath(start_path)) or self.tree_root
                self.load_file(start_path)
            else:
                # Opening a name that doesn't exist yet: new file with that name
                self.path = os.path.abspath(start_path)

        self.refresh_tree()
        self.update_title()
        self.root.protocol('WM_DELETE_WINDOW', self.quit)
        self.root.after(40, self._poll_output)
        self.text.focus_set()

    # ----- setup -----

    def _build_fonts(self):
        families = set(tkfont.families())
        family = 'Courier'
        for fam in ('Cascadia Code', 'Consolas', 'Menlo', 'DejaVu Sans Mono', 'Courier New'):
            if fam in families:
                family = fam
                break
        self.font = tkfont.Font(family=family, size=12)

    def _build_style(self):
        style = ttk.Style(self.root)
        try:
            style.theme_use('clam')
        except tk.TclError:
            pass
        style.configure('Treeview', background=THEME['panel'], foreground=THEME['panel_fg'],
                        fieldbackground=THEME['panel'], borderwidth=0, rowheight=22)
        style.map('Treeview', background=[('selected', THEME['select_bg'])],
                  foreground=[('selected', '#ffffff')])
        for orient in ('Vertical', 'Horizontal'):
            style.configure(f'{orient}.TScrollbar', background=THEME['sash'],
                            troughcolor=THEME['panel'], bordercolor=THEME['panel'],
                            arrowcolor=THEME['panel_fg'])
        style.configure('Header.TLabel', background=THEME['header_bg'], foreground='#ffffff',
                        padding=(8, 3))
        style.configure('Header.TButton', padding=(8, 1))
        style.configure('HeaderSmall.TButton', padding=(4, 1))

    def _build_ui(self):
        self.root.geometry('1100x720')
        self.root.configure(bg=THEME['bg'])

        # status bar (bottom)
        status = tk.Frame(self.root, bg=THEME['status_bg'])
        status.pack(side='bottom', fill='x')
        self.status_msg = tk.Label(status, text='Ready', anchor='w', bg=THEME['status_bg'],
                                   fg=THEME['status_fg'], padx=8)
        self.status_msg.pack(side='left', fill='x', expand=True)
        self.status_pos = tk.Label(status, text='Ln 1, Col 1', bg=THEME['status_bg'],
                                   fg=THEME['status_fg'], padx=8)
        self.status_pos.pack(side='right')

        # horizontal split: sidebar | right
        self.hpane = tk.PanedWindow(
            self.root, orient='horizontal', sashwidth=SASH_WIDTH, sashrelief='flat',
            sashcursor='sb_h_double_arrow', bg=THEME['sash'], bd=0, opaqueresize=True,
        )
        self.hpane.pack(fill='both', expand=True)

        # sidebar
        self.sidebar = tk.Frame(self.hpane, bg=THEME['panel'])
        self.tree = ttk.Treeview(self.sidebar, show='tree', selectmode='browse')
        tree_scroll = ttk.Scrollbar(self.sidebar, orient='vertical', command=self.tree.yview)
        self.tree.configure(yscrollcommand=tree_scroll.set)
        tree_scroll.pack(side='right', fill='y')
        self.tree.pack(side='left', fill='both', expand=True)
        self.tree.bind('<<TreeviewOpen>>', self._on_tree_open)
        self.tree.bind('<<TreeviewClose>>', self._on_tree_close)
        self.tree.bind('<Double-1>', self._on_tree_double)
        self.tree.bind('<Return>', self._on_tree_double)

        # right side: editor over output
        self.right = tk.Frame(self.hpane, bg=THEME['bg'])
        self.vpane = tk.PanedWindow(
            self.right, orient='vertical', sashwidth=SASH_WIDTH, sashrelief='flat',
            sashcursor='sb_v_double_arrow', bg=THEME['sash'], bd=0, opaqueresize=True,
        )
        self.vpane.pack(fill='both', expand=True)

        # editor
        self.editor_frame = tk.Frame(self.vpane, bg=THEME['bg'])
        self.text = tk.Text(
            self.editor_frame, wrap='none', undo=True, autoseparators=True, maxundo=-1,
            font=self.font, bg=THEME['bg'], fg=THEME['fg'], insertbackground=THEME['cursor'],
            selectbackground=THEME['select_bg'], selectforeground='#ffffff',
            relief='flat', bd=0, padx=6, pady=4, highlightthickness=0,
            tabs=(self.font.measure(INDENT),),
        )
        self.gutter = LineNumbers(self.editor_frame, self.text, self.font)
        self.vbar = ttk.Scrollbar(self.editor_frame, orient='vertical', command=self.text.yview)
        self.hbar = ttk.Scrollbar(self.editor_frame, orient='horizontal', command=self.text.xview)
        self.text.configure(yscrollcommand=self._on_yscroll, xscrollcommand=self.hbar.set)

        self.editor_frame.grid_rowconfigure(0, weight=1)
        self.editor_frame.grid_columnconfigure(1, weight=1)
        self.gutter.grid(row=0, column=0, sticky='ns')
        self.text.grid(row=0, column=1, sticky='nsew')
        self.vbar.grid(row=0, column=2, sticky='ns')
        self.hbar.grid(row=1, column=1, sticky='ew')

        for name in SYNTAX_TAGS:
            self.text.tag_configure(name, foreground=THEME[name])
        self.text.tag_raise('sel')

        # completion popup (a Listbox living inside the text widget)
        self.comp_list = tk.Listbox(
            self.text, height=8, width=34, font=self.font, activestyle='none',
            bg=THEME['panel'], fg=THEME['panel_fg'], selectbackground=THEME['select_bg'],
            selectforeground='#ffffff', relief='solid', bd=1, exportselection=False,
            takefocus=0,
        )
        # Handle clicks ourselves so the editor never loses focus
        self.comp_list.bind('<Button-1>', self._on_comp_click)

        # output panel
        self.out_frame = tk.Frame(self.vpane, bg=THEME['output_bg'])
        self.out_header = tk.Frame(self.out_frame, bg=THEME['header_bg'], cursor='sb_v_double_arrow')
        self.out_header.pack(fill='x')
        self.out_title = ttk.Label(self.out_header, text=' output ', style='Header.TLabel',
                                   cursor='sb_v_double_arrow')
        self.out_title.pack(side='left')

        ttk.Button(self.out_header, text='Clear', style='Header.TButton',
                   command=self.clear_output).pack(side='right', padx=(0, 6), pady=2)
        ttk.Button(self.out_header, text='Stop (F6)', style='Header.TButton',
                   command=self.request_stop).pack(side='right', padx=4, pady=2)
        self.max_btn = ttk.Button(self.out_header, text='Max', width=7, style='HeaderSmall.TButton',
                                  command=self.toggle_maximize_output)
        self.max_btn.pack(side='right', padx=4, pady=2)
        ttk.Button(self.out_header, text='\u25BC', width=3, style='HeaderSmall.TButton',
                   command=lambda: self.resize_output(-OUTPUT_STEP)).pack(side='right', padx=1, pady=2)
        ttk.Button(self.out_header, text='\u25B2', width=3, style='HeaderSmall.TButton',
                   command=lambda: self.resize_output(OUTPUT_STEP)).pack(side='right', padx=1, pady=2)

        # Drag the header bar to resize; double-click it to maximize / restore
        for w in (self.out_header, self.out_title):
            w.bind('<B1-Motion>', self._drag_output)
            w.bind('<Double-Button-1>', lambda e: self.toggle_maximize_output())

        self.output = tk.Text(
            self.out_frame, wrap='char', state='disabled', font=self.font,
            bg=THEME['output_bg'], fg=THEME['output_fg'], relief='flat', bd=0,
            padx=6, pady=4, selectbackground=THEME['select_bg'], selectforeground='#ffffff',
            # thin ring that lights up when the panel has keyboard focus (so you know
            # your typing goes to the running script)
            highlightthickness=1, highlightbackground=THEME['output_bg'],
            highlightcolor=THEME['focus_ring'],
        )
        self.output.tag_configure('input', foreground=THEME['input_fg'])
        out_scroll = ttk.Scrollbar(self.out_frame, orient='vertical', command=self.output.yview)
        self.output.configure(yscrollcommand=out_scroll.set)
        out_scroll.pack(side='right', fill='y')
        self.output.pack(side='left', fill='both', expand=True)

        # Console input: 'input_start' marks where the line being typed begins.
        # Left gravity so characters typed right at the mark land after it.
        self.output.mark_set('input_start', '1.0')
        self.output.mark_gravity('input_start', 'left')
        self.output.bind('<Key>', self._on_output_key)
        self.output.bind('<<Paste>>', self._on_output_paste)
        self.output.bind('<Button-1>', lambda e: self.output.focus_set(), add='+')

        self.vpane.add(self.editor_frame, stretch='always', minsize=EDITOR_MIN_HEIGHT)
        self.hpane.add(self.sidebar, width=SIDEBAR_WIDTH, minsize=120, stretch='never')
        self.hpane.add(self.right, stretch='always', minsize=300)

        self.output_visible = False
        self.sidebar_visible = True

    def _build_menu(self):
        m = tk.Menu(self.root)
        self.root.config(menu=m)

        f = tk.Menu(m, tearoff=False)
        f.add_command(label='New', accelerator='Ctrl+N', command=self.new_file)
        f.add_command(label='Open...', accelerator='Ctrl+O', command=self.open_dialog)
        f.add_command(label='Open Folder...', command=self.open_folder)
        f.add_separator()
        f.add_command(label='Save', accelerator='Ctrl+S', command=self.save)
        f.add_command(label='Save As...', accelerator='Ctrl+Shift+S', command=self.save_as)
        f.add_separator()
        f.add_command(label='Quit', accelerator='Ctrl+Q', command=self.quit)
        m.add_cascade(label='File', menu=f)

        e = tk.Menu(m, tearoff=False)
        e.add_command(label='Undo', accelerator='Ctrl+Z', command=self.undo)
        e.add_command(label='Redo', accelerator='Ctrl+Y', command=self.redo)
        e.add_separator()
        e.add_command(label='Cut', accelerator='Ctrl+X', command=lambda: self.text.event_generate('<<Cut>>'))
        e.add_command(label='Copy', accelerator='Ctrl+C', command=lambda: self.text.event_generate('<<Copy>>'))
        e.add_command(label='Paste', accelerator='Ctrl+V', command=lambda: self.text.event_generate('<<Paste>>'))
        e.add_command(label='Select All', accelerator='Ctrl+A', command=self.select_all)
        e.add_separator()
        e.add_command(label='Toggle Comment', accelerator='Ctrl+/', command=self.toggle_comment)
        e.add_command(label='Autocomplete', accelerator='Ctrl+Space', command=self.show_completions)
        e.add_separator()
        e.add_command(label='Zoom In', accelerator='Ctrl++', command=lambda: self.zoom(1))
        e.add_command(label='Zoom Out', accelerator='Ctrl+-', command=lambda: self.zoom(-1))
        e.add_command(label='Reset Zoom', accelerator='Ctrl+0', command=lambda: self.zoom(0))
        m.add_cascade(label='Edit', menu=e)

        r = tk.Menu(m, tearoff=False)
        r.add_command(label='Run', accelerator='F5', command=self.run_current)
        r.add_command(label='Stop', accelerator='F6', command=self.request_stop)
        r.add_command(label='Clear Output', command=self.clear_output)
        r.add_separator()
        r.add_command(label='Send EOF to Script', accelerator='Ctrl+D (in output)', command=self._send_eof)
        m.add_cascade(label='Run', menu=r)

        v = tk.Menu(m, tearoff=False)
        v.add_command(label='Toggle Sidebar', accelerator='Ctrl+B', command=self.toggle_sidebar)
        v.add_command(label='Toggle Output', accelerator='Ctrl+E', command=self.toggle_output)
        v.add_separator()
        v.add_command(label='Grow Output', accelerator='Ctrl+Alt+Up',
                      command=lambda: self.resize_output(OUTPUT_STEP))
        v.add_command(label='Shrink Output', accelerator='Ctrl+Alt+Down',
                      command=lambda: self.resize_output(-OUTPUT_STEP))
        v.add_command(label='Maximize / Restore Output', command=self.toggle_maximize_output)
        m.add_cascade(label='View', menu=v)

    def _bind_keys(self):
        r, t = self.root, self.text

        r.bind('<F5>', lambda e: (self.run_current(), 'break')[1])
        r.bind('<Control-r>', lambda e: (self.run_current(), 'break')[1])
        r.bind('<F6>', lambda e: (self.request_stop(), 'break')[1])
        r.bind('<Control-s>', lambda e: (self.save(), 'break')[1])
        r.bind('<Control-S>', lambda e: (self.save_as(), 'break')[1])
        r.bind('<Control-o>', lambda e: (self.open_dialog(), 'break')[1])
        r.bind('<Control-n>', lambda e: (self.new_file(), 'break')[1])
        r.bind('<Control-q>', lambda e: (self.quit(), 'break')[1])
        r.bind('<Control-e>', lambda e: (self.toggle_output(), 'break')[1])
        r.bind('<Control-b>', lambda e: (self.toggle_sidebar(), 'break')[1])

        t.bind('<Control-a>', lambda e: (self.select_all(), 'break')[1])
        t.bind('<Control-z>', lambda e: (self.undo(), 'break')[1])
        t.bind('<Control-y>', lambda e: (self.redo(), 'break')[1])
        t.bind('<Control-slash>', lambda e: (self.toggle_comment(), 'break')[1])
        t.bind('<Control-space>', lambda e: (self.show_completions(), 'break')[1])

        # Resize the output panel from the keyboard (bound on the text widget with
        # 'break' so Tk's own Ctrl+Up/Down paragraph movement doesn't also run)
        t.bind('<Control-Alt-Up>', lambda e: (self.resize_output(OUTPUT_STEP), 'break')[1])
        t.bind('<Control-Alt-Down>', lambda e: (self.resize_output(-OUTPUT_STEP), 'break')[1])

        t.bind('<Return>', self._on_return)
        t.bind('<Tab>', self._on_tab)
        t.bind('<Up>', self._on_up)
        t.bind('<Down>', self._on_down)
        t.bind('<Escape>', self._on_escape)
        for seq in ('<Shift-Tab>', '<ISO_Left_Tab>'):
            try:
                t.bind(seq, self._on_shift_tab)
            except tk.TclError:
                pass

        t.bind('<KeyRelease>', self._on_key_release)
        t.bind('<ButtonRelease-1>', self._on_click)
        t.bind('<MouseWheel>', lambda e: self.root.after_idle(self.gutter.redraw), add='+')
        t.bind('<<Modified>>', self._on_modified)
        t.bind('<Configure>', lambda e: self.root.after_idle(self.gutter.redraw))
        t.bind('<FocusOut>', lambda e: self.hide_completions())

        # zoom
        t.bind('<Control-MouseWheel>', self._on_ctrl_wheel)
        t.bind('<Control-Button-4>', lambda e: self.zoom(1))
        t.bind('<Control-Button-5>', lambda e: self.zoom(-1))
        for seq in ('<Control-equal>', '<Control-plus>'):
            t.bind(seq, lambda e: (self.zoom(1), 'break')[1])
        t.bind('<Control-minus>', lambda e: (self.zoom(-1), 'break')[1])
        t.bind('<Control-0>', lambda e: (self.zoom(0), 'break')[1])

    # ----- small helpers -----

    def set_status(self, msg):
        self.status_msg.config(text=msg)

    def update_title(self):
        name = os.path.basename(self.path) if self.path else 'untitled'
        mark = '*' if self.dirty else ''
        self.root.title(f'{name}{mark} - {APP_NAME}')

    def update_cursor_pos(self):
        line, col = self.text.index('insert').split('.')
        self.status_pos.config(text=f'Ln {line}, Col {int(col) + 1}')

    def _on_yscroll(self, first, last):
        self.vbar.set(first, last)
        self.gutter.redraw()

    def _on_modified(self, _e=None):
        if not self.text.edit_modified():
            return
        self.dirty = True
        self.update_title()
        self.text.edit_modified(False)

    def _schedule_highlight(self):
        if self._hl_job is not None:
            self.root.after_cancel(self._hl_job)
        self._hl_job = self.root.after(120, self.highlight)

    def selected_lines(self):
        t = self.text
        if t.tag_ranges('sel'):
            first = int(t.index('sel.first').split('.')[0])
            last_idx = t.index('sel.last')
            last = int(last_idx.split('.')[0])
            if last_idx.endswith('.0') and last > first:
                last -= 1
            return first, last
        line = int(t.index('insert').split('.')[0])
        return line, line

    # ----- syntax highlighting -----

    def highlight(self):
        self._hl_job = None
        t = self.text
        src = t.get('1.0', 'end-1c')
        for name in SYNTAX_TAGS:
            t.tag_remove(name, '1.0', 'end')

        line, col = 1, 0
        for ttype, value in PythonLexer().get_tokens(src):
            nl = value.count('\n')
            if nl:
                end_line = line + nl
                end_col = len(value) - value.rfind('\n') - 1
            else:
                end_line = line
                end_col = col + len(value)
            tag = tag_for(ttype)
            if tag:
                t.tag_add(tag, f'{line}.{col}', f'{end_line}.{end_col}')
            line, col = end_line, end_col

    # ----- editing behaviour -----

    def _on_return(self, event):
        # Enter only accepts a suggestion if you picked one with Up/Down;
        # otherwise it's a normal newline (so typing `x = p` + Enter still works).
        if self.comp_visible and self.comp_navigated:
            self._accept_completion()
            return 'break'
        self.hide_completions()

        t = self.text
        if t.tag_ranges('sel'):
            t.delete('sel.first', 'sel.last')
        before = t.get('insert linestart', 'insert')
        indent = before[:len(before) - len(before.lstrip(' \t'))]
        if before.rstrip().endswith(':'):
            indent += INDENT
        t.insert('insert', '\n' + indent)
        t.see('insert')
        return 'break'

    def _on_tab(self, event):
        if self.comp_visible:
            self._accept_completion()
            return 'break'
        t = self.text
        first, last = self.selected_lines()
        if t.tag_ranges('sel') and first != last:
            t.edit_separator()
            for ln in range(first, last + 1):
                t.insert(f'{ln}.0', INDENT)
            t.edit_separator()
        else:
            if t.tag_ranges('sel'):
                t.delete('sel.first', 'sel.last')
            t.insert('insert', INDENT)
        return 'break'

    def _on_shift_tab(self, event):
        t = self.text
        first, last = self.selected_lines()
        t.edit_separator()
        for ln in range(first, last + 1):
            line = t.get(f'{ln}.0', f'{ln}.end')
            if line.startswith('\t'):
                n = 1
            else:
                n = min(len(INDENT), len(line) - len(line.lstrip(' ')))
            if n:
                t.delete(f'{ln}.0', f'{ln}.{n}')
        t.edit_separator()
        return 'break'

    def toggle_comment(self):
        t = self.text
        first, last = self.selected_lines()
        lines = {ln: t.get(f'{ln}.0', f'{ln}.end') for ln in range(first, last + 1)}
        non_blank = [s for s in lines.values() if s.strip()]
        uncomment = bool(non_blank) and all(s.lstrip().startswith('#') for s in non_blank)

        t.edit_separator()
        for ln, s in lines.items():
            if not s.strip():
                continue
            stripped = s.lstrip()
            lead = len(s) - len(stripped)
            if uncomment:
                n = 2 if stripped.startswith('# ') else 1
                t.delete(f'{ln}.{lead}', f'{ln}.{lead + n}')
            else:
                t.insert(f'{ln}.{lead}', '# ')
        t.edit_separator()
        self._schedule_highlight()

    def select_all(self):
        self.text.tag_add('sel', '1.0', 'end-1c')
        self.text.mark_set('insert', 'end-1c')

    def undo(self):
        try:
            self.text.edit_undo()
        except tk.TclError:
            self.set_status('Nothing to undo')
        self._schedule_highlight()

    def redo(self):
        try:
            self.text.edit_redo()
        except tk.TclError:
            self.set_status('Nothing to redo')
        self._schedule_highlight()

    def zoom(self, delta):
        size = 12 if delta == 0 else max(6, min(48, self.font.cget('size') + delta))
        self.font.configure(size=size)
        self.text.configure(tabs=(self.font.measure(INDENT),))
        self.gutter.redraw()

    def _on_ctrl_wheel(self, event):
        self.zoom(1 if event.delta > 0 else -1)
        return 'break'

    def _on_click(self, event):
        self.hide_completions()
        self.update_cursor_pos()
        self.root.after_idle(self.gutter.redraw)

    _IGNORED_KEYS = {
        'Up', 'Down', 'Return', 'Tab', 'Escape', 'Shift_L', 'Shift_R', 'Control_L',
        'Control_R', 'Alt_L', 'Alt_R', 'Caps_Lock', 'ISO_Left_Tab',
    }
    _CURSOR_KEYS = {'Left', 'Right', 'Home', 'End', 'Prior', 'Next'}

    def _on_key_release(self, event):
        self.update_cursor_pos()
        self.root.after_idle(self.gutter.redraw)

        if event.keysym in self._IGNORED_KEYS:
            return
        # Ctrl+<key> shortcuts (e.g. Ctrl+Space) must not close/reopen the popup
        if event.state & 0x4:
            return

        self._schedule_highlight()

        if event.keysym in self._CURSOR_KEYS:
            self.hide_completions()
            return

        ch = event.char
        typed_word_char = bool(ch) and (ch.isalnum() or ch == '_')
        if typed_word_char or ch == '.' or (event.keysym == 'BackSpace' and self.comp_visible):
            self._schedule_completion()
        else:
            self.hide_completions()

    # ----- autocomplete (updates as you type) -----

    def _schedule_completion(self):
        if self._comp_job is not None:
            self.root.after_cancel(self._comp_job)
        self._comp_job = self.root.after(
            AUTOCOMPLETE_DELAY_MS, lambda: self.show_completions(force=False)
        )

    def show_completions(self, force=True):
        """Show suggestions for the word at the cursor.

        force=True  : Ctrl+Space / menu, shows even with nothing typed yet.
        force=False : automatic while typing, needs at least one typed character
                      (or a '.' for attribute completion).
        """
        self._comp_job = None
        t = self.text
        line, col = (int(x) for x in t.index('insert').split('.'))
        before = t.get('insert linestart', 'insert')

        # No popups inside comments
        if '#' in before:
            self.hide_completions()
            return

        m = re.search(r'\w+$', before)
        word = m.group() if m else ''
        if word and word[0].isdigit():       # typing a number
            self.hide_completions()
            return
        prev = before[len(before) - len(word) - 1] if len(before) > len(word) else ''
        after_dot = prev == '.'

        if not force and not word and not after_dot:
            self.hide_completions()
            return

        items = []
        seen = set()

        # 1) Jedi: context-aware (modules, attributes, your own functions...)
        if jedi is not None:
            try:
                script = jedi.Script(t.get('1.0', 'end-1c'), path=self.path)
                for c in script.complete(line, col):
                    if c.name not in seen and c.name != word:
                        seen.add(c.name)
                        items.append((c.name, c.get_completion_prefix_length()))
            except Exception as e:
                if not self._jedi_error_shown:
                    self._jedi_error_shown = True
                    self.set_status(f'Jedi error: {type(e).__name__}: {e}')
        elif force and not self._jedi_tip_shown:
            self._jedi_tip_shown = True
            self.set_status('Tip: pip install jedi for smarter completions')

        # 2) Keywords, builtins and words from this file (never after a '.')
        if word and not after_dot:
            low = word.lower()
            candidates = list(PYTHON_WORDS)
            src = t.get('1.0', 'end-1c')
            if len(src) <= MAX_BUFFER_WORDS_SIZE:
                candidates += sorted(set(re.findall(r'[A-Za-z_]\w{2,}', src)))
            for name in candidates:
                if name in seen or name == word:
                    continue
                if name.lower().startswith(low):
                    seen.add(name)
                    items.append((name, len(word)))

        if not items:
            self.hide_completions()
            return

        self.comp_items = items[:200]
        self.comp_navigated = False
        self.comp_list.delete(0, 'end')
        for name, _ in self.comp_items:
            self.comp_list.insert('end', name)
        self.comp_list.selection_clear(0, 'end')
        self.comp_list.selection_set(0)
        self.comp_list.activate(0)
        self.comp_list.see(0)

        # Position under the start of the word (or above it if there's no room below)
        bbox = t.bbox(f'insert-{len(word)}c')
        if not bbox:
            self.hide_completions()
            return
        x, y, _, h = bbox
        rows = min(8, len(self.comp_items))
        self.comp_list.config(height=rows)
        popup_h = rows * self.font.metrics('linespace') + 6
        if y + h + popup_h > t.winfo_height() and y - popup_h > 0:
            py = y - popup_h
        else:
            py = y + h
        self.comp_list.place(x=x, y=py)
        self.comp_list.lift()
        self.comp_visible = True

    def hide_completions(self):
        if self._comp_job is not None:
            self.root.after_cancel(self._comp_job)
            self._comp_job = None
        if self.comp_visible:
            self.comp_list.place_forget()
            self.comp_visible = False

    def _move_completion(self, step):
        sel = self.comp_list.curselection()
        idx = sel[0] if sel else 0
        idx = max(0, min(len(self.comp_items) - 1, idx + step))
        self.comp_list.selection_clear(0, 'end')
        self.comp_list.selection_set(idx)
        self.comp_list.activate(idx)
        self.comp_list.see(idx)
        self.comp_navigated = True

    def _on_up(self, event):
        if self.comp_visible:
            self._move_completion(-1)
            return 'break'

    def _on_down(self, event):
        if self.comp_visible:
            self._move_completion(1)
            return 'break'

    def _on_escape(self, event):
        if self.comp_visible:
            self.hide_completions()
            return 'break'

    def _on_comp_click(self, event):
        idx = self.comp_list.nearest(event.y)
        self.comp_list.selection_clear(0, 'end')
        self.comp_list.selection_set(idx)
        self._accept_completion()
        return 'break'

    def _accept_completion(self):
        sel = self.comp_list.curselection()
        if not sel:
            self.hide_completions()
            return
        name, prefix_len = self.comp_items[sel[0]]
        t = self.text
        if prefix_len:
            t.delete(f'insert-{prefix_len}c', 'insert')
        t.insert('insert', name)
        self.hide_completions()
        self._schedule_highlight()
        t.focus_set()

    # ----- files -----

    def load_file(self, path):
        try:
            with open(path, 'r', encoding='utf-8') as f:
                content = f.read()
        except Exception as e:
            messagebox.showerror('Open failed', f'{path}\n\n{e}')
            return False

        t = self.text
        t.delete('1.0', 'end')
        t.insert('1.0', content)
        t.edit_modified(False)
        t.edit_reset()
        t.mark_set('insert', '1.0')
        t.see('1.0')

        self.path = os.path.abspath(path)
        self.dirty = False
        self.update_title()
        self.highlight()
        self.gutter.redraw()
        self.update_cursor_pos()
        self.set_status(f'Opened {os.path.basename(path)}')
        return True

    def confirm_discard(self):
        """True if it's OK to throw away the current buffer."""
        if not self.dirty:
            return True
        name = os.path.basename(self.path) if self.path else 'untitled'
        answer = messagebox.askyesnocancel('Unsaved changes', f'Save changes to {name}?')
        if answer is None:
            return False
        if answer:
            return self.save()
        return True

    def new_file(self):
        if not self.confirm_discard():
            return
        t = self.text
        t.delete('1.0', 'end')
        t.edit_modified(False)
        t.edit_reset()
        self.path = None
        self.dirty = False
        self.update_title()
        self.highlight()
        self.gutter.redraw()
        self.set_status('New file')

    def open_dialog(self):
        if not self.confirm_discard():
            return
        path = filedialog.askopenfilename(
            initialdir=self.tree_root,
            filetypes=[('Python files', '*.py *.pyw'), ('All files', '*.*')],
        )
        if path:
            self.load_file(path)

    def open_folder(self):
        folder = filedialog.askdirectory(initialdir=self.tree_root)
        if folder:
            self.tree_root = os.path.abspath(folder)
            self.open_dirs.clear()
            self.refresh_tree()
            self.set_status(f'Folder: {self.tree_root}')

    def save(self):
        if not self.path:
            return self.save_as()
        return self._write(self.path)

    def save_as(self):
        initial = os.path.basename(self.path) if self.path else 'untitled.py'
        path = filedialog.asksaveasfilename(
            initialdir=self.tree_root, initialfile=initial, defaultextension='.py',
            filetypes=[('Python files', '*.py'), ('All files', '*.*')],
        )
        if not path:
            return False
        return self._write(path)

    def _write(self, path):
        tmp_path = path + '.tmp~'
        try:
            # Atomic save: write a temp file, then swap it in
            with open(tmp_path, 'w', encoding='utf-8') as f:
                f.write(self.text.get('1.0', 'end-1c'))
            os.replace(tmp_path, path)
        except Exception as e:
            try:
                os.remove(tmp_path)
            except OSError:
                pass
            messagebox.showerror('Save failed', f'{path}\n\n{e}')
            return False

        self.path = os.path.abspath(path)
        self.dirty = False
        self.text.edit_modified(False)
        self.update_title()
        self.set_status(f'Saved to {self.path}')
        self.refresh_tree()
        return True

    # ----- sidebar tree -----

    def refresh_tree(self):
        self.tree.delete(*self.tree.get_children())
        self.node_path.clear()
        self.path_node.clear()

        root_node = self.tree.insert('', 'end', text=f' {os.path.basename(self.tree_root) or self.tree_root}',
                                     open=True)
        self.node_path[root_node] = self.tree_root
        self.path_node[self.tree_root] = root_node
        self._populate(root_node)

        for path in sorted(self.open_dirs, key=len):
            node = self.path_node.get(path)
            if node:
                self._populate(node)
                self.tree.item(node, open=True)

    def _populate(self, node):
        self.tree.delete(*self.tree.get_children(node))
        path = self.node_path[node]
        try:
            entries = [e for e in os.listdir(path) if not e.startswith('.') and e != '__pycache__']
        except OSError:
            return
        entries.sort(key=lambda n: (not os.path.isdir(os.path.join(path, n)), n.lower()))
        for name in entries:
            full = os.path.join(path, name)
            if os.path.isdir(full):
                child = self.tree.insert(node, 'end', text=f' \u25B8 {name}')
                self.tree.insert(child, 'end')  # dummy so the expand arrow shows
            else:
                child = self.tree.insert(node, 'end', text=f'   {name}')
            self.node_path[child] = full
            self.path_node[full] = child

    def _on_tree_open(self, _e):
        node = self.tree.focus()
        path = self.node_path.get(node)
        if path and os.path.isdir(path):
            self.open_dirs.add(path)
            self._populate(node)

    def _on_tree_close(self, _e):
        node = self.tree.focus()
        path = self.node_path.get(node)
        if path:
            self.open_dirs.discard(path)

    def _on_tree_double(self, event):
        node = self.tree.identify_row(event.y) if event.type == tk.EventType.ButtonPress else self.tree.focus()
        path = self.node_path.get(node)
        if path and os.path.isfile(path):
            if self.confirm_discard():
                self.load_file(path)
            return 'break'

    # ----- view toggles + output panel sizing -----

    def toggle_output(self):
        self.show_output(not self.output_visible)

    def show_output(self, show=True):
        if show and not self.output_visible:
            # Reopen at the height you last had it
            self.vpane.add(self.out_frame, height=self.output_height,
                           minsize=OUTPUT_MIN_HEIGHT, stretch='never')
            self.output_visible = True
        elif not show and self.output_visible:
            # Remember the height (unless it was maximized, then keep the earlier one)
            if not self.output_maximized:
                self.root.update_idletasks()
                h = self.out_frame.winfo_height()
                if h > OUTPUT_MIN_HEIGHT:
                    self.output_height = h
            self.vpane.forget(self.out_frame)
            self.output_visible = False
            self.output_maximized = False
            self.max_btn.config(text='Max')
        self.root.after_idle(self.gutter.redraw)

    def _set_sash_y(self, y):
        """Move the editor/output divider so it sits y pixels from the top of the pane."""
        total = self.vpane.winfo_height()
        y = max(EDITOR_MIN_HEIGHT, min(total - OUTPUT_MIN_HEIGHT - SASH_WIDTH, int(y)))
        try:
            self.vpane.sash_place(0, 0, y)
        except tk.TclError:
            pass
        self.root.after_idle(self.gutter.redraw)

    def _drag_output(self, event):
        """Dragging the output header bar moves the divider."""
        if not self.output_visible:
            return
        self.output_maximized = False
        self.max_btn.config(text='Max')
        self._set_sash_y(event.y_root - self.vpane.winfo_rooty())

    def resize_output(self, delta):
        """delta > 0 makes the output panel taller, delta < 0 shorter."""
        if not self.output_visible:
            self.show_output(True)
            return
        self.root.update_idletasks()
        _, y = self.vpane.sash_coord(0)
        self.output_maximized = False
        self.max_btn.config(text='Max')
        self._set_sash_y(y - delta)

    def toggle_maximize_output(self):
        if not self.output_visible:
            self.show_output(True)
        self.root.update_idletasks()
        if not self.output_maximized:
            _, y = self.vpane.sash_coord(0)
            self._restore_sash_y = y
            self._set_sash_y(0)              # clamps to the editor's minimum height
            self.output_maximized = True
            self.max_btn.config(text='Restore')
        else:
            if self._restore_sash_y is not None:
                self._set_sash_y(self._restore_sash_y)
            else:
                self._set_sash_y(self.vpane.winfo_height() - self.output_height)
            self.output_maximized = False
            self.max_btn.config(text='Max')

    def toggle_sidebar(self):
        if self.sidebar_visible:
            self.hpane.forget(self.sidebar)
        else:
            self.hpane.add(self.sidebar, before=self.right, width=SIDEBAR_WIDTH,
                           minsize=120, stretch='never')
        self.sidebar_visible = not self.sidebar_visible
        self.root.after_idle(self.gutter.redraw)

    # ----- output panel: text + console input -----

    def clear_output(self):
        o = self.output
        o.config(state='normal')
        o.delete('1.0', 'end')
        o.mark_set('input_start', '1.0')
        o.config(state='disabled')

    def _append_output(self, s):
        """Program output goes in at 'input_start', i.e. above whatever you're typing."""
        o = self.output
        at_bottom = o.yview()[1] >= 0.999
        o.config(state='normal')
        pos = o.index('input_start')
        o.insert(pos, s)
        o.mark_set('input_start', f'{pos}+{len(s)}c')
        lines = int(o.index('end-1c').split('.')[0])
        if lines > OUTPUT_MAX_LINES:
            o.delete('1.0', f'{lines - OUTPUT_MAX_LINES}.0')
        o.config(state='disabled')
        if at_bottom:
            o.see('end')

    def _send_to_process(self, data):
        proc = self.proc
        if proc is None or proc.stdin is None:
            return False
        try:
            proc.stdin.write(data.encode('utf-8'))
            proc.stdin.flush()
            return True
        except (OSError, ValueError):
            return False

    def _input_insert(self, s):
        o = self.output
        o.config(state='normal')
        o.insert('end-1c', s, 'input')
        o.config(state='disabled')
        o.see('end')

    def _input_backspace(self):
        o = self.output
        if o.compare('end-1c', '>', 'input_start'):
            o.config(state='normal')
            o.delete('end-2c', 'end-1c')
            o.config(state='disabled')

    def _submit_input(self):
        """Enter: send the typed line to the script and start a fresh line."""
        o = self.output
        line = o.get('input_start', 'end-1c')
        o.config(state='normal')
        o.insert('end-1c', '\n')
        o.mark_set('input_start', 'end-1c')
        o.config(state='disabled')
        o.see('end')
        if not self._send_to_process(line + '\n'):
            self.set_status('Script is not accepting input (it may have closed stdin or exited)')

    def _send_eof(self):
        proc = self.proc
        if self.running and proc is not None and proc.stdin is not None:
            try:
                proc.stdin.close()
            except OSError:
                pass
            self.set_status('Sent EOF: the script now sees end of input')
        else:
            self.set_status('Nothing running')

    def _input_insert_text(self, text):
        text = text.replace('\r\n', '\n').replace('\r', '\n')
        parts = text.split('\n')
        for i, part in enumerate(parts):
            part = ''.join(ch for ch in part if ch.isprintable())
            if part:
                self._input_insert(part)
            if i < len(parts) - 1:
                self._submit_input()

    def _on_output_key(self, event):
        # When nothing is running the panel is just read-only text
        # (select + Ctrl+C still work because we return None for them).
        if not self.running:
            return None

        ks, ch = event.keysym, event.char
        if ks in ('Return', 'KP_Enter'):
            self._submit_input()
            return 'break'
        if ks == 'BackSpace':
            self._input_backspace()
            return 'break'
        if ch == '\x04':                      # Ctrl+D
            self._send_eof()
            return 'break'
        if ks == 'Tab':
            return 'break'
        if ch and len(ch) == 1 and ch.isprintable():
            self._input_insert(ch)
            return 'break'
        return None

    def _on_output_paste(self, event):
        if self.running:
            try:
                self._input_insert_text(self.root.clipboard_get())
            except tk.TclError:
                pass
        return 'break'

    def _set_output_title(self, text):
        self.out_title.config(text=f' {text} ')

    # ----- running code -----

    def run_current(self):
        if self.running:
            self.set_status('Already running. Stop it first (F6)')
            return

        t = self.text
        if t.tag_ranges('sel'):
            start = t.index('sel.first')
            row = int(start.split('.')[0])
            # Start from the beginning of the first selected line, then dedent
            code = textwrap.dedent(t.get(f'{row}.0', t.index('sel.last')))
            label, first_line = 'selection', row
        else:
            full = t.get('1.0', 'end-1c')
            cur_line = int(t.index('insert').split('.')[0])
            loop = enclosing_loop(full, cur_line)
            if loop:
                code, first_line = loop
                label = 'enclosing loop'
            else:
                code, first_line, label = full, 1, 'file'

        self._run_code(code, label, first_line)

    def _run_code(self, code, label, first_line):
        self.clear_output()
        self.show_output(True)
        self.stopped = False
        self.output_label = label

        # Pad with blank lines so traceback line numbers match the editor
        source = '\n' * (first_line - 1) + code

        if self.path:
            display = os.path.abspath(self.path)
            filevar = display
            cwd = os.path.dirname(display) or self.tree_root
        else:
            display, filevar, cwd = '<untitled>', '', self.tree_root

        try:
            tmp = tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', suffix='.py', delete=False)
            with tmp:
                tmp.write(source)
            tmp_path = tmp.name

            env = dict(os.environ, PYTHONUNBUFFERED='1', PYTHONIOENCODING='utf-8')
            kwargs = {}
            if os.name == 'nt':
                kwargs['creationflags'] = subprocess.CREATE_NO_WINDOW
            proc = subprocess.Popen(
                [sys.executable, '-u', '-c', LAUNCHER, tmp_path, display, filevar],
                stdin=subprocess.PIPE,              # lets input() read what you type in the output panel
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                cwd=cwd, env=env, bufsize=0, **kwargs,
            )
        except Exception as e:
            self.set_status(f'Could not start: {e}')
            return

        self.proc = proc
        self.running = True
        self._set_output_title(f'{label}: running (click here and type to send input)')
        self.set_status(f'Running {label}...')

        # If the code reads input, jump straight to the output panel so you can answer
        if 'input(' in code or 'sys.stdin' in code:
            self.output.focus_set()

        q = self.out_queue

        def worker():
            decoder = codecs.getincrementaldecoder('utf-8')(errors='replace')
            try:
                while True:
                    chunk = proc.stdout.read(4096)
                    if not chunk:
                        break
                    q.put(('data', decoder.decode(chunk)))
                tail = decoder.decode(b'', final=True)
                if tail:
                    q.put(('data', tail))
            except Exception as e:
                q.put(('data', f'\n[output error: {e}]\n'))
            finally:
                rc = proc.wait()
                try:
                    proc.stdin.close()
                except Exception:
                    pass
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
                q.put(('done', rc))

        threading.Thread(target=worker, daemon=True).start()

    def _poll_output(self):
        data = []
        done_rc = None
        try:
            while True:
                kind, value = self.out_queue.get_nowait()
                if kind == 'data':
                    data.append(value)
                else:
                    done_rc = value
        except queue.Empty:
            pass

        if data:
            self._append_output(''.join(data))

        if done_rc is not None:
            if self.stopped:
                self._append_output('\n[stopped]\n')
                outcome = 'stopped'
            elif done_rc == 0:
                outcome = 'finished'
            else:
                outcome = f'failed (exit {done_rc})'
            self.running = False
            self.proc = None
            self._set_output_title(f'{self.output_label}: {outcome}')
            self.set_status(f'{self.output_label} {outcome}')

        self.root.after(40, self._poll_output)

    def request_stop(self):
        proc = self.proc
        if self.running and proc is not None and proc.poll() is None:
            self.stopped = True
            try:
                proc.terminate()
            except OSError:
                pass

            def force_kill():
                if proc.poll() is None:
                    try:
                        proc.kill()
                    except OSError:
                        pass

            self.root.after(2000, force_kill)
            self.set_status('Stopping...')
        else:
            self.set_status('Nothing running')

    # ----- quit -----

    def quit(self):
        if not self.confirm_discard():
            return
        self.request_stop()
        self.root.destroy()


# ---------- Entry point ----------

def main():
    if sys.platform == 'win32':
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # crisp text on high-DPI screens
        except Exception:
            pass

    root = tk.Tk()
    start = sys.argv[1] if len(sys.argv) > 1 else None
    EditorApp(root, start)
    root.mainloop()


if __name__ == '__main__':
    main()