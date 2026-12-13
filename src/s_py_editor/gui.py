#!/usr/bin/env python3
"""s-py-editor GUI: a VS Code-style desktop editor built with Tkinter."""

import os
import re
import sys
import ast
import json
import codecs
import queue
import shutil
import keyword
import builtins
import subprocess
import tempfile
import textwrap
import threading
import webbrowser
import pathlib
import traceback
import importlib.util
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog, font as tkfont

try:
    import jedi
except ImportError:
    jedi = None

from pygments.lexers import get_lexer_by_name
from pygments.token import Token


# ---------- Config ----------

APP_NAME = 's-py-editor'
CONFIG_PATH = os.path.join(os.path.expanduser('~'), '.s_py_editor_gui.json')
INDENT = '    '

OUTPUT_MAX_LINES = 5000
TERM_MAX_LINES = 3000
ACTIVITY_WIDTH = 48
SIDEBAR_WIDTH = 260
OUTPUT_HEIGHT = 220
OUTPUT_MIN_HEIGHT = 80
EDITOR_MIN_HEIGHT = 140
OUTPUT_STEP = 60
SASH_WIDTH = 4
AUTOCOMPLETE_DELAY_MS = 60
AUTOSAVE_DELAY_MS = 2000
SYNTAX_CHECK_DELAY_MS = 500
HIGHLIGHT_DELAY_MS = 100
MAX_BUFFER_WORDS_SIZE = 300_000
MAX_HIGHLIGHT_SIZE = 600_000      # bigger files stay plain so typing doesn't lag
MAX_FIND_MATCHES = 2000
BRACKET_SCAN_LIMIT = 20000
PLUGIN_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'plugins')
USE_POWERSHELL = True            # Windows: run terminal commands in PowerShell instead of cmd

# VS Code "Dark+" palette
THEME = {
    'bg': '#1e1e1e',
    'fg': '#d4d4d4',
    'activity': '#333333',
    'activity_fg': '#858585',
    'activity_fg_active': '#ffffff',
    'panel': '#252526',
    'panel_fg': '#cccccc',
    'widget': '#252526',
    'input_bg': '#3c3c3c',
    'tab_bar': '#252526',
    'tab_inactive': '#2d2d2d',
    'tab_active': '#1e1e1e',
    'tab_fg': '#969696',
    'tab_fg_active': '#ffffff',
    'icon_fg': '#c5c5c5',
    'hover': '#3c3c3c',
    'gutter_fg': '#858585',
    'gutter_fg_active': '#c6c6c6',
    'select_bg': '#264f78',
    'select_inactive': '#3a3d41',
    'cursor': '#aeafad',
    'curline': '#282828',
    'error_bg': '#3b1f1f',
    'find_match': '#613214',
    'find_current': '#515c6a',
    'bracket': '#3b514d',
    'status_bg': '#007acc',
    'status_hover': '#1f8ad2',
    'status_fg': '#ffffff',
    'accent': '#007acc',
    'link': '#3794ff',
    'border': '#3c3c3c',
    'sash': '#2d2d2d',
    'output_bg': '#1e1e1e',
    'output_fg': '#cccccc',
    'input_fg': '#8fd3ff',
    'danger': '#f48771',
    # syntax
    'comment': '#6a9955',
    'string': '#ce9178',
    'number': '#b5cea8',
    'keyword': '#569cd6',
    'keyword_ctrl': '#c586c0',
    'builtin': '#dcdcaa',
    'function': '#dcdcaa',
    'class': '#4ec9b0',
    'decorator': '#dcdcaa',
    'pseudo': '#569cd6',
    'variable': '#9cdcfe',
    'tag': '#569cd6',
    'attribute': '#9cdcfe',
    'property': '#9cdcfe',
    'selector': '#d7ba7d',
    'punct': '#808080',
    'heading': '#569cd6',
    # terminal
    'term_cmd': '#4ec9b0',
    'term_info': '#858585',
    'term_err': '#f48771',
    'term_prompt': '#569cd6',
}

TOKEN_TAGS = [
    (Token.Comment, 'comment'),
    (Token.Literal.String, 'string'),
    (Token.Literal.Number, 'number'),
    (Token.Operator.Word, 'keyword'),
    (Token.Name.Tag, 'tag'),
    (Token.Name.Attribute, 'attribute'),
    (Token.Name.Entity, 'keyword'),
    (Token.Generic.Heading, 'heading'),
    (Token.Generic.Subheading, 'heading'),
    (Token.Name.Builtin.Pseudo, 'pseudo'),
    (Token.Name.Builtin, 'builtin'),
    (Token.Name.Function, 'function'),
    (Token.Name.Class, 'class'),
    (Token.Name.Exception, 'class'),
    (Token.Name.Namespace, 'class'),
    (Token.Name.Decorator, 'decorator'),
    (Token.Name, 'variable'),
]
SYNTAX_TAGS = sorted({name for _, name in TOKEN_TAGS} |
                     {'keyword', 'keyword_ctrl', 'property', 'selector', 'punct'})

CONTROL_KEYWORDS = {
    'if', 'elif', 'else', 'for', 'while', 'try', 'except', 'finally', 'with', 'return',
    'yield', 'raise', 'import', 'from', 'as', 'pass', 'break', 'continue', 'await',
    'async', 'assert',
}

PYTHON_WORDS = sorted(set(
    keyword.kwlist + [n for n in dir(builtins) if not n.startswith('_')]
))

OPEN_CLOSE = {'(': ')', '[': ']', '{': '}', '"': '"', "'": "'"}
CLOSERS = set(')]}"\'')
BRACKET_OPEN = {'(': ')', '[': ']', '{': '}'}
BRACKET_CLOSE = {')': '(', ']': '[', '}': '{'}

ANSI_RE = re.compile(r'\x1b\[[0-9;?]*[ -/]*[@-~]')

FILE_COLORS = {
    '.md': '#519aba', '.json': '#cbcb41', '.txt': '#9a9a9a', '.html': '#e37933',
    '.htm': '#e37933', '.css': '#42a5f5', '.js': '#cbcb41', '.toml': '#9c4221',
    '.yml': '#cb4b16', '.yaml': '#cb4b16', '.ini': '#9a9a9a', '.cfg': '#9a9a9a',
    '.sh': '#89e051', '.bat': '#89e051', '.ps1': '#42a5f5', '.mjs': '#cbcb41',
    '.cjs': '#cbcb41', '.jsx': '#61dafb', '.ts': '#3178c6', '.tsx': '#61dafb',
    '.scss': '#f55385', '.sql': '#e38c00', '.svg': '#a074c4', '.xml': '#e37933',
}

# ---------- Languages ----------
# Add a language here: lexer = Pygments alias, line = line comment,
# block = (open, close) comment, run = how F5 runs it.

def _lang(name, lexer=None, line=None, block=None, run=None, words=''):
    return {'name': name, 'lexer': lexer, 'line': line, 'block': block, 'run': run,
            'words': words.split()}


JS_WORDS = ('async await break case catch class const continue debugger default delete do else '
            'export extends false finally for from function if import in instanceof let new null '
            'of return static super switch this throw true try typeof undefined var void while '
            'yield console log error document window querySelector querySelectorAll '
            'getElementById addEventListener createElement appendChild classList innerHTML '
            'textContent fetch then JSON stringify parse Promise Array Object String Number '
            'Boolean Math Date Map Set length push filter map reduce forEach find includes '
            'join split slice setTimeout setInterval localStorage require module exports process')
TS_WORDS = JS_WORDS + (' interface type enum implements readonly private public protected '
                       'string number boolean unknown never any keyof namespace declare')

HTML_TAGS = ('a abbr address article aside audio b blockquote body br button canvas caption cite '
             'code col colgroup data datalist dd details dialog div dl dt em embed fieldset '
             'figcaption figure footer form h1 h2 h3 h4 h5 h6 head header hr html i iframe img '
             'input label legend li link main mark menu meta meter nav noscript object ol optgroup '
             'option output p picture pre progress q s samp script section select slot small '
             'source span strong style sub summary sup svg table tbody td template textarea tfoot '
             'th thead time title tr track u ul var video wbr').split()
HTML_ATTRS = ('accept action alt aria-label aria-hidden async autocomplete autofocus autoplay '
              'charset checked class cols colspan content controls crossorigin data- defer dir '
              'disabled download draggable enctype for height hidden href id lang loading loop '
              'max maxlength method min multiple muted name onclick onchange oninput onsubmit '
              'pattern placeholder poster preload readonly rel required role rows rowspan '
              'selected sizes src srcset step style tabindex target title type value width').split()
VOID_TAGS = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta',
             'source', 'track', 'wbr'}

CSS_PROPS = ('align-content align-items align-self animation aspect-ratio backdrop-filter '
             'background background-color background-image background-position background-size '
             'border border-bottom border-collapse border-color border-left border-radius '
             'border-right border-top bottom box-shadow box-sizing color column-gap content cursor '
             'display filter flex flex-basis flex-direction flex-grow flex-shrink flex-wrap float '
             'font font-family font-size font-style font-weight gap grid grid-area grid-column '
             'grid-row grid-template-areas grid-template-columns grid-template-rows height '
             'justify-content justify-items justify-self left letter-spacing line-height '
             'list-style margin margin-bottom margin-left margin-right margin-top max-height '
             'max-width min-height min-width object-fit opacity order outline overflow overflow-x '
             'overflow-y padding padding-bottom padding-left padding-right padding-top '
             'pointer-events position right row-gap scroll-behavior text-align text-decoration '
             'text-overflow text-shadow text-transform top transform transition user-select '
             'vertical-align visibility white-space width word-break z-index').split()
CSS_VALUES = ('absolute auto baseline block bold border-box center column contain cover dashed '
              'ease ease-in ease-out fixed flex flex-end flex-start grid hidden important inherit '
              'initial inline inline-block inline-flex italic linear middle none normal nowrap '
              'pointer relative repeat row scroll solid space-around space-between space-evenly '
              'static sticky stretch text transparent underline unset uppercase visible wrap '
              'calc clamp minmax rgb rgba hsl var url rotate scale translate linear-gradient').split()

PYTHON = _lang('Python', 'python', line='#', run='python')
PLAIN = _lang('Plain Text')

_JS = _lang('JavaScript', 'javascript', line='//', block=('/*', '*/'), run='node', words=JS_WORDS)
_HTML = _lang('HTML', 'html', block=('<!--', '-->'), run='browser')
_SH = _lang('Shell', 'bash', line='#', run='bash',
            words='if then elif else fi for while do done case esac function echo exit export local')
_XML = _lang('XML', 'xml', block=('<!--', '-->'))
_YAML = _lang('YAML', 'yaml', line='#', words='true false null')
_INI = _lang('INI', 'ini', line=';')

LANGUAGES = {
    '.py': PYTHON, '.pyw': PYTHON,
    '.html': _HTML, '.htm': _HTML,
    '.css': _lang('CSS', 'css', block=('/*', '*/'), words=' '.join(CSS_PROPS + CSS_VALUES)),
    '.scss': _lang('SCSS', 'scss', line='//', block=('/*', '*/'),
                   words=' '.join(CSS_PROPS + CSS_VALUES)),
    '.js': _JS, '.mjs': _JS, '.cjs': _JS,
    '.jsx': _lang('JavaScript JSX', 'jsx', line='//', block=('/*', '*/'), words=JS_WORDS),
    '.ts': _lang('TypeScript', 'typescript', line='//', block=('/*', '*/'), words=TS_WORDS),
    '.tsx': _lang('TypeScript JSX', 'tsx', line='//', block=('/*', '*/'), words=TS_WORDS),
    '.json': _lang('JSON', 'json', words='true false null'),
    '.md': _lang('Markdown', 'markdown', block=('<!--', '-->')),
    '.sql': _lang('SQL', 'mysql', line='--', block=('/*', '*/'), words=(
        'SELECT FROM WHERE INSERT INTO VALUES UPDATE SET DELETE CREATE TABLE ALTER DROP INDEX '
        'JOIN LEFT RIGHT INNER OUTER ON GROUP BY ORDER HAVING LIMIT OFFSET DISTINCT AND OR NOT '
        'NULL PRIMARY KEY FOREIGN REFERENCES AUTO_INCREMENT VARCHAR INT BIGINT TEXT TIMESTAMP '
        'DEFAULT CURRENT_TIMESTAMP COUNT')),
    '.xml': _XML, '.svg': _XML,
    '.yml': _YAML, '.yaml': _YAML,
    '.toml': _lang('TOML', 'toml', line='#', words='true false'),
    '.ini': _INI, '.cfg': _INI,
    '.sh': _SH,
    '.bat': _lang('Batch', 'bat', line='REM'),
    '.ps1': _lang('PowerShell', 'powershell', line='#', block=('<#', '#>'), run='powershell'),
}


def language_for(path):
    if not path:
        return PYTHON                      # untitled files are Python
    name = os.path.basename(path).lower()
    if name == '.env' or name.startswith('.env.'):
        return _lang('Env', 'bash', line='#')
    return LANGUAGES.get(os.path.splitext(name)[1], PLAIN)


def detect_indent(text, default=INDENT):
    """Use the file's own indentation (tabs, 2 or 4 spaces) when it has one."""
    for line in text.split('\n')[:500]:
        if line.startswith('\t'):
            return '\t'
        width = len(line) - len(line.lstrip(' '))
        if width in (2, 4) and line.strip() and not line.lstrip().startswith('*'):
            return ' ' * width
    return default


def embedded_language(text_before, lang):
    """Inside <script> or <style> in an HTML file, behave like JS or CSS."""
    if lang['name'] != 'HTML':
        return lang
    low = text_before.lower()
    for tag, ext in (('script', '.js'), ('style', '.css')):
        opened = list(re.finditer(rf'<{tag}\b[^>]*>', low))
        if opened and low.rfind(f'</{tag}') < opened[-1].start():
            return LANGUAGES[ext]
    return lang



def tag_for(ttype, value):
    if ttype in Token.Keyword:
        return 'keyword_ctrl' if value in CONTROL_KEYWORDS else 'keyword'
    for base, name in TOKEN_TAGS:
        if ttype in base:
            return name
    return None


def icon_kind_for(name):
    ext = os.path.splitext(name)[1].lower()
    if ext in ('.py', '.pyw'):
        return 'py'
    return 'file:' + FILE_COLORS.get(ext, '#9a9a9a')


# ---------- Settings / helpers ----------

