"""Constants, colours and editor-wide settings."""

import os
import re
import keyword
import builtins
from pygments.token import Token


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
# plugins/ sits next to gui.py, one level above this package
PLUGIN_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'plugins')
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
    # tooltips
    'tip_bg': '#252526',
    'tip_fg': '#cccccc',
    'tip_border': '#454545',
    'tip_key_bg': '#3c3c3c',
    'tip_key_fg': '#aaaaaa',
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
