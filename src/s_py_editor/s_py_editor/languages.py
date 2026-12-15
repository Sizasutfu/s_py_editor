"""Per-language tables (highlighting, comments, completion words, how F5 runs a file)."""

import os
import re
from pygments.token import Token

from .config import CONTROL_KEYWORDS, FILE_COLORS, INDENT, TOKEN_TAGS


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