def load_settings():
    try:
        with open(CONFIG_PATH, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(data):
    try:
        with open(CONFIG_PATH, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2)
    except OSError:
        pass


def find_git_branch(start):
    d = os.path.abspath(start)
    while True:
        head = os.path.join(d, '.git', 'HEAD')
        if os.path.isfile(head):
            try:
                with open(head, 'r', encoding='utf-8') as f:
                    ref = f.read().strip()
            except OSError:
                return None
            if ref.startswith('ref:'):
                return ref.split('refs/heads/', 1)[-1]
            return ref[:7]
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


# ---------- Code running helpers ----------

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


# ---------- Widgets ----------

class LineNumbers(tk.Canvas):
    def __init__(self, master, text_widget, font):
        super().__init__(master, width=48, highlightthickness=0, bd=0, bg=THEME['bg'])
        self.text = text_widget
        self.font = font

    def redraw(self):
        self.delete('all')
        t = self.text
        last = int(t.index('end-1c').split('.')[0])
        width = self.font.measure('0' * max(3, len(str(last)))) + 30
        if int(self['width']) != width:
            self.config(width=width)

        cur = t.index('insert').split('.')[0]
        i = t.index('@0,0')
        while True:
            info = t.dlineinfo(i)
            if info is None:
                break
            y = info[1]
            num = i.split('.')[0]
            fill = THEME['gutter_fg_active'] if num == cur else THEME['gutter_fg']
            self.create_text(width - 16, y, anchor='ne', text=num, font=self.font, fill=fill)
            nxt = t.index(f'{i}+1line')
            if nxt == i:
                break
            i = nxt


class ActivityButton(tk.Canvas):
    """Icon button for the left activity bar (icons are drawn, so no font issues)."""

    def __init__(self, master, kind, command):
        super().__init__(master, width=ACTIVITY_WIDTH, height=48, bg=THEME['activity'],
                         highlightthickness=0, cursor='hand2')
        self.kind = kind
        self.command = command
        self.active = False
        self.hover = False
        self.bind('<Enter>', lambda e: self._set_hover(True))
        self.bind('<Leave>', lambda e: self._set_hover(False))
        self.bind('<Button-1>', lambda e: self.command())
        self.draw()

    def _set_hover(self, value):
        self.hover = value
        self.draw()

    def set_active(self, value):
        self.active = value
        self.draw()

    def draw(self):
        self.delete('all')
        bg = THEME['activity']
        col = THEME['activity_fg_active'] if (self.active or self.hover) else THEME['activity_fg']
        if self.active:
            self.create_rectangle(0, 0, 2, 48, fill='#ffffff', outline='')
        if self.kind == 'explorer':
            self.create_rectangle(15, 12, 26, 30, outline=col, width=2)
            self.create_rectangle(22, 18, 33, 36, outline=col, width=2, fill=bg)
        elif self.kind == 'run':
            self.create_polygon(17, 12, 17, 36, 34, 24, outline=col, fill='', width=2)
        elif self.kind == 'terminal':
            self.create_rectangle(12, 14, 36, 34, outline=col, width=2)
            self.create_line(17, 20, 23, 25, 17, 30, fill=col, width=2)
            self.create_line(26, 30, 31, 30, fill=col, width=2)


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

class EditorApp:
    def __init__(self, root, start_path=None):
        self.root = root
        self.settings = load_settings()
        self.docs = []
        self.current = None
        self.untitled_counter = 0
        self.icon_cache = {}
        self.tree_root = os.getcwd()

        # running state (Python scripts)
        self.proc = None
        self.running = False
        self.stopped = False
        self.out_queue = queue.Queue()
        self.output_label = ''

        # terminal state
        self.term_proc = None
        self.term_queue = queue.Queue()
        self.term_cwd = self.tree_root
        self.term_history = []
        self.term_hist_idx = -1

        # panel / sidebar state
        self.output_height = OUTPUT_HEIGHT
        self.output_visible = False
        self.output_maximized = False
        self._restore_sash_y = None
        self.sidebar_visible = bool(self.settings.get('sidebar', True))
        self.tree_collapsed = False
        self.panel_tab = 'Output'

        # completion state
        self.comp_items = []
        self.comp_visible = False
        self.comp_navigated = False
        self._comp_job = None
        self._jedi_error_shown = False
        self._jedi_tip_shown = False

        # find state
        self.find_visible = False
        self.find_matches = []
        self.find_idx = -1
        self._find_job = None

        # palette state
        self.palette_items = []

        # tree state
        self.node_path = {}
        self.path_node = {}
        self.open_dirs = set()

        self.auto_save_var = tk.BooleanVar(value=bool(self.settings.get('auto_save', False)))
        self.wrap_var = tk.BooleanVar(value=bool(self.settings.get('word_wrap', False)))

        self._build_fonts()
        self._build_style()
        self._build_ui()
        self._build_menu()
        self._build_commands()
        self._build_shortcuts()
        self._bind_global()
        self.quit_hooks = []
        self.plugin_menu = None

        # decide what to open
        file_to_open = None
        if start_path:
            if os.path.isdir(start_path):
                self.tree_root = os.path.abspath(start_path)
            elif os.path.isfile(start_path):
                file_to_open = os.path.abspath(start_path)
                self.tree_root = os.path.dirname(file_to_open) or self.tree_root
            else:
                file_to_open = os.path.abspath(start_path)   # a new file with that name
                self.tree_root = os.path.dirname(file_to_open) or self.tree_root
        self.term_cwd = self.tree_root

        self.refresh_tree()
        if file_to_open:
            if os.path.isfile(file_to_open):
                self.open_path(file_to_open)
            else:
                doc = self._new_doc(path=file_to_open)
                self.switch_to(doc)
        else:
            self._show_welcome()

        self.load_plugins()
        self.root.protocol('WM_DELETE_WINDOW', self.quit)
        self.root.after(40, self._poll_output)
        self.root.after(40, self._poll_term_output)

    # =====================================================================
    # plugins: every plugins/*.py file with a register(app) function
    # =====================================================================

    def load_plugins(self):
        if not os.path.isdir(PLUGIN_DIR):
            return
        for name in sorted(os.listdir(PLUGIN_DIR)):
            if not name.endswith('.py') or name.startswith('_'):
                continue
            try:
                spec = importlib.util.spec_from_file_location(
                    f's_py_plugin_{name[:-3]}', os.path.join(PLUGIN_DIR, name))
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                module.register(self)
            except Exception:
                traceback.print_exc()
                self.set_status(f'Plugin {name} failed to load (see console)')

    def add_command(self, label, func):
        """Plugin API: add an entry to the Plugins menu and the command palette."""
        if self.plugin_menu is None:
            self.plugin_menu = tk.Menu(self.menubar, tearoff=0)
            self.menubar.add_cascade(label='Plugins', menu=self.plugin_menu)
        self.plugin_menu.add_command(label=label, command=func)
        self.commands.append((label, '', func))

    def on_quit(self, func):
        """Plugin API: run func when the editor closes."""
        self.quit_hooks.append(func)

    def log(self, text):
        """Plugin API: write to the Terminal tab."""
        self._term_append(text)

    def show_log(self):
        """Plugin API: bring the Terminal tab into view."""
        self.show_output(True)
        self._select_tab('Terminal')

    # =====================================================================
    # setup
    # =====================================================================

    def _build_fonts(self):
        families = set(tkfont.families())
        mono = next((f for f in ('Cascadia Code', 'Cascadia Mono', 'Consolas', 'Menlo',
                                 'DejaVu Sans Mono', 'Courier New') if f in families), 'Courier')
        ui = next((f for f in ('Segoe UI', 'SF Pro Text', 'Helvetica Neue', 'Ubuntu',
                               'Helvetica') if f in families), 'TkDefaultFont')
        try:
            size = int(self.settings.get('font_size', 12))
        except (TypeError, ValueError):
            size = 12
        size = max(6, min(48, size))
        self.font = tkfont.Font(family=mono, size=size)
        self.bold_font = tkfont.Font(family=mono, size=size, weight='bold')
        self.ui_font_name = ui
        self.ui_font = tkfont.Font(family=ui, size=10)
        self.ui_small = tkfont.Font(family=ui, size=9)
        self.ui_bold = tkfont.Font(family=ui, size=9, weight='bold')
        self.link_font = tkfont.Font(family=ui, size=11)
        self.link_font_u = tkfont.Font(family=ui, size=11, underline=True)
        self.title_font = tkfont.Font(family=ui, size=28)

    def _build_style(self):
        st = ttk.Style(self.root)
        try:
            st.theme_use('clam')
        except tk.TclError:
            pass

        # Explorer tree: no built-in +/- indicator (we draw chevrons in the item icon)
        st.layout('Treeview', [('Treeview.treearea', {'sticky': 'nswe'})])
        st.layout('Treeview.Item', [
            ('Treeitem.padding', {'sticky': 'nswe', 'children': [
                ('Treeitem.image', {'side': 'left', 'sticky': ''}),
                ('Treeitem.text', {'side': 'left', 'sticky': ''}),
            ]}),
        ])
        st.configure('Treeview', background=THEME['panel'], foreground=THEME['panel_fg'],
                     fieldbackground=THEME['panel'], borderwidth=0, rowheight=22,
                     font=self.ui_font, indent=12)
        st.map('Treeview', background=[('selected', '#37373d')],
               foreground=[('selected', '#ffffff')])

        # Slim, flat scrollbars without arrow buttons
        for orient, side in (('Vertical', 'ns'), ('Horizontal', 'ew')):
            name = f'{orient}.TScrollbar'
            st.layout(name, [(f'{orient}.Scrollbar.trough', {'sticky': side, 'children': [
                (f'{orient}.Scrollbar.thumb', {'expand': '1', 'sticky': 'nswe'}),
            ]})])
            st.configure(name, background='#424242', lightcolor='#424242', darkcolor='#424242',
                         troughcolor=THEME['bg'], bordercolor=THEME['bg'],
                         arrowsize=12, gripcount=0, relief='flat')
            hover = [('pressed', '#686868'), ('active', '#4f4f4f')]
            st.map(name, background=hover, lightcolor=hover, darkcolor=hover)

    def _icon(self, kind, chevron=None, bare=False):
        """Small pixel-drawn icons for the explorer and tabs (cached)."""
        key = (kind, chevron, bare)
        if key in self.icon_cache:
            return self.icon_cache[key]

        img = tk.PhotoImage(width=16 if bare else 30, height=16)
        ox = 0 if bare else 12
        if not bare:
            c = THEME['icon_fg']
            if chevron == 'right':
                for i in range(4):
                    img.put(c, to=(3 + i, 4 + i, 4 + i, 12 - i))
            elif chevron == 'down':
                for i in range(4):
                    img.put(c, to=(2 + i, 5 + i, 11 - i, 6 + i))

        if kind == 'folder':
            img.put('#c09553', to=(ox + 1, 3, ox + 7, 5))
            img.put('#c09553', to=(ox + 1, 5, ox + 15, 13))
        elif kind == 'py':
            img.put('#3776ab', to=(ox + 2, 1, ox + 10, 9))
            img.put('#ffd43b', to=(ox + 6, 7, ox + 14, 15))
        else:
            color = kind.split(':', 1)[1] if ':' in kind else '#9a9a9a'
            img.put(color, to=(ox + 3, 1, ox + 13, 15))
            img.put(THEME['panel'], to=(ox + 4, 2, ox + 12, 14))
            img.put(color, to=(ox + 6, 5, ox + 11, 6))
            img.put(color, to=(ox + 6, 8, ox + 11, 9))
            img.put(color, to=(ox + 6, 11, ox + 9, 12))

        self.icon_cache[key] = img
        return img

    def _icon_button(self, parent, text, command, bg, size=11, fg=None):
        fg = fg or THEME['icon_fg']
        lbl = tk.Label(parent, text=text, bg=bg, fg=fg, font=(self.ui_font_name, size),
                       padx=6, pady=2, cursor='hand2')
        lbl.bind('<Enter>', lambda e: lbl.config(bg=THEME['hover'], fg='#ffffff'))
        lbl.bind('<Leave>', lambda e: lbl.config(bg=bg, fg=fg))
        lbl.bind('<Button-1>', lambda e: command())
        return lbl

    # ----- UI -----

    def _build_ui(self):
        self.root.geometry(self.settings.get('geometry') or '1280x820')
        self.root.minsize(760, 480)
        self.root.configure(bg=THEME['bg'])

        self._build_statusbar()

        main = tk.Frame(self.root, bg=THEME['bg'])
        main.pack(fill='both', expand=True)

        # activity bar
        self.activity = tk.Frame(main, bg=THEME['activity'], width=ACTIVITY_WIDTH)
        self.activity.pack(side='left', fill='y')
        self.activity.pack_propagate(False)
        self.act_explorer = ActivityButton(self.activity, 'explorer', self.toggle_sidebar)
        self.act_explorer.pack(side='top')
        self.act_run = ActivityButton(self.activity, 'run', self.run_or_stop)
        self.act_run.pack(side='top')
        self.act_term = ActivityButton(self.activity, 'terminal', self.focus_terminal)
        self.act_term.pack(side='top')

        self.hpane = tk.PanedWindow(
            main, orient='horizontal', sashwidth=SASH_WIDTH, sashrelief='flat',
            sashcursor='sb_h_double_arrow', bg=THEME['sash'], bd=0, opaqueresize=True,
        )
        self.hpane.pack(side='left', fill='both', expand=True)

        self._build_sidebar()

        self.right = tk.Frame(self.hpane, bg=THEME['bg'])
        self.vpane = tk.PanedWindow(
            self.right, orient='vertical', sashwidth=SASH_WIDTH, sashrelief='flat',
            sashcursor='sb_v_double_arrow', bg=THEME['sash'], bd=0, opaqueresize=True,
        )
        self.vpane.pack(fill='both', expand=True)

        self._build_editor_column()
        self._build_panel()

        self.vpane.add(self.editor_col, stretch='always', minsize=EDITOR_MIN_HEIGHT)
        if self.sidebar_visible:
            self.hpane.add(self.sidebar, width=SIDEBAR_WIDTH, minsize=140, stretch='never')
        self.hpane.add(self.right, stretch='always', minsize=320)
        self.act_explorer.set_active(self.sidebar_visible)

        self._build_welcome()
        self._build_findbar()
        self._build_palette()

        # autocomplete popup lives in the editor stack so it works for every tab
        self.comp_list = tk.Listbox(
            self.editor_stack, height=8, width=34, font=self.font, activestyle='none',
            bg=THEME['panel'], fg=THEME['panel_fg'], selectbackground='#04395e',
            selectforeground='#ffffff', relief='solid', bd=1, highlightthickness=1,
            highlightcolor=THEME['border'], highlightbackground=THEME['border'],
            exportselection=False, takefocus=0,
        )
        self.comp_list.bind('<Button-1>', self._on_comp_click)

    def _status_item(self, bar, text, side, command=None):
        lbl = tk.Label(bar, text=text, bg=THEME['status_bg'], fg=THEME['status_fg'],
                       font=self.ui_small, padx=8)
        lbl.pack(side=side, fill='y')
        if command:
            lbl.config(cursor='hand2')
            lbl.bind('<Enter>', lambda e: lbl.config(bg=THEME['status_hover']))
            lbl.bind('<Leave>', lambda e: lbl.config(bg=THEME['status_bg']))
            lbl.bind('<Button-1>', lambda e: command())
        return lbl

    def _build_statusbar(self):
        bar = tk.Frame(self.root, bg=THEME['status_bg'], height=22)
        bar.pack(side='bottom', fill='x')
        bar.pack_propagate(False)

        self.st_branch = self._status_item(bar, '', 'left')
        self.st_problems = self._status_item(bar, '\u2297 0', 'left', self._show_problem)
        self.status_msg = self._status_item(bar, 'Ready', 'left')

        # right side, packed right-to-left
        self.st_lang = self._status_item(bar, 'Python', 'right')
        self.st_enc = self._status_item(bar, 'UTF-8', 'right')
        self.st_spaces = self._status_item(bar, 'Spaces: 4', 'right')
        self.st_pos = self._status_item(bar, 'Ln 1, Col 1', 'right', self.palette_goto)

    def _build_sidebar(self):
        bg = THEME['panel']
        self.sidebar = tk.Frame(self.hpane, bg=bg)

        hdr = tk.Frame(self.sidebar, bg=bg, height=35)
        hdr.pack(fill='x')
        hdr.pack_propagate(False)
        tk.Label(hdr, text='EXPLORER', font=self.ui_small, bg=bg, fg='#bbbbbb').pack(side='left', padx=20)
        self._icon_button(hdr, '\u27F3', self.refresh_tree, bg, size=12).pack(side='right', padx=6)

        self.section = tk.Label(self.sidebar, text='', font=self.ui_bold, bg=bg, fg='#cccccc',
                                anchor='w', padx=8, pady=3, cursor='hand2')
        self.section.pack(fill='x')
        self.section.bind('<Button-1>', lambda e: self._toggle_tree_section())

        self.tree_frame = tk.Frame(self.sidebar, bg=bg)
        self.tree_frame.pack(fill='both', expand=True)
        self.tree = ttk.Treeview(self.tree_frame, show='tree', selectmode='browse')
        tree_scroll = ttk.Scrollbar(self.tree_frame, orient='vertical', command=self.tree.yview)
        self.tree.configure(yscrollcommand=tree_scroll.set)
        tree_scroll.pack(side='right', fill='y')
        self.tree.pack(side='left', fill='both', expand=True)

        self.tree.bind('<ButtonRelease-1>', self._on_tree_click)
        self.tree.bind('<Double-1>', lambda e: 'break')      # single click already toggles
        self.tree.bind('<Return>', self._on_tree_return)
        self.tree.bind('<Button-3>', self._on_tree_context)

        self.tree_menu = tk.Menu(self.root, tearoff=False, bg=THEME['panel'], fg=THEME['fg'],
                                 activebackground=THEME['accent'], activeforeground='#ffffff', bd=0)

    def _build_editor_column(self):
        bg = THEME['bg']
        self.editor_col = tk.Frame(self.vpane, bg=bg)

        self.tabbar = tk.Frame(self.editor_col, bg=THEME['tab_bar'], height=35)
        self.tabbar.pack(fill='x')
        self.tabbar.pack_propagate(False)
        self.tabs_frame = tk.Frame(self.tabbar, bg=THEME['tab_bar'])
        self.tabs_frame.pack(side='left', fill='y')
        self.run_btn = self._icon_button(self.tabbar, '\u25B6', self.run_or_stop, THEME['tab_bar'], size=11)
        self.run_btn.pack(side='right', padx=10)

        self.crumb = tk.Label(self.editor_col, text='', anchor='w', bg=bg, fg='#a9a9a9',
                              font=self.ui_small, padx=20, pady=3)
        self.crumb.pack(fill='x')

        self.editor_stack = tk.Frame(self.editor_col, bg=bg)
        self.editor_stack.pack(fill='both', expand=True)

    def _build_welcome(self):
        bg = THEME['bg']
        self.welcome = tk.Frame(self.editor_stack, bg=bg)
        box = tk.Frame(self.welcome, bg=bg)
        box.place(relx=0.5, rely=0.42, anchor='center')

        tk.Label(box, text=APP_NAME, font=self.title_font, bg=bg, fg='#cccccc').pack(anchor='w')
        tk.Label(box, text='Python, simplified', font=self.ui_font, bg=bg, fg='#858585').pack(anchor='w', pady=(0, 26))

        tk.Label(box, text='Start', font=self.ui_font, bg=bg, fg='#cccccc').pack(anchor='w', pady=(0, 6))
        for text, command in (('New File', self.new_file), ('Open File...', self.open_dialog),
                              ('Open Folder...', self.open_folder)):
            lbl = tk.Label(box, text=text, font=self.link_font, bg=bg, fg=THEME['link'], cursor='hand2')
            lbl.pack(anchor='w', pady=2)
            lbl.bind('<Enter>', lambda e, l=lbl: l.config(font=self.link_font_u))
            lbl.bind('<Leave>', lambda e, l=lbl: l.config(font=self.link_font))
            lbl.bind('<Button-1>', lambda e, c=command: c())

        tk.Label(box, text='Shortcuts', font=self.ui_font, bg=bg, fg='#cccccc').pack(anchor='w', pady=(26, 6))
        grid = tk.Frame(box, bg=bg)
        grid.pack(anchor='w')
        rows = (('Command Palette', 'Ctrl+Shift+P'), ('Find in file', 'Ctrl+F'),
                ('Run', 'F5'), ('Terminal', 'Ctrl+`'), ('Toggle Sidebar', 'Ctrl+B'))
        for r, (label, keys) in enumerate(rows):
            tk.Label(grid, text=label, font=self.ui_small, bg=bg, fg='#858585').grid(row=r, column=0, sticky='w', padx=(0, 40), pady=2)
            tk.Label(grid, text=keys, font=self.ui_small, bg=bg, fg='#cccccc').grid(row=r, column=1, sticky='w', pady=2)

    def _build_findbar(self):
        wbg = THEME['widget']
        ibg = THEME['input_bg']
        self.find_bar = tk.Frame(self.editor_stack, bg=wbg, highlightthickness=1,
                                 highlightbackground='#454545')

        row1 = tk.Frame(self.find_bar, bg=wbg)
        row1.pack(fill='x', padx=4, pady=(4, 2))
        self.find_toggle = self._icon_button(row1, '\u25B8', self._toggle_replace_row, wbg, size=10)
        self.find_toggle.pack(side='left')

        self.find_var = tk.StringVar()
        self.find_case = tk.BooleanVar(value=False)
        self.find_entry = tk.Entry(row1, textvariable=self.find_var, width=24, bg=ibg, fg=THEME['fg'],
                                   insertbackground=THEME['cursor'], relief='flat', bd=0,
                                   highlightthickness=1, highlightbackground=ibg,
                                   highlightcolor=THEME['accent'], font=self.ui_font)
        self.find_entry.pack(side='left', padx=(2, 6), ipady=3)
        self.find_count = tk.Label(row1, text='', width=10, bg=wbg, fg='#cccccc', font=self.ui_small)
        self.find_count.pack(side='left')

        self.find_case_btn = tk.Label(row1, text='Aa', bg=wbg, fg=THEME['icon_fg'], font=self.ui_small,
                                      padx=6, pady=2, cursor='hand2')
        self.find_case_btn.pack(side='left')
        self.find_case_btn.bind('<Button-1>', lambda e: self._toggle_case())
        self._icon_button(row1, '\u2191', lambda: self._find_step(-1), wbg).pack(side='left')
        self._icon_button(row1, '\u2193', lambda: self._find_step(1), wbg).pack(side='left')
        self._icon_button(row1, '\u2715', self.close_find, wbg, size=10).pack(side='left')

        self.replace_row = tk.Frame(self.find_bar, bg=wbg)
        self.replace_var = tk.StringVar()
        spacer = tk.Label(self.replace_row, text=' ', width=3, bg=wbg)
        spacer.pack(side='left')
        self.replace_entry = tk.Entry(self.replace_row, textvariable=self.replace_var, width=24, bg=ibg,
                                      fg=THEME['fg'], insertbackground=THEME['cursor'], relief='flat', bd=0,
                                      highlightthickness=1, highlightbackground=ibg,
                                      highlightcolor=THEME['accent'], font=self.ui_font)
        self.replace_entry.pack(side='left', padx=(2, 6), ipady=3)
        self._icon_button(self.replace_row, 'Replace', self._replace_one, wbg, size=9).pack(side='left')
        self._icon_button(self.replace_row, 'All', self._replace_all, wbg, size=9).pack(side='left')

        self.replace_visible = False
        self.find_var.trace_add('write', lambda *a: self._find_refresh(move=True))

        self.find_entry.bind('<Return>', lambda e: (self._find_step(1), 'break')[1])
        self.find_entry.bind('<Shift-Return>', lambda e: (self._find_step(-1), 'break')[1])
        self.find_entry.bind('<Escape>', lambda e: (self.close_find(), 'break')[1])
        self.replace_entry.bind('<Return>', lambda e: (self._replace_one(), 'break')[1])
        self.replace_entry.bind('<Escape>', lambda e: (self.close_find(), 'break')[1])

    def _build_palette(self):
        wbg = THEME['widget']
        self.palette = tk.Frame(self.root, bg=wbg, highlightthickness=1, highlightbackground='#454545')
        self.palette_var = tk.StringVar()
        self.palette_entry = tk.Entry(self.palette, textvariable=self.palette_var, bg=THEME['input_bg'],
                                      fg='#ffffff', insertbackground=THEME['cursor'], relief='flat', bd=0,
                                      highlightthickness=1, highlightbackground=THEME['input_bg'],
                                      highlightcolor=THEME['accent'], font=self.ui_font)
        self.palette_entry.pack(fill='x', padx=6, pady=6, ipady=4)
        self.palette_list = tk.Listbox(self.palette, height=10, bg=wbg, fg='#cccccc',
                                       selectbackground='#04395e', selectforeground='#ffffff',
                                       activestyle='none', bd=0, highlightthickness=0,
                                       font=self.ui_font, exportselection=False)
        self.palette_list.pack(fill='x', padx=2, pady=(0, 4))

        self.palette_var.trace_add('write', lambda *a: self._palette_filter())
        self.palette_entry.bind('<Up>', lambda e: (self._palette_move(-1), 'break')[1])
        self.palette_entry.bind('<Down>', lambda e: (self._palette_move(1), 'break')[1])
        self.palette_entry.bind('<Return>', lambda e: (self._palette_run(), 'break')[1])
        self.palette_entry.bind('<Escape>', lambda e: (self.close_palette(), 'break')[1])
        self.palette_entry.bind('<FocusOut>', lambda e: self.root.after(150, self._palette_focus_check))
        self.palette_list.bind('<ButtonRelease-1>', lambda e: self._palette_run())

    def _build_panel(self):
        bg = THEME['bg']
        self.panel = tk.Frame(self.vpane, bg=bg)

        hdr = tk.Frame(self.panel, bg=bg, height=35, cursor='sb_v_double_arrow')
        hdr.pack(fill='x')
        hdr.pack_propagate(False)
        self.panel_hdr = hdr
        tk.Frame(self.panel, height=1, bg=THEME['border']).pack(fill='x')

        self.panel_tabs = {}
        for key, title in (('Output', 'OUTPUT'), ('Terminal', 'TERMINAL')):
            cell = tk.Frame(hdr, bg=bg)
            cell.pack(side='left', padx=(16, 0), fill='y')
            lbl = tk.Label(cell, text=title, font=self.ui_small, bg=bg, fg=THEME['tab_fg'], cursor='hand2')
            lbl.pack(side='top', expand=True)
            under = tk.Frame(cell, height=1, bg=bg)
            under.pack(side='bottom', fill='x')
            lbl.bind('<Button-1>', lambda e, k=key: self._select_tab(k))
            self.panel_tabs[key] = (lbl, under)

        # right-hand header buttons (packed right-to-left)
        self._icon_button(hdr, '\u2715', lambda: self.show_output(False), bg, size=10).pack(side='right', padx=(0, 8))
        self.max_btn = self._icon_button(hdr, '\u25B2', self.toggle_maximize_output, bg, size=9)
        self.max_btn.pack(side='right')
        self._icon_button(hdr, '\u25A0', self.request_stop, bg, size=10).pack(side='right')
        self._icon_button(hdr, '\u2298', self.clear_panel, bg, size=11).pack(side='right')

        hdr.bind('<B1-Motion>', self._drag_output)
        hdr.bind('<Double-Button-1>', lambda e: self.toggle_maximize_output())

        self.panel_body = tk.Frame(self.panel, bg=bg)
        self.panel_body.pack(fill='both', expand=True)

        # --- Output page ---
        self.out_page = tk.Frame(self.panel_body, bg=bg)
        self.output = tk.Text(
            self.out_page, wrap='char', state='disabled', font=self.font,
            bg=THEME['output_bg'], fg=THEME['output_fg'], relief='flat', bd=0,
            padx=12, pady=6, selectbackground=THEME['select_bg'], selectforeground='#ffffff',
            highlightthickness=1, highlightbackground=THEME['output_bg'],
            highlightcolor=THEME['accent'],
        )
        self.output.tag_configure('input', foreground=THEME['input_fg'])
        out_scroll = ttk.Scrollbar(self.out_page, orient='vertical', command=self.output.yview)
        self.output.configure(yscrollcommand=out_scroll.set)
        out_scroll.pack(side='right', fill='y')
        self.output.pack(side='left', fill='both', expand=True)

        self.output.mark_set('input_start', '1.0')
        self.output.mark_gravity('input_start', 'left')
        self.output.bind('<Key>', self._on_output_key)
        self.output.bind('<<Paste>>', self._on_output_paste)
        self.output.bind('<Button-1>', lambda e: self.output.focus_set(), add='+')

        # --- Terminal page ---
        self.term_page = tk.Frame(self.panel_body, bg=bg)
        self._build_terminal_into(self.term_page)

        self._select_tab('Output')

    def _build_terminal_into(self, parent):
        bg = THEME['output_bg']
        self.term_output = tk.Text(
            parent, wrap='char', state='disabled', font=self.font, bg=bg, fg=THEME['output_fg'],
            relief='flat', bd=0, padx=12, pady=6, selectbackground=THEME['select_bg'],
            selectforeground='#ffffff', highlightthickness=0,
        )
        self.term_output.tag_configure('cmd', foreground=THEME['term_cmd'], font=self.bold_font)
        self.term_output.tag_configure('info', foreground=THEME['term_info'])
        self.term_output.tag_configure('err', foreground=THEME['term_err'])
        self.term_output.bind('<Control-c>', lambda e: (self.stop_terminal(), 'break')[1])

        input_row = tk.Frame(parent, bg=bg)
        input_row.pack(side='bottom', fill='x')
        tk.Frame(input_row, height=1, bg=THEME['border']).pack(fill='x')
        self.term_prompt = tk.Label(input_row, text='>', bg=bg, fg=THEME['term_prompt'],
                                    font=self.bold_font, padx=12)
        self.term_prompt.pack(side='left')
        self.term_input = tk.Entry(input_row, bg=bg, fg=THEME['fg'], insertbackground=THEME['cursor'],
                                   relief='flat', bd=0, font=self.font, highlightthickness=0)
        self.term_input.pack(side='left', fill='x', expand=True, padx=(0, 10), pady=6)
        self.term_input.bind('<Return>', self._run_terminal_cmd)
        self.term_input.bind('<Up>', self._term_history_up)
        self.term_input.bind('<Down>', self._term_history_down)

        term_scroll = ttk.Scrollbar(parent, orient='vertical', command=self.term_output.yview)
        self.term_output.configure(yscrollcommand=term_scroll.set)
        term_scroll.pack(side='right', fill='y')
        self.term_output.pack(side='top', fill='both', expand=True)
        self._update_term_prompt()

    def _build_menu(self):
        kw = dict(tearoff=False, bg=THEME['panel'], fg=THEME['fg'],
                  activebackground=THEME['accent'], activeforeground='#ffffff')
        m = tk.Menu(self.root, **kw)
        self.menubar = m
        self.root.config(menu=m)

        f = tk.Menu(m, **kw)
        f.add_command(label='New File', accelerator='Ctrl+N', command=self.new_file)
        f.add_command(label='Open File...', accelerator='Ctrl+O', command=self.open_dialog)
        f.add_command(label='Open Folder...', command=self.open_folder)
        f.add_separator()
        f.add_command(label='Save', accelerator='Ctrl+S', command=self.save)
        f.add_command(label='Save As...', accelerator='Ctrl+Shift+S', command=self.save_as)
        f.add_checkbutton(label='Auto Save', variable=self.auto_save_var, command=self._toggle_auto_save)
        f.add_separator()
        f.add_command(label='Close Editor', accelerator='Ctrl+W', command=self.close_current)
        f.add_command(label='Quit', accelerator='Ctrl+Q', command=self.quit)
        m.add_cascade(label='File', menu=f)

        e = tk.Menu(m, **kw)
        e.add_command(label='Undo', accelerator='Ctrl+Z', command=self.undo)
        e.add_command(label='Redo', accelerator='Ctrl+Y', command=self.redo)
        e.add_separator()
        e.add_command(label='Cut', accelerator='Ctrl+X', command=lambda: self._text_event('<<Cut>>'))
        e.add_command(label='Copy', accelerator='Ctrl+C', command=lambda: self._text_event('<<Copy>>'))
        e.add_command(label='Paste', accelerator='Ctrl+V', command=lambda: self._text_event('<<Paste>>'))
        e.add_command(label='Select All', accelerator='Ctrl+A', command=self.select_all)
        e.add_separator()
        e.add_command(label='Find', accelerator='Ctrl+F', command=self.open_find)
        e.add_command(label='Replace', accelerator='Ctrl+H', command=lambda: self.open_find(replace=True))
        e.add_command(label='Go to Line...', accelerator='Ctrl+G', command=self.palette_goto)
        e.add_separator()
        e.add_command(label='Toggle Line Comment', accelerator='Ctrl+/', command=self.toggle_comment)
        e.add_command(label='Move Line Up', accelerator='Alt+Up', command=lambda: self.move_lines(-1))
        e.add_command(label='Move Line Down', accelerator='Alt+Down', command=lambda: self.move_lines(1))
        e.add_command(label='Duplicate Line', accelerator='Shift+Alt+Down', command=self.duplicate_lines)
        e.add_command(label='Delete Line', accelerator='Ctrl+Shift+K', command=self.delete_lines)
        e.add_command(label='Trigger Autocomplete', accelerator='Ctrl+Space', command=self.show_completions)
        m.add_cascade(label='Edit', menu=e)

        v = tk.Menu(m, **kw)
        v.add_command(label='Command Palette...', accelerator='Ctrl+Shift+P', command=self.open_palette)
        v.add_separator()
        v.add_command(label='Toggle Sidebar', accelerator='Ctrl+B', command=self.toggle_sidebar)
        v.add_command(label='Toggle Panel', accelerator='Ctrl+E', command=self.toggle_output)
        v.add_checkbutton(label='Word Wrap', accelerator='Alt+Z', variable=self.wrap_var, command=self._apply_wrap)
        v.add_separator()
        v.add_command(label='Grow Panel', accelerator='Ctrl+Alt+Up', command=lambda: self.resize_output(OUTPUT_STEP))
        v.add_command(label='Shrink Panel', accelerator='Ctrl+Alt+Down', command=lambda: self.resize_output(-OUTPUT_STEP))
        v.add_command(label='Maximize / Restore Panel', command=self.toggle_maximize_output)
        v.add_separator()
        v.add_command(label='Zoom In', accelerator='Ctrl++', command=lambda: self.zoom(1))
        v.add_command(label='Zoom Out', accelerator='Ctrl+-', command=lambda: self.zoom(-1))
        v.add_command(label='Reset Zoom', accelerator='Ctrl+0', command=lambda: self.zoom(0))
        m.add_cascade(label='View', menu=v)

        r = tk.Menu(m, **kw)
        r.add_command(label='Run', accelerator='F5', command=self.run_current)
        r.add_command(label='Stop', accelerator='F6', command=self.request_stop)
        r.add_command(label='Send EOF to Script', accelerator='Ctrl+D (in Output)', command=self._send_eof)
        r.add_separator()
        r.add_command(label='Focus Terminal', accelerator='Ctrl+`', command=self.focus_terminal)
        r.add_command(label='Clear Panel', command=self.clear_panel)
        m.add_cascade(label='Run', menu=r)

    def _build_commands(self):
        self.commands = [
            ('File: New File', 'Ctrl+N', self.new_file),
            ('File: Open File...', 'Ctrl+O', self.open_dialog),
            ('File: Open Folder...', '', self.open_folder),
            ('File: Save', 'Ctrl+S', self.save),
            ('File: Save As...', 'Ctrl+Shift+S', self.save_as),
            ('File: Close Editor', 'Ctrl+W', self.close_current),
            ('File: Toggle Auto Save', '', self._toggle_auto_save_cmd),
            ('Edit: Find', 'Ctrl+F', self.open_find),
            ('Edit: Replace', 'Ctrl+H', lambda: self.open_find(replace=True)),
            ('Edit: Toggle Line Comment', 'Ctrl+/', self.toggle_comment),
            ('Edit: Move Line Up', 'Alt+Up', lambda: self.move_lines(-1)),
            ('Edit: Move Line Down', 'Alt+Down', lambda: self.move_lines(1)),
            ('Edit: Duplicate Line', 'Shift+Alt+Down', self.duplicate_lines),
            ('Edit: Delete Line', 'Ctrl+Shift+K', self.delete_lines),
            ('Go: Go to Line...', 'Ctrl+G', self.palette_goto),
            ('View: Toggle Sidebar', 'Ctrl+B', self.toggle_sidebar),
            ('View: Toggle Panel', 'Ctrl+E', self.toggle_output),
            ('View: Toggle Word Wrap', 'Alt+Z', self.toggle_wrap),
            ('View: Maximize / Restore Panel', '', self.toggle_maximize_output),
            ('View: Zoom In', 'Ctrl++', lambda: self.zoom(1)),
            ('View: Zoom Out', 'Ctrl+-', lambda: self.zoom(-1)),
            ('View: Reset Zoom', 'Ctrl+0', lambda: self.zoom(0)),
            ('Run: Run File / Selection', 'F5', self.run_current),
            ('Run: Stop', 'F6', self.request_stop),
            ('Terminal: Focus Terminal', 'Ctrl+`', self.focus_terminal),
            ('Terminal: Clear', '', self.clear_terminal),
            ('Output: Clear', '', self.clear_output),
        ]

    def _build_shortcuts(self):
        """Shortcuts are bound on the root AND on every editor so Tk's built-in
        Emacs-style keys (Ctrl+O, Ctrl+E, Ctrl+B, ...) never run first."""
        self.shortcuts = {
            '<F5>': self.run_current,
            '<Control-r>': self.run_current,
            '<F6>': self.request_stop,
            '<Control-s>': self.save,
            '<Control-S>': self.save_as,
            '<Control-o>': self.open_dialog,
            '<Control-n>': self.new_file,
            '<Control-q>': self.quit,
            '<Control-w>': self.close_current,
            '<Control-e>': self.toggle_output,
            '<Control-b>': self.toggle_sidebar,
            '<Control-grave>': self.focus_terminal,
            '<Control-f>': self.open_find,
            '<Control-h>': lambda: self.open_find(replace=True),
            '<Control-g>': self.palette_goto,
            '<Control-P>': self.open_palette,
            '<Control-Tab>': lambda: self.cycle_tab(1),
            '<Control-Shift-Tab>': lambda: self.cycle_tab(-1),
            '<Alt-z>': self.toggle_wrap,
            '<Control-Alt-Up>': lambda: self.resize_output(OUTPUT_STEP),
            '<Control-Alt-Down>': lambda: self.resize_output(-OUTPUT_STEP),
        }

    def _bind_global(self):
        for seq, fn in self.shortcuts.items():
            self.root.bind(seq, lambda e, f=fn: (f(), 'break')[1])
        try:
            self.root.bind('<Control-ISO_Left_Tab>', lambda e: (self.cycle_tab(-1), 'break')[1])
        except tk.TclError:
            pass

    def _bind_text(self, doc):
        t = doc.text
        for seq, fn in self.shortcuts.items():
            t.bind(seq, lambda e, f=fn: (f(), 'break')[1])
        try:
            t.bind('<Control-ISO_Left_Tab>', lambda e: (self.cycle_tab(-1), 'break')[1])
        except tk.TclError:
            pass

        t.bind('<Control-a>', lambda e: (self.select_all(), 'break')[1])
        t.bind('<Control-z>', lambda e: (self.undo(), 'break')[1])
        t.bind('<Control-y>', lambda e: (self.redo(), 'break')[1])
        t.bind('<Control-slash>', lambda e: (self.toggle_comment(), 'break')[1])
        t.bind('<Control-space>', lambda e: (self.show_completions(), 'break')[1])
        t.bind('<Alt-Up>', lambda e: (self.move_lines(-1), 'break')[1])
        t.bind('<Alt-Down>', lambda e: (self.move_lines(1), 'break')[1])
        t.bind('<Shift-Alt-Down>', lambda e: (self.duplicate_lines(), 'break')[1])
        t.bind('<Control-K>', lambda e: (self.delete_lines(), 'break')[1])
        t.bind('<Control-Return>', lambda e: (self.insert_line_below(), 'break')[1])

        t.bind('<Key>', self._on_keypress)
        t.bind('<BackSpace>', self._on_backspace)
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
        t.bind('<MouseWheel>', lambda e: self.root.after_idle(doc.gutter.redraw), add='+')
        t.bind('<<Modified>>', lambda e, d=doc: self._on_modified(d))
        t.bind('<Configure>', lambda e: self.root.after_idle(doc.gutter.redraw))
        t.bind('<FocusOut>', lambda e: self.hide_completions())

        t.bind('<Control-MouseWheel>', self._on_ctrl_wheel)
        t.bind('<Control-Button-4>', lambda e: self.zoom(1))
        t.bind('<Control-Button-5>', lambda e: self.zoom(-1))
        for seq in ('<Control-equal>', '<Control-plus>'):
            t.bind(seq, lambda e: (self.zoom(1), 'break')[1])
        t.bind('<Control-minus>', lambda e: (self.zoom(-1), 'break')[1])
        t.bind('<Control-0>', lambda e: (self.zoom(0), 'break')[1])

    # =====================================================================
    # small helpers
    # =====================================================================

    def T(self):
        return self.current.text if self.current else None

    def set_status(self, msg):
        self.status_msg.config(text=msg)

    def _text_event(self, name):
        t = self.T()
        if t is not None:
            t.event_generate(name)

    def update_title(self):
        d = self.current
        if d:
            mark = '\u25CF ' if d.dirty else ''
            folder = os.path.basename(self.tree_root) or self.tree_root
            self.root.title(f'{mark}{d.name} - {folder} - {APP_NAME}')
        else:
            self.root.title(APP_NAME)

    def _update_breadcrumb(self):
        d = self.current
        if not d:
            self.crumb.config(text='')
            return
        if d.path:
            try:
                rel = os.path.relpath(d.path, self.tree_root)
            except ValueError:
                rel = d.path
            if rel.startswith('..'):
                rel = d.path
            parts = [p for p in re.split(r'[\\/]+', rel) if p]
            self.crumb.config(text='  \u203A  '.join(parts))
        else:
            self.crumb.config(text=d.name)

    def _update_branch(self):
        branch = find_git_branch(self.tree_root)
        self.st_branch.config(text=f'\u2387 {branch}' if branch else '')

    def _update_problems(self):
        d = self.current
        n = 1 if (d and d.error) else 0
        self.st_problems.config(text=f'\u2297 {n}')

    def _show_problem(self):
        d = self.current
        if d and d.error:
            line, msg = d.error
            self.goto_line(line)
            self.set_status(f'Line {line}: {msg}')
        else:
            self.set_status('No problems detected')

    def selected_lines(self):
        t = self.T()
        if t.tag_ranges('sel'):
            first = int(t.index('sel.first').split('.')[0])
            last_idx = t.index('sel.last')
            last = int(last_idx.split('.')[0])
            if last_idx.endswith('.0') and last > first:
                last -= 1
            return first, last
        line = int(t.index('insert').split('.')[0])
        return line, line

    # =====================================================================
    # documents and tabs
    # =====================================================================

    def _new_doc(self, path=None):
        n = 0
        if path is None:
            self.untitled_counter += 1
            n = self.untitled_counter
        doc = Doc(self, path, n)
        self.docs.append(doc)
        self._bind_text(doc)
        self._make_tab(doc)
        return doc

    def _make_tab(self, doc):
        bg = THEME['tab_inactive']
        tab = tk.Frame(self.tabs_frame, bg=bg)
        strip = tk.Frame(tab, height=1, bg=bg)
        strip.pack(fill='x')
        row = tk.Frame(tab, bg=bg)
        row.pack(fill='both', expand=True, padx=(10, 4))
        icon = tk.Label(row, image=self._icon(icon_kind_for(doc.name), bare=True), bg=bg)
        icon.pack(side='left', padx=(0, 6), pady=7)
        name = tk.Label(row, text=doc.name, font=self.ui_font, bg=bg, fg=THEME['tab_fg'])
        name.pack(side='left')
        close = tk.Label(row, text=' ', font=self.ui_small, bg=bg, fg=THEME['tab_fg'], width=2, cursor='hand2')
        close.pack(side='left', padx=(8, 0))

        doc.tab = {'frame': tab, 'strip': strip, 'row': row, 'icon': icon, 'name': name, 'close': close}

        for w in (tab, strip, row, icon, name):
            w.bind('<Button-1>', lambda e, d=doc: self.switch_to(d))
            w.bind('<Button-2>', lambda e, d=doc: self.close_doc(d))
        close.bind('<Button-1>', lambda e, d=doc: (self.close_doc(d), 'break')[1])
        for w in (tab, strip, row, icon, name, close):
            w.bind('<Enter>', lambda e, d=doc: self._tab_hover(d, True), add='+')
            w.bind('<Leave>', lambda e, d=doc: self.root.after(15, self._tab_hover_check, d), add='+')

        tab.pack(side='left', fill='y', padx=(0, 1))
        self._refresh_tab(doc)

    def _tab_hover(self, doc, inside):
        if doc.tab is None:
            return
        doc.hover = inside
        self._refresh_tab(doc)

    def _tab_hover_check(self, doc):
        if doc.tab is None:
            return
        try:
            x, y = self.root.winfo_pointerxy()
            w = self.root.winfo_containing(x, y)
        except (tk.TclError, KeyError):
            w = None
        frame = doc.tab['frame']
        inside = w is not None and (w == frame or str(w).startswith(str(frame) + '.'))
        self._tab_hover(doc, inside)

    def _refresh_tab(self, doc):
        tb = doc.tab
        if tb is None:
            return
        active = doc is self.current
        bg = THEME['tab_active'] if active else THEME['tab_inactive']
        fg = THEME['tab_fg_active'] if active else THEME['tab_fg']
        for key in ('frame', 'row', 'icon', 'name', 'close'):
            tb[key].config(bg=bg)
        tb['strip'].config(bg=THEME['accent'] if active else bg)
        tb['name'].config(fg=fg, text=doc.name)
        tb['icon'].config(image=self._icon(icon_kind_for(doc.name), bare=True))
        if doc.dirty and not doc.hover:
            tb['close'].config(text='\u25CF', fg=fg)
        elif active or doc.hover:
            tb['close'].config(text='\u2715', fg=fg)
        else:
            tb['close'].config(text=' ')

    def _refresh_all_tabs(self):
        for d in self.docs:
            self._refresh_tab(d)

    def _set_dirty(self, doc, value):
        if doc.dirty != value:
            doc.dirty = value
            self._refresh_tab(doc)
            if doc is self.current:
                self.update_title()

    def _show_welcome(self):
        self.current = None
        for d in self.docs:
            d.frame.pack_forget()
        self.welcome.pack(fill='both', expand=True)
        self.hide_completions()
        self.close_find()
        self.crumb.config(text='')
        self.st_pos.config(text='')
        self._update_problems()
        self.update_title()

    def switch_to(self, doc):
        if self.current is doc and doc.frame.winfo_manager():
            doc.text.focus_set()
            return
        self.hide_completions()
        self.welcome.pack_forget()
        if self.current:
            self.current.frame.pack_forget()
        self.current = doc
        doc.frame.pack(fill='both', expand=True)
        doc.text.focus_set()
        self._refresh_all_tabs()
        self.update_title()
        self._update_breadcrumb()
        self._update_problems()
        self._update_lang(doc)
        self._on_cursor_moved()
        self.root.after_idle(doc.gutter.redraw)
        if doc.path:
            self._reveal_in_tree(doc.path)
        if self.find_visible:
            self._find_refresh(move=False)

    def _update_lang(self, doc):
        self.st_lang.config(text=doc.lang['name'])
        ind = doc.indent
        self.st_spaces.config(text='Tabs' if ind == '\t' else f'Spaces: {len(ind)}')

    def cycle_tab(self, step):
        if len(self.docs) < 2 or not self.current:
            return
        i = self.docs.index(self.current)
        self.switch_to(self.docs[(i + step) % len(self.docs)])

    def new_file(self):
        self.switch_to(self._new_doc())

    def open_path(self, path):
        path = os.path.abspath(path)
        for d in self.docs:
            if d.path and os.path.normcase(d.path) == os.path.normcase(path):
                self.switch_to(d)
                return d
        try:
            with open(path, 'r', encoding='utf-8') as f:
                content = f.read()
        except Exception as e:
            messagebox.showerror('Cannot open file', f'{path}\n\n{e}')
            return None

        # Replace an untouched empty untitled tab instead of piling up tabs
        stale = None
        cur = self.current
        if cur and not cur.path and not cur.dirty and cur.text.get('1.0', 'end-1c') == '':
            stale = cur

        doc = self._new_doc(path)
        doc.loading = True
        doc.text.insert('1.0', content)
        doc.text.edit_modified(False)
        doc.text.edit_reset()
        doc.text.mark_set('insert', '1.0')
        doc.loading = False
        doc.set_indent(detect_indent(content))
        self.highlight(doc)
        self._check_syntax(doc)
        if stale is not None:
            self.close_doc(stale, force=True)
        self.switch_to(doc)
        self.set_status(f'Opened {doc.name}')
        return doc

    def open_dialog(self):
        path = filedialog.askopenfilename(
            initialdir=self.tree_root,
            filetypes=[('All files', '*.*'), ('Python', '*.py *.pyw'), ('Web', '*.html *.htm *.css *.js'),
                       ('JavaScript / TypeScript', '*.js *.mjs *.cjs *.jsx *.ts *.tsx'),
                       ('Data / docs', '*.json *.md *.yml *.yaml *.sql')],
        )
        if path:
            self.open_path(path)

    def open_folder(self):
        folder = filedialog.askdirectory(initialdir=self.tree_root)
        if folder:
            self.tree_root = os.path.abspath(folder)
            self.term_cwd = self.tree_root
            self.open_dirs.clear()
            self.refresh_tree()
            self._update_breadcrumb()
            self.update_title()
            self._update_term_prompt()
            self.set_status(f'Folder: {self.tree_root}')

    def _confirm_close(self, doc):
        """True if it's OK to close this document."""
        if not doc.dirty:
            return True
        answer = messagebox.askyesnocancel('Unsaved changes', f'Save changes to {doc.name}?')
        if answer is None:
            return False
        if answer:
            return self.save_doc(doc)
        return True

    def close_current(self):
        if self.current:
            self.close_doc(self.current)

    def close_doc(self, doc, force=False):
        if doc not in self.docs:
            return
        if not force:
            self.switch_to(doc)
            if not self._confirm_close(doc):
                return
        idx = self.docs.index(doc)
        for job in (doc.hl_job, doc.check_job, doc.autosave_job):
            if job is not None:
                try:
                    self.root.after_cancel(job)
                except tk.TclError:
                    pass
        was_current = doc is self.current
        self.docs.remove(doc)
        if doc.tab:
            doc.tab['frame'].destroy()
            doc.tab = None
        doc.frame.destroy()

        if was_current:
            self.current = None
            if self.docs:
                self.switch_to(self.docs[min(idx, len(self.docs) - 1)])
            else:
                self._show_welcome()

    # ----- saving -----

    def save(self):
        if self.current:
            return self.save_doc(self.current)
        return False

    def save_as(self):
        if self.current:
            return self.save_as_doc(self.current)
        return False

    def save_doc(self, doc):
        if not doc.path:
            return self.save_as_doc(doc)
        return self._write(doc, doc.path)

    def save_as_doc(self, doc):
        path = filedialog.asksaveasfilename(
            initialdir=self.tree_root, initialfile=doc.name,
            defaultextension=os.path.splitext(doc.name)[1],
            filetypes=[('All files', '*.*'), ('Python', '*.py'), ('HTML', '*.html'), ('CSS', '*.css'),
                       ('JavaScript', '*.js'), ('TypeScript', '*.ts'), ('JSON', '*.json'),
                       ('Markdown', '*.md')],
        )
        if not path:
            return False
        return self._write(doc, path)

    def _write(self, doc, path, quiet=False):
        tmp_path = path + '.tmp~'
        try:
            with open(tmp_path, 'w', encoding='utf-8') as f:
                f.write(doc.text.get('1.0', 'end-1c'))
            os.replace(tmp_path, path)
        except Exception as e:
            try:
                os.remove(tmp_path)
            except OSError:
                pass
            if not quiet:
                messagebox.showerror('Save failed', f'{path}\n\n{e}')
            return False

        changed_name = doc.path is None or os.path.normcase(os.path.abspath(path)) != os.path.normcase(doc.path or '')
        doc.path = os.path.abspath(path)
        doc.text.edit_modified(False)
        self._set_dirty(doc, False)
        self._refresh_tab(doc)
        if doc is self.current:
            self.update_title()
            self._update_breadcrumb()
        if changed_name:
            if doc is self.current:
                self._update_lang(doc)
            self.hide_completions()
            self.highlight(doc)
            self._check_syntax(doc)
        if not quiet:
            self.set_status(f'Saved {doc.name}')
            self.refresh_tree()
        return True

    # ----- autosave -----

    def _toggle_auto_save(self):
        if self.auto_save_var.get():
            self.set_status('Auto Save on (saves 2s after you stop typing)')
        else:
            self.set_status('Auto Save off')
            for d in self.docs:
                if d.autosave_job is not None:
                    self.root.after_cancel(d.autosave_job)
                    d.autosave_job = None

    def _toggle_auto_save_cmd(self):
        self.auto_save_var.set(not self.auto_save_var.get())
        self._toggle_auto_save()

    def _schedule_autosave(self, doc):
        if not self.auto_save_var.get() or not doc.path:
            return
        if doc.autosave_job is not None:
            self.root.after_cancel(doc.autosave_job)
        doc.autosave_job = self.root.after(AUTOSAVE_DELAY_MS, lambda d=doc: self._do_autosave(d))

    def _do_autosave(self, doc):
        doc.autosave_job = None
        if doc in self.docs and self.auto_save_var.get() and doc.dirty and doc.path:
            if self._write(doc, doc.path, quiet=True):
                self.set_status(f'Auto-saved {doc.name}')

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

    # =====================================================================
    # editing behaviour
    # =====================================================================

    def _on_keypress(self, event):
        ch = event.char
        if not ch or len(ch) != 1 or (event.state & 0x4):
            return None
        t = event.widget
        has_sel = bool(t.tag_ranges('sel'))
        nxt = t.get('insert', 'insert+1c')

        doc = self.current
        if ch == '>' and doc and not has_sel and doc.lang['name'] == 'HTML':
            if self._close_html_tag(doc):
                return 'break'

        # typing a closing char over an auto-inserted one just steps over it
        if ch in CLOSERS and nxt == ch and not has_sel:
            t.mark_set('insert', 'insert+1c')
            return 'break'

        if ch in OPEN_CLOSE:
            closer = OPEN_CLOSE[ch]
            if has_sel:
                s, e = t.index('sel.first'), t.index('sel.last')
                t.edit_separator()
                t.mark_set('_wrap_end', e)
                t.mark_gravity('_wrap_end', 'left')
                t.insert(e, closer)
                t.insert(s, ch)
                t.tag_remove('sel', '1.0', 'end')
                t.tag_add('sel', f'{s}+1c', '_wrap_end')
                t.mark_unset('_wrap_end')
                t.edit_separator()
                return 'break'

            if ch in '"\'':
                prev = t.get('insert-1c', 'insert') if t.compare('insert', '>', 'insert linestart') else ''
                if prev.isalnum() or prev in ('_', '\\', ch) or nxt.isalnum():
                    return None
            if nxt == '' or nxt.isspace() or nxt in ')]},;:.':
                t.insert('insert', ch + closer)
                t.mark_set('insert', 'insert-1c')
                return 'break'
        return None

    def _close_html_tag(self, doc):
        """Typing '>' after '<div ...' also inserts '</div>'."""
        t = doc.text
        before = t.get('1.0', 'insert')
        if embedded_language(before, doc.lang) is not doc.lang:
            return False
        m = re.search(r'<([A-Za-z][\w:-]*)(?:\s(?:[^<>"\']|"[^"]*"|\'[^\']*\')*)?$', before[-2000:])
        if not m or m.group().endswith('/') or m.group(1).lower() in VOID_TAGS:
            return False
        closing = f'</{m.group(1)}>'
        t.insert('insert', '>')
        if t.get('insert', f'insert+{len(closing)}c') != closing:
            t.insert('insert', closing)
            t.mark_set('insert', f'insert-{len(closing)}c')
        return True

    def _indent_after(self, doc, stripped):
        """Should the line after `stripped` be indented one more level?"""
        lang = doc.lang['name']
        if lang in ('Python', 'YAML'):
            return stripped.endswith((':', '(', '[', '{'))
        if lang in ('Plain Text', 'Markdown'):
            return False
        if lang in ('HTML', 'XML'):
            tag = re.search(r'<([A-Za-z][\w:-]*)(?:\s(?:[^<>"\']|"[^"]*"|\'[^\']*\')*)?>$', stripped)
            if tag and not tag.group().endswith('/>') and tag.group(1).lower() not in VOID_TAGS:
                return True
        return stripped.endswith(('{', '[', '('))

    def _on_backspace(self, event):
        t = event.widget
        if t.tag_ranges('sel'):
            return None
        if t.compare('insert', '==', '1.0'):
            return None
        prev = t.get('insert-1c', 'insert')
        nxt = t.get('insert', 'insert+1c')
        if prev in OPEN_CLOSE and nxt and OPEN_CLOSE[prev] == nxt:
            t.delete('insert-1c', 'insert+1c')
            return 'break'
        before = t.get('insert linestart', 'insert')
        if before and before.strip() == '' and before.endswith(' '):
            size = len(self.current.indent)
            n = len(before) % size or size      # back up to the previous tab stop
            t.delete(f'insert-{n}c', 'insert')
            return 'break'
        return None

    def _on_return(self, event):
        if self.comp_visible and self.comp_navigated:
            self._accept_completion()
            return 'break'
        self.hide_completions()

        t = event.widget
        if t.tag_ranges('sel'):
            t.delete('sel.first', 'sel.last')
        before = t.get('insert linestart', 'insert')
        after = t.get('insert', 'insert lineend')
        indent = before[:len(before) - len(before.lstrip(' \t'))]
        stripped = before.rstrip()
        doc = self.current
        unit = doc.indent
        if self._indent_after(doc, stripped):
            rest = after.lstrip()
            pair = stripped[-1:] + rest[:1] in ('{}', '[]', '()')
            tags = stripped.endswith('>') and rest.startswith('</')
            if pair or tags:       # cursor between a pair: open a blank indented line
                t.insert('insert', '\n' + indent + unit)
                pos = t.index('insert')
                t.insert('insert', '\n' + indent)
                t.mark_set('insert', pos)
                t.see('insert')
                return 'break'
            indent += unit
        elif (doc.is_python and re.match(r'\s*(return|pass|break|continue|raise)\b', before)
              and after.strip() == ''
              and not stripped.endswith(('(', '[', '{', '\\', ','))
              and indent.endswith(unit)):
            indent = indent[:-len(unit)]
        t.insert('insert', '\n' + indent)
        t.see('insert')
        return 'break'

    def insert_line_below(self):
        t = self.T()
        if t is None:
            return
        line = t.get('insert linestart', 'insert lineend')
        indent = line[:len(line) - len(line.lstrip(' \t'))]
        if self._indent_after(self.current, line.rstrip()):
            indent += self.current.indent
        t.mark_set('insert', 'insert lineend')
        t.insert('insert', '\n' + indent)
        t.see('insert')

    def _on_tab(self, event):
        if self.comp_visible:
            self._accept_completion()
            return 'break'
        t = event.widget
        first, last = self.selected_lines()
        if t.tag_ranges('sel') and first != last:
            t.edit_separator()
            for ln in range(first, last + 1):
                t.insert(f'{ln}.0', self.current.indent)
            t.edit_separator()
        else:
            if t.tag_ranges('sel'):
                t.delete('sel.first', 'sel.last')
            t.insert('insert', self.current.indent)
        return 'break'

    def _on_shift_tab(self, event):
        t = event.widget
        first, last = self.selected_lines()
        t.edit_separator()
        for ln in range(first, last + 1):
            line = t.get(f'{ln}.0', f'{ln}.end')
            if line.startswith('\t'):
                n = 1
            else:
                n = min(len(self.current.indent), len(line) - len(line.lstrip(' ')))
            if n:
                t.delete(f'{ln}.0', f'{ln}.{n}')
        t.edit_separator()
        return 'break'

    def toggle_comment(self):
        t = self.T()
        if t is None:
            return
        first, last = self.selected_lines()
        lines = {ln: t.get(f'{ln}.0', f'{ln}.end') for ln in range(first, last + 1)}
        non_blank = [(ln, s) for ln, s in lines.items() if s.strip()]
        lang = embedded_language(t.get('1.0', f'{first}.0'), self.current.lang)

        if lang['line']:
            self._toggle_line_comment(t, non_blank, lang['line'])
        elif lang['block']:
            self._toggle_block_comment(t, non_blank, *lang['block'])
        else:
            self.set_status(f"{lang['name']} has no comment syntax")

    def _toggle_line_comment(self, t, non_blank, mark):
        uncomment = bool(non_blank) and all(s.lstrip().startswith(mark) for _, s in non_blank)
        t.edit_separator()
        for ln, s in non_blank:
            stripped = s.lstrip()
            lead = len(s) - len(stripped)
            if uncomment:
                n = len(mark) + (1 if stripped.startswith(mark + ' ') else 0)
                t.delete(f'{ln}.{lead}', f'{ln}.{lead + n}')
            else:
                t.insert(f'{ln}.{lead}', mark + ' ')
        t.edit_separator()

    def _toggle_block_comment(self, t, non_blank, opener, closer):
        if not non_blank:
            return
        (a, top), (b, bottom) = non_blank[0], non_blank[-1]
        lead = len(top) - len(top.lstrip())
        end = len(bottom.rstrip())
        t.edit_separator()
        if top.lstrip().startswith(opener) and bottom.rstrip().endswith(closer):
            start = end - len(closer)          # remove the end first so columns stay valid
            if start > 0 and bottom[start - 1] == ' ':
                start -= 1
            t.delete(f'{b}.{start}', f'{b}.{end}')
            n = len(opener) + (1 if top.lstrip().startswith(opener + ' ') else 0)
            t.delete(f'{a}.{lead}', f'{a}.{lead + n}')
        elif any(opener in s or closer in s for _, s in non_blank):
            self.set_status('Selection already contains a comment; block comments cannot nest')
        else:
            t.insert(f'{b}.{end}', ' ' + closer)
            t.insert(f'{a}.{lead}', opener + ' ')
        t.edit_separator()

    def move_lines(self, delta):
        t = self.T()
        if t is None:
            return
        first, last = self.selected_lines()
        total = int(t.index('end-1c').split('.')[0])
        if (delta < 0 and first <= 1) or (delta > 0 and last >= total):
            return
        had_sel = bool(t.tag_ranges('sel'))
        col = int(t.index('insert').split('.')[1])
        block = t.get(f'{first}.0', f'{last}.end')

        t.edit_separator()
        if delta < 0:
            above = t.get(f'{first - 1}.0', f'{first - 1}.end')
            t.delete(f'{first - 1}.0', f'{last}.end')
            t.insert(f'{first - 1}.0', block + '\n' + above)
            new_first = first - 1
        else:
            below = t.get(f'{last + 1}.0', f'{last + 1}.end')
            t.delete(f'{first}.0', f'{last + 1}.end')
            t.insert(f'{first}.0', below + '\n' + block)
            new_first = first + 1
        new_last = new_first + (last - first)
        t.edit_separator()

        t.tag_remove('sel', '1.0', 'end')
        if had_sel:
            t.tag_add('sel', f'{new_first}.0', f'{new_last}.end')
            t.mark_set('insert', f'{new_last}.end')
        else:
            t.mark_set('insert', f'{new_first}.{col}')
        t.see('insert')
        self._on_cursor_moved()

    def duplicate_lines(self):
        t = self.T()
        if t is None:
            return
        first, last = self.selected_lines()
        col = int(t.index('insert').split('.')[1])
        block = t.get(f'{first}.0', f'{last}.end')
        t.edit_separator()
        t.insert(f'{last}.end', '\n' + block)
        t.edit_separator()
        t.tag_remove('sel', '1.0', 'end')
        t.mark_set('insert', f'{last + 1}.{col}')
        t.see('insert')
        self._on_cursor_moved()

    def delete_lines(self):
        t = self.T()
        if t is None:
            return
        first, last = self.selected_lines()
        total = int(t.index('end-1c').split('.')[0])
        t.edit_separator()
        if last < total:
            t.delete(f'{first}.0', f'{last + 1}.0')
        elif first > 1:
            t.delete(f'{first - 1}.end', f'{last}.end')
        else:
            t.delete(f'{first}.0', f'{last}.end')
        t.edit_separator()
        self._on_cursor_moved()

    def select_all(self):
        t = self.T()
        if t is None:
            return
        t.tag_add('sel', '1.0', 'end-1c')
        t.mark_set('insert', 'end-1c')

    def undo(self):
        t = self.T()
        if t is None:
            return
        try:
            t.edit_undo()
        except tk.TclError:
            self.set_status('Nothing to undo')

    def redo(self):
        t = self.T()
        if t is None:
            return
        try:
            t.edit_redo()
        except tk.TclError:
            self.set_status('Nothing to redo')

    def zoom(self, delta):
        size = 12 if delta == 0 else max(6, min(48, self.font.cget('size') + delta))
        self.font.configure(size=size)
        self.bold_font.configure(size=size)
        for d in self.docs:
            d.set_indent(d.indent)
        if self.current:
            self.current.gutter.redraw()

    def _on_ctrl_wheel(self, event):
        self.zoom(1 if event.delta > 0 else -1)
        return 'break'

    def toggle_wrap(self):
        self.wrap_var.set(not self.wrap_var.get())
        self._apply_wrap()

    def _apply_wrap(self):
        mode = 'word' if self.wrap_var.get() else 'none'
        for d in self.docs:
            d.text.configure(wrap=mode)
        if self.current:
            self.root.after_idle(self.current.gutter.redraw)
        self.set_status(f'Word wrap {"on" if self.wrap_var.get() else "off"}')

    def goto_line(self, n):
        d = self.current
        if not d:
            return
        total = int(d.text.index('end-1c').split('.')[0])
        n = max(1, min(total, int(n)))
        d.text.mark_set('insert', f'{n}.0')
        d.text.see(f'{n}.0')
        d.text.focus_set()
        self._on_cursor_moved()

    # ----- cursor tracking: status, current line, bracket match -----

    def _on_click(self, event):
        self.hide_completions()
        self.root.after_idle(self._on_cursor_moved)

    _IGNORED_KEYS = {
        'Up', 'Down', 'Return', 'Tab', 'Escape', 'Shift_L', 'Shift_R', 'Control_L',
        'Control_R', 'Alt_L', 'Alt_R', 'Caps_Lock', 'ISO_Left_Tab',
    }
    _CURSOR_KEYS = {'Left', 'Right', 'Home', 'End', 'Prior', 'Next'}

    def _on_key_release(self, event):
        self._on_cursor_moved()

        if event.keysym in self._IGNORED_KEYS:
            return
        if event.state & 0x4:      # Ctrl+<key> shortcuts shouldn't touch the popup
            return
        if event.keysym in self._CURSOR_KEYS:
            self.hide_completions()
            return

        ch = event.char
        typed_word_char = bool(ch) and (ch.isalnum() or ch == '_')
        doc = self.current
        lang = doc.lang['name'] if doc else ''
        trigger = ch == '.' or (lang == 'HTML' and ch in ('<', '/')) or (lang in ('CSS', 'SCSS', 'HTML') and ch == '-')
        if typed_word_char or trigger or (event.keysym == 'BackSpace' and self.comp_visible):
            self._schedule_completion()
        else:
            self.hide_completions()

    def _on_cursor_moved(self):
        d = self.current
        if not d:
            return
        t = d.text
        line, col = t.index('insert').split('.')
        self.st_pos.config(text=f'Ln {line}, Col {int(col) + 1}')
        t.tag_remove('curline', '1.0', 'end')
        t.tag_add('curline', 'insert linestart', 'insert lineend+1c')
        self._match_bracket(t)
        d.gutter.redraw()

    def _match_bracket(self, t):
        t.tag_remove('bracket', '1.0', 'end')
        for off in ('insert-1c', 'insert'):
            if off == 'insert-1c' and t.compare('insert', '==', '1.0'):
                continue
            ch = t.get(off, f'{off}+1c')
            if ch in BRACKET_OPEN:
                seg = t.get(off, f'{off}+{BRACKET_SCAN_LIMIT}c')
                target, depth = BRACKET_OPEN[ch], 0
                for i, c in enumerate(seg):
                    if c == ch:
                        depth += 1
                    elif c == target:
                        depth -= 1
                        if depth == 0:
                            t.tag_add('bracket', off, f'{off}+1c')
                            t.tag_add('bracket', f'{off}+{i}c', f'{off}+{i + 1}c')
                            return
                return
            if ch in BRACKET_CLOSE:
                end = f'{off}+1c'
                seg = t.get(f'{end}-{BRACKET_SCAN_LIMIT}c', end)
                target, depth = BRACKET_CLOSE[ch], 0
                for i in range(len(seg) - 1, -1, -1):
                    c = seg[i]
                    if c == ch:
                        depth += 1
                    elif c == target:
                        depth -= 1
                        if depth == 0:
                            pos = f'{end}-{len(seg) - i}c'
                            t.tag_add('bracket', off, end)
                            t.tag_add('bracket', pos, f'{pos}+1c')
                            return
                return

    # =====================================================================
    # autocomplete
    # =====================================================================

    def _schedule_completion(self):
        if self._comp_job is not None:
            self.root.after_cancel(self._comp_job)
        self._comp_job = self.root.after(AUTOCOMPLETE_DELAY_MS, lambda: self.show_completions(force=False))

    def show_completions(self, force=True):
        self._comp_job = None
        d = self.current
        if not d or d.lexer is None:
            return
        t = d.text
        line, col = (int(x) for x in t.index('insert').split('.'))
        before = t.get('insert linestart', 'insert')

        if d.is_python and '#' in before:
            self.hide_completions()
            return

        lang = d.lang
        if lang['name'] == 'HTML':
            lang = embedded_language(t.get('1.0', 'insert'), lang)
        html = lang['name'] == 'HTML'
        dashed = lang['name'] in ('HTML', 'CSS', 'SCSS')
        if lang['line'] == '//' and before.lstrip().startswith('//'):
            self.hide_completions()
            return

        m = re.search(r'[\w-]+$' if dashed else r'\w+$', before)
        word = m.group() if m else ''
        if word and word[0].isdigit():
            self.hide_completions()
            return
        prev = before[len(before) - len(word) - 1] if len(before) > len(word) else ''
        after_dot = prev == '.' and not dashed

        html_items = None
        if html:
            head = before[:len(before) - len(word)]
            if head.endswith('</'):
                seen_tags = re.findall(r'<([A-Za-z][\w-]*)', t.get('1.0', 'insert'))
                html_items = [x + '>' for x in dict.fromkeys(reversed(seen_tags))
                              if x.lower() not in VOID_TAGS]
                if t.get('insert', 'insert+1c') not in ('', '\n'):
                    html_items = []
            elif head.endswith('<'):
                html_items = HTML_TAGS
            elif re.search(r'<[A-Za-z][^<>]*\s$', head) and head.count('"') % 2 == 0:
                html_items = HTML_ATTRS
            elif not word:
                self.hide_completions()
                return

        if not force and not word and not after_dot and html_items is None:
            self.hide_completions()
            return

        items = []
        seen = set()

        if not d.is_python:
            pass
        elif jedi is not None:
            try:
                script = jedi.Script(t.get('1.0', 'end-1c'), path=d.path)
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

        if html_items is not None:
            for name in html_items:
                if name.startswith(word.lower()) and name != word:
                    items.append((name, len(word)))
        elif word and not after_dot:
            low = word.lower()
            candidates = list(PYTHON_WORDS if d.is_python else lang['words'])
            src = t.get('1.0', 'end-1c')
            if len(src) <= MAX_BUFFER_WORDS_SIZE:
                pattern = r'[A-Za-z_][\w-]{2,}' if dashed else r'[A-Za-z_]\w{2,}'
                candidates += sorted(set(re.findall(pattern, src)))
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
        self.comp_list.place(in_=t, x=x, y=py)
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
        if self.find_visible:
            self.close_find()
            return 'break'

    def _on_comp_click(self, event):
        idx = self.comp_list.nearest(event.y)
        self.comp_list.selection_clear(0, 'end')
        self.comp_list.selection_set(idx)
        self._accept_completion()
        return 'break'

    def _accept_completion(self):
        sel = self.comp_list.curselection()
        t = self.T()
        if not sel or t is None:
            self.hide_completions()
            return
        name, prefix_len = self.comp_items[sel[0]]
        if prefix_len:
            t.delete(f'insert-{prefix_len}c', 'insert')
        t.insert('insert', name)
        self.hide_completions()
        t.focus_set()

    # =====================================================================
    # find / replace
    # =====================================================================

    def open_find(self, replace=False):
        d = self.current
        if not d:
            return
        t = d.text
        self.find_visible = True
        self.find_bar.place(in_=self.editor_stack, relx=1.0, x=-26, y=4, anchor='ne')
        self.find_bar.lift()
        self._set_replace_row(replace or self.replace_visible)

        if t.tag_ranges('sel'):
            sel = t.get('sel.first', 'sel.last')
            if sel and '\n' not in sel:
                self.find_var.set(sel)
        self.find_entry.focus_set()
        self.find_entry.select_range(0, 'end')
        self.find_entry.icursor('end')
        self._find_refresh(move=True)

    def close_find(self):
        if not self.find_visible:
            return
        self.find_visible = False
        self.find_bar.place_forget()
        d = self.current
        if d:
            t = d.text
            if 0 <= self.find_idx < len(self.find_matches):
                s, e = self.find_matches[self.find_idx]
                t.tag_remove('sel', '1.0', 'end')
                t.tag_add('sel', s, e)
                t.mark_set('insert', e)
            t.tag_remove('find_match', '1.0', 'end')
            t.tag_remove('find_current', '1.0', 'end')
            t.focus_set()
        self.find_matches = []
        self.find_idx = -1

    def _toggle_replace_row(self):
        self._set_replace_row(not self.replace_visible)

    def _set_replace_row(self, show):
        self.replace_visible = show
        if show:
            self.replace_row.pack(fill='x', padx=4, pady=(0, 4))
            self.find_toggle.config(text='\u25BE')
        else:
            self.replace_row.pack_forget()
            self.find_toggle.config(text='\u25B8')

    def _toggle_case(self):
        self.find_case.set(not self.find_case.get())
        self.find_case_btn.config(bg=THEME['accent'] if self.find_case.get() else THEME['widget'],
                                  fg='#ffffff' if self.find_case.get() else THEME['icon_fg'])
        self._find_refresh(move=True)

    def _find_refresh(self, move=False):
        self._find_job = None
        d = self.current
        self.find_matches = []
        self.find_idx = -1
        if not d:
            return
        t = d.text
        t.tag_remove('find_match', '1.0', 'end')
        t.tag_remove('find_current', '1.0', 'end')
        pat = self.find_var.get()
        if not self.find_visible or not pat:
            self.find_count.config(text='')
            return

        cnt = tk.IntVar()
        idx = '1.0'
        while len(self.find_matches) < MAX_FIND_MATCHES:
            pos = t.search(pat, idx, stopindex='end', nocase=not self.find_case.get(), count=cnt)
            if not pos or cnt.get() <= 0:
                break
            end = t.index(f'{pos}+{cnt.get()}c')
            self.find_matches.append((pos, end))
            idx = end

        if not self.find_matches:
            self.find_count.config(text='No results')
            return

        flat = [x for pair in self.find_matches for x in pair]
        for k in range(0, len(flat), 4000):
            t.tag_add('find_match', *flat[k:k + 4000])

        start = 0
        for i, (s, _e) in enumerate(self.find_matches):
            if t.compare(s, '>=', 'insert'):
                start = i
                break
        self._find_set_current(start, move_cursor=False)

    def _find_set_current(self, i, move_cursor=True):
        d = self.current
        if not d or not self.find_matches:
            return
        t = d.text
        t.tag_remove('find_current', '1.0', 'end')
        self.find_idx = i
        s, e = self.find_matches[i]
        t.tag_add('find_current', s, e)
        t.see(s)
        if move_cursor:
            t.mark_set('insert', s)
        more = '+' if len(self.find_matches) >= MAX_FIND_MATCHES else ''
        self.find_count.config(text=f'{i + 1} of {len(self.find_matches)}{more}')

    def _find_step(self, direction):
        if not self.find_matches:
            self._find_refresh(move=True)
            return
        i = (self.find_idx + direction) % len(self.find_matches)
        self._find_set_current(i, move_cursor=True)

    def _replace_one(self):
        d = self.current
        if not d or not self.find_matches:
            return
        t = d.text
        i = self.find_idx if 0 <= self.find_idx < len(self.find_matches) else 0
        s, e = self.find_matches[i]
        repl = self.replace_var.get()
        t.edit_separator()
        t.delete(s, e)
        t.insert(s, repl)
        t.edit_separator()
        t.mark_set('insert', f'{s}+{len(repl)}c')
        self._find_refresh(move=True)

    def _replace_all(self):
        d = self.current
        if not d or not self.find_matches:
            return
        t = d.text
        repl = self.replace_var.get()
        n = len(self.find_matches)
        t.edit_separator()
        for s, e in reversed(self.find_matches):
            t.delete(s, e)
            t.insert(s, repl)
        t.edit_separator()
        self.set_status(f'Replaced {n} occurrence{"s" if n != 1 else ""}')
        self._find_refresh(move=False)

    # =====================================================================
    # command palette
    # =====================================================================

    def open_palette(self, prefill=''):
        self.palette.place(relx=0.5, y=46, anchor='n', width=600)
        self.palette.lift()
        self.palette_var.set(prefill)
        self._palette_filter()
        self.palette_entry.focus_force()
        self.palette_entry.icursor('end')

    def palette_goto(self):
        if self.current:
            self.open_palette(':')

    def close_palette(self):
        self.palette.place_forget()
        if self.current:
            self.current.text.focus_set()

    def _palette_focus_check(self):
        try:
            fw = self.root.focus_get()
        except (KeyError, tk.TclError):
            fw = None
        if fw not in (self.palette_entry, self.palette_list):
            self.palette.place_forget()

    def _palette_filter(self):
        q = self.palette_var.get()
        items = []
        if q.startswith(':'):
            n = q[1:].strip()
            if n.isdigit():
                items = [(f'Go to line {int(n)}', '', lambda v=int(n): self.goto_line(v))]
            else:
                items = [('Type a line number to go to...', '', None)]
        else:
            words = q.lower().split()
            for label, shortcut, fn in self.commands:
                if all(w in label.lower() for w in words):
                    items.append((label, shortcut, fn))
        self.palette_items = items
        self.palette_list.delete(0, 'end')
        for label, shortcut, _ in items:
            self.palette_list.insert('end', f'{label}      {shortcut}' if shortcut else label)
        if items:
            self.palette_list.selection_set(0)
            self.palette_list.activate(0)
        self.palette_list.config(height=max(1, min(10, len(items))))

    def _palette_move(self, step):
        n = len(self.palette_items)
        if not n:
            return
        sel = self.palette_list.curselection()
        idx = max(0, min(n - 1, (sel[0] if sel else 0) + step))
        self.palette_list.selection_clear(0, 'end')
        self.palette_list.selection_set(idx)
        self.palette_list.activate(idx)
        self.palette_list.see(idx)

    def _palette_run(self):
        sel = self.palette_list.curselection()
        if not sel:
            return
        fn = self.palette_items[sel[0]][2]
        self.close_palette()
        if fn:
            fn()

    # =====================================================================
    # explorer tree
    # =====================================================================

    def _toggle_tree_section(self):
        self.tree_collapsed = not self.tree_collapsed
        if self.tree_collapsed:
            self.tree_frame.pack_forget()
        else:
            self.tree_frame.pack(fill='both', expand=True)
        self._update_section_label()

    def _update_section_label(self):
        name = (os.path.basename(self.tree_root) or self.tree_root).upper()
        arrow = '\u25B8' if self.tree_collapsed else '\u25BE'
        self.section.config(text=f'{arrow} {name}')

    def refresh_tree(self):
        self.tree.delete(*self.tree.get_children(''))
        self.node_path = {'': self.tree_root}
        self.path_node = {}
        self._populate('')
        for path in sorted(self.open_dirs, key=len):
            node = self.path_node.get(path)
            if node:
                self._open_dir(node)
        self._update_section_label()
        self._update_branch()
        if self.current and self.current.path:
            self._reveal_in_tree(self.current.path)

    def _populate(self, parent):
        self.tree.delete(*self.tree.get_children(parent))
        path = self.node_path[parent]
        try:
            entries = [e for e in os.listdir(path) if not e.startswith('.') and e != '__pycache__']
        except OSError:
            return
        entries.sort(key=lambda n: (not os.path.isdir(os.path.join(path, n)), n.lower()))
        for name in entries:
            full = os.path.join(path, name)
            if os.path.isdir(full):
                child = self.tree.insert(parent, 'end', text=name, image=self._icon('folder', 'right'))
                self.tree.insert(child, 'end')       # placeholder so it can be expanded
            else:
                child = self.tree.insert(parent, 'end', text=name, image=self._icon(icon_kind_for(name), None))
            self.node_path[child] = full
            self.path_node[full] = child

    def _descendants(self, node):
        out = []
        for c in self.tree.get_children(node):
            out.append(c)
            out.extend(self._descendants(c))
        return out

    def _open_dir(self, node):
        path = self.node_path.get(node)
        if not path:
            return
        self.open_dirs.add(path)
        self._populate(node)
        self.tree.item(node, open=True, image=self._icon('folder', 'down'))

    def _close_dir(self, node):
        path = self.node_path.get(node)
        if not path:
            return
        self.open_dirs.discard(path)
        for c in self._descendants(node):
            p = self.node_path.pop(c, None)
            if p:
                self.path_node.pop(p, None)
                self.open_dirs.discard(p)
        self.tree.delete(*self.tree.get_children(node))
        self.tree.insert(node, 'end')
        self.tree.item(node, open=False, image=self._icon('folder', 'right'))

    def _on_tree_click(self, event):
        node = self.tree.identify_row(event.y)
        if not node:
            return
        path = self.node_path.get(node)
        if not path:
            return
        if os.path.isdir(path):
            if path in self.open_dirs:
                self._close_dir(node)
            else:
                self._open_dir(node)
        else:
            self.open_path(path)

    def _on_tree_return(self, event):
        node = self.tree.focus()
        path = self.node_path.get(node)
        if not path:
            return 'break'
        if os.path.isdir(path):
            if path in self.open_dirs:
                self._close_dir(node)
            else:
                self._open_dir(node)
        else:
            self.open_path(path)
        return 'break'

    def _node_visible(self, node):
        try:
            p = self.tree.parent(node)
            while p:
                if self.node_path.get(p) not in self.open_dirs:
                    return False
                p = self.tree.parent(p)
            return True
        except tk.TclError:
            return False

    def _reveal_in_tree(self, path):
        node = self.path_node.get(path)
        if node and self._node_visible(node):
            try:
                self.tree.selection_set(node)
                self.tree.see(node)
            except tk.TclError:
                pass

    # ----- explorer context menu (new / rename / delete) -----

    def _on_tree_context(self, event):
        node = self.tree.identify_row(event.y)
        if node:
            self.tree.selection_set(node)
            self.tree.focus(node)
        path = self.node_path.get(node) if node else None
        target_dir = self.tree_root
        if path:
            target_dir = path if os.path.isdir(path) else os.path.dirname(path)

        m = self.tree_menu
        m.delete(0, 'end')
        m.add_command(label='New File...', command=lambda: self._ctx_new(target_dir, folder=False))
        m.add_command(label='New Folder...', command=lambda: self._ctx_new(target_dir, folder=True))
        if path:
            m.add_separator()
            m.add_command(label='Rename...', command=lambda: self._ctx_rename(path))
            m.add_command(label='Delete', command=lambda: self._ctx_delete(path))
        m.add_separator()
        m.add_command(label='Refresh', command=self.refresh_tree)
        try:
            m.tk_popup(event.x_root, event.y_root)
        finally:
            m.grab_release()

    def _ctx_new(self, directory, folder):
        kind = 'folder' if folder else 'file'
        name = simpledialog.askstring(f'New {kind}', f'Name of the new {kind}:', parent=self.root)
        if not name:
            return
        full = os.path.join(directory, name.strip())
        if os.path.exists(full):
            messagebox.showerror('Already exists', full)
            return
        try:
            if folder:
                os.makedirs(full)
            else:
                os.makedirs(os.path.dirname(full), exist_ok=True)
                open(full, 'a', encoding='utf-8').close()
        except OSError as e:
            messagebox.showerror('Could not create', str(e))
            return
        self.open_dirs.add(directory)
        self.refresh_tree()
        if not folder:
            self.open_path(full)

    def _ctx_rename(self, path):
        old_name = os.path.basename(path)
        name = simpledialog.askstring('Rename', 'New name:', initialvalue=old_name, parent=self.root)
        if not name or name == old_name:
            return
        new = os.path.join(os.path.dirname(path), name.strip())
        if os.path.exists(new):
            messagebox.showerror('Already exists', new)
            return
        try:
            os.rename(path, new)
        except OSError as e:
            messagebox.showerror('Rename failed', str(e))
            return
        for d in self.docs:
            if not d.path:
                continue
            if d.path == path:
                d.path = new
            elif d.path.startswith(path + os.sep):
                d.path = new + d.path[len(path):]
            self._refresh_tab(d)
            self.highlight(d)
            self._check_syntax(d)
        if self.current:
            self._update_lang(self.current)
        self.open_dirs = {(new + p[len(path):]) if (p == path or p.startswith(path + os.sep)) else p
                          for p in self.open_dirs}
        self._update_breadcrumb()
        self.update_title()
        self.refresh_tree()

    def _ctx_delete(self, path):
        what = 'folder and everything in it' if os.path.isdir(path) else 'file'
        if not messagebox.askyesno('Delete', f'Permanently delete this {what}?\n\n{path}'):
            return
        try:
            if os.path.isdir(path):
                shutil.rmtree(path)
            else:
                os.remove(path)
        except OSError as e:
            messagebox.showerror('Delete failed', str(e))
            return
        for d in list(self.docs):
            if d.path and (d.path == path or d.path.startswith(path + os.sep)):
                self.close_doc(d, force=True)
        self.refresh_tree()

    # =====================================================================
    # panel: tabs, sizing
    # =====================================================================

    def _select_tab(self, key):
        self.panel_tab = key
        for k, (lbl, under) in self.panel_tabs.items():
            active = k == key
            lbl.config(fg=THEME['tab_fg_active'] if active else THEME['tab_fg'])
            under.config(bg='#e7e7e7' if active else THEME['bg'])
        self.out_page.pack_forget()
        self.term_page.pack_forget()
        (self.out_page if key == 'Output' else self.term_page).pack(fill='both', expand=True)
        if key == 'Terminal':
            self.term_input.focus_set()

    def _current_tab(self):
        return self.panel_tab

    def toggle_output(self):
        self.show_output(not self.output_visible)

    def show_output(self, show=True):
        if show and not self.output_visible:
            self.vpane.add(self.panel, height=self.output_height, minsize=OUTPUT_MIN_HEIGHT, stretch='never')
            self.output_visible = True
        elif not show and self.output_visible:
            if not self.output_maximized:
                self.root.update_idletasks()
                h = self.panel.winfo_height()
                if h > OUTPUT_MIN_HEIGHT:
                    self.output_height = h
            self.vpane.forget(self.panel)
            self.output_visible = False
            self.output_maximized = False
            self.max_btn.config(text='\u25B2')
        if self.current:
            self.root.after_idle(self.current.gutter.redraw)

    def _set_sash_y(self, y):
        total = self.vpane.winfo_height()
        y = max(EDITOR_MIN_HEIGHT, min(total - OUTPUT_MIN_HEIGHT - SASH_WIDTH, int(y)))
        try:
            self.vpane.sash_place(0, 0, y)
        except tk.TclError:
            pass
        if self.current:
            self.root.after_idle(self.current.gutter.redraw)

    def _drag_output(self, event):
        if not self.output_visible:
            return
        self.output_maximized = False
        self.max_btn.config(text='\u25B2')
        self._set_sash_y(event.y_root - self.vpane.winfo_rooty())

    def resize_output(self, delta):
        if not self.output_visible:
            self.show_output(True)
            return
        self.root.update_idletasks()
        _, y = self.vpane.sash_coord(0)
        self.output_maximized = False
        self.max_btn.config(text='\u25B2')
        self._set_sash_y(y - delta)

    def toggle_maximize_output(self):
        if not self.output_visible:
            self.show_output(True)
        self.root.update_idletasks()
        if not self.output_maximized:
            _, y = self.vpane.sash_coord(0)
            self._restore_sash_y = y
            self._set_sash_y(0)
            self.output_maximized = True
            self.max_btn.config(text='\u25BC')
        else:
            if self._restore_sash_y is not None:
                self._set_sash_y(self._restore_sash_y)
            else:
                self._set_sash_y(self.vpane.winfo_height() - self.output_height)
            self.output_maximized = False
            self.max_btn.config(text='\u25B2')

    def toggle_sidebar(self):
        if self.sidebar_visible:
            self.hpane.forget(self.sidebar)
        else:
            self.hpane.add(self.sidebar, before=self.right, width=SIDEBAR_WIDTH, minsize=140, stretch='never')
        self.sidebar_visible = not self.sidebar_visible
        self.act_explorer.set_active(self.sidebar_visible)
        if self.current:
            self.root.after_idle(self.current.gutter.redraw)

    def clear_panel(self):
        if self.panel_tab == 'Terminal':
            self.clear_terminal()
        else:
            self.clear_output()

    # =====================================================================
    # Output tab (Python runs + console input)
    # =====================================================================

    def clear_output(self):
        o = self.output
        o.config(state='normal')
        o.delete('1.0', 'end')
        o.mark_set('input_start', '1.0')
        o.config(state='disabled')

    def _append_output(self, s):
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
        if not self.running:
            return None
        ks, ch = event.keysym, event.char
        if ks in ('Return', 'KP_Enter'):
            self._submit_input()
            return 'break'
        if ks == 'BackSpace':
            self._input_backspace()
            return 'break'
        if ch == '\x04':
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

    # =====================================================================
    # Terminal tab
    # =====================================================================

    def focus_terminal(self):
        self.show_output(True)
        self._select_tab('Terminal')
        self.term_input.focus_set()

    def _term_append(self, s, tag=None):
        s = ANSI_RE.sub('', s)
        o = self.term_output
        at_bottom = o.yview()[1] >= 0.999
        o.config(state='normal')
        if tag:
            o.insert('end', s, tag)
        else:
            o.insert('end', s)
        lines = int(o.index('end-1c').split('.')[0])
        if lines > TERM_MAX_LINES:
            o.delete('1.0', f'{lines - TERM_MAX_LINES}.0')
        o.config(state='disabled')
        if at_bottom:
            o.see('end')

    def clear_terminal(self):
        self.term_output.config(state='normal')
        self.term_output.delete('1.0', 'end')
        self.term_output.config(state='disabled')

    def _term_dirname(self):
        return os.path.basename(self.term_cwd.rstrip('\\/')) or self.term_cwd

    def _update_term_prompt(self):
        self.term_prompt.config(text=f'{self._term_dirname()} >')

    def _run_terminal_cmd(self, event=None):
        cmd = self.term_input.get().strip()
        self.term_input.delete(0, 'end')
        if not cmd:
            return 'break'

        self.term_history.append(cmd)
        self.term_hist_idx = len(self.term_history)
        self._term_append(f'{self._term_dirname()} > {cmd}\n', 'cmd')

        if self.term_proc is not None and self.term_proc.poll() is None:
            self._term_append('[a command is already running: press Stop (F6) or Ctrl+C here first]\n', 'err')
            return 'break'

        if cmd == 'cd' or cmd.startswith('cd ') or cmd.startswith('cd\t'):
            parts = cmd.split(None, 1)
            target = parts[1].strip().strip('"') if len(parts) > 1 else '~'
            target = os.path.expandvars(os.path.expanduser(target))
            new_dir = target if os.path.isabs(target) else os.path.join(self.term_cwd, target)
            new_dir = os.path.normpath(new_dir)
            if os.path.isdir(new_dir):
                self.term_cwd = new_dir
                self._update_term_prompt()
                self._term_append(f'\u2192 {new_dir}\n', 'info')
            else:
                self._term_append(f'cd: no such directory: {target}\n', 'err')
            return 'break'

        try:
            env = dict(os.environ, PYTHONUNBUFFERED='1', PYTHONIOENCODING='utf-8', NO_COLOR='1')
            common = dict(stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          cwd=self.term_cwd, env=env, bufsize=0)
            if os.name == 'nt':
                flags = subprocess.CREATE_NO_WINDOW
                ps = shutil.which('powershell') if USE_POWERSHELL else None
                if ps:
                    prefix = 'try { [Console]::OutputEncoding=[Text.Encoding]::UTF8 } catch {}; '
                    proc = subprocess.Popen([ps, '-NoLogo', '-NoProfile', '-Command', prefix + cmd],
                                            creationflags=flags, **common)
                else:
                    proc = subprocess.Popen(cmd, shell=True, creationflags=flags, **common)
            else:
                proc = subprocess.Popen(['sh', '-c', cmd], **common)
        except Exception as e:
            self._term_append(f'[error starting command: {e}]\n', 'err')
            return 'break'

        self.term_proc = proc
        q = self.term_queue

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
                q.put(('data', f'[error reading output: {e}]\n'))
            finally:
                q.put(('done', proc.wait()))

        threading.Thread(target=worker, daemon=True).start()
        return 'break'

    def _poll_term_output(self):
        data = []
        done_rc = None
        try:
            while True:
                kind, value = self.term_queue.get_nowait()
                if kind == 'data':
                    data.append(value)
                else:
                    done_rc = value
        except queue.Empty:
            pass

        if data:
            self._term_append(''.join(data))
        if done_rc is not None:
            if done_rc != 0:
                self._term_append(f'[exit code {done_rc}]\n', 'info')
            self.term_proc = None
        self.root.after(40, self._poll_term_output)

    def stop_terminal(self):
        proc = self.term_proc
        if proc is not None and proc.poll() is None:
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
            self._term_append('[stopped]\n', 'info')
        else:
            self.set_status('No terminal command running')

    def _term_history_up(self, event):
        if not self.term_history:
            return 'break'
        self.term_hist_idx = max(0, self.term_hist_idx - 1)
        self.term_input.delete(0, 'end')
        self.term_input.insert(0, self.term_history[self.term_hist_idx])
        return 'break'

    def _term_history_down(self, event):
        if not self.term_history:
            return 'break'
        self.term_hist_idx = min(len(self.term_history), self.term_hist_idx + 1)
        self.term_input.delete(0, 'end')
        if self.term_hist_idx < len(self.term_history):
            self.term_input.insert(0, self.term_history[self.term_hist_idx])
        return 'break'

    # =====================================================================
    # running code
    # =====================================================================

    def run_or_stop(self):
        if self.running:
            self.request_stop()
        else:
            self.run_current()

    def _set_run_button(self, running):
        if running:
            self.run_btn.config(text='\u25A0', fg=THEME['danger'])
        else:
            self.run_btn.config(text='\u25B6', fg=THEME['icon_fg'])

    def run_current(self):
        d = self.current
        if not d:
            self.set_status('Open a file first')
            return
        if self.running:
            self.set_status('Already running. Stop it first (F6)')
            return

        t = d.text
        kind = d.lang['run']
        if kind is None:
            self.set_status(f"Can't run {d.lang['name']} files. Run an HTML, JavaScript or Python file")
            return
        if kind != 'python':
            self._run_other(d, kind)
            return
        if t.tag_ranges('sel'):
            row = int(t.index('sel.first').split('.')[0])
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

        self._run_code(d, code, label, first_line)

    def _run_other(self, doc, kind):
        """Run a saved non-Python file (or a JavaScript selection)."""
        t = doc.text
        selection = t.get('sel.first', 'sel.last') if kind == 'node' and t.tag_ranges('sel') else None
        if selection is None and (doc.dirty or not os.path.isfile(doc.path)):
            if not self.save_doc(doc):
                return
        path = os.path.abspath(doc.path)

        if kind == 'browser':
            if webbrowser.open(pathlib.Path(path).as_uri()):
                self.set_status(f'Opened {doc.name} in your browser')
            else:
                self.set_status('Could not open a browser')
            return

        names = {'node': ('node',), 'bash': ('bash',), 'powershell': ('pwsh', 'powershell')}[kind]
        exe = next(filter(None, map(shutil.which, names)), None)
        if not exe:
            self.set_status(f'{names[-1]} was not found on your PATH')
            return
        if selection is not None:
            args, label = [exe, '-e', selection], 'selection'
        elif kind == 'powershell':
            args, label = [exe, '-NoProfile', '-File', path], 'file'
        else:
            args, label = [exe, path], 'file'

        self.show_output(True)
        self._select_tab('Output')
        self.clear_output()
        self.stopped = False
        self.output_label = label
        self._start_process(args, os.path.dirname(path), label)

    def _run_code(self, doc, code, label, first_line):
        self.show_output(True)
        self._select_tab('Output')
        self.clear_output()
        self.stopped = False
        self.output_label = label

        source = '\n' * (first_line - 1) + code

        if doc.path:
            display = os.path.abspath(doc.path)
            filevar = display
            cwd = os.path.dirname(display) or self.tree_root
        else:
            display, filevar, cwd = '<untitled>', '', self.tree_root

        try:
            tmp = tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', suffix='.py', delete=False)
            with tmp:
                tmp.write(source)
            tmp_path = tmp.name

        except Exception as e:
            self.set_status(f'Could not start: {e}')
            return

        args = [sys.executable, '-u', '-c', LAUNCHER, tmp_path, display, filevar]
        self._start_process(args, cwd, label, tmp_path)
        if self.running and ('input(' in code or 'sys.stdin' in code):
            self.output.focus_set()

    def _start_process(self, args, cwd, label, tmp_path=None):
        try:
            env = dict(os.environ, PYTHONUNBUFFERED='1', PYTHONIOENCODING='utf-8', NO_COLOR='1')
            kwargs = {}
            if os.name == 'nt':
                kwargs['creationflags'] = subprocess.CREATE_NO_WINDOW
            proc = subprocess.Popen(
                args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                cwd=cwd, env=env, bufsize=0, **kwargs,
            )
        except Exception as e:
            self.set_status(f'Could not start: {e}')
            if tmp_path:
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
            return

        self.proc = proc
        self.running = True
        self._set_run_button(True)
        self.set_status(f'Running {label}...')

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
                if tmp_path:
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
            self._set_run_button(False)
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
        elif self.term_proc is not None and self.term_proc.poll() is None:
            self.stop_terminal()
        else:
            self.set_status('Nothing running')

    # =====================================================================
    # quit
    # =====================================================================

    def quit(self):
        for d in list(self.docs):
            if d.dirty:
                self.switch_to(d)
                if not self._confirm_close(d):
                    return

        try:
            self.settings.update({
                'geometry': self.root.geometry(),
                'font_size': int(self.font.cget('size')),
                'auto_save': bool(self.auto_save_var.get()),
                'word_wrap': bool(self.wrap_var.get()),
                'sidebar': bool(self.sidebar_visible),
            })
            save_settings(self.settings)
        except tk.TclError:
            pass

        self.request_stop()
        self.stop_terminal()
        for hook in self.quit_hooks:
            try:
                hook()
            except Exception:
                traceback.print_exc()
        self.root.destroy()


# ---------- Entry point ----------

def main():
    if sys.platform == 'win32':
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass

    root = tk.Tk()
    root.title(APP_NAME)
    start = sys.argv[1] if len(sys.argv) > 1 else None
    EditorApp(root, start)
    root.mainloop()


if __name__ == '__main__':
    main()