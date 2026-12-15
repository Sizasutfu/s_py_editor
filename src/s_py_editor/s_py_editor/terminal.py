"""Terminal tab: any number of independent terminal sessions."""

import os
import re
import codecs
import json
import time
import queue
import shutil
import subprocess
import threading
import webbrowser
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog, filedialog

from .config import ANSI_RE, TERM_MAX_LINES, THEME, USE_POWERSHELL


# ----------------------------------------------------------------------
# feature #3: ANSI SGR color parsing
# ----------------------------------------------------------------------
ANSI_SGR_RE = re.compile(r'\x1b\[([0-9;]*)m')
ANSI_COLORS = {
    '30': '#5c6370', '31': '#e06c75', '32': '#98c379', '33': '#e5c07b',
    '34': '#61afef', '35': '#c678dd', '36': '#56b6c2', '37': '#dcdfe4',
    '90': '#5c6370', '91': '#e06c75', '92': '#98c379', '93': '#e5c07b',
    '94': '#61afef', '95': '#c678dd', '96': '#56b6c2', '97': '#ffffff',
}
# feature #12: clickable URLs
URL_RE = re.compile(r'https?://[^\s<>"\']+')


ACTIVATE_NAMES = ('activate', 'activate.bat', 'activate.ps1')
VENV_CREATE = (re.compile(r'(?:^|\s)-m\s+venv\s+(?:-\S+\s+)*("[^"]+"|\S+)\s*$'),
               re.compile(r'(?:^|\s)virtualenv\s+(?:-\S+\s+)*("[^"]+"|\S+)\s*$'),
               re.compile(r'^uv\s+venv(?:\s+(?:-\S+\s+)*("[^"]+"|\S+))?\s*$'))


def venv_bin(venv):
    return os.path.join(venv, 'Scripts' if os.name == 'nt' else 'bin')


def parse_activate(cmd):
    """The activate script named by `source x/bin/activate`, `x\\Scripts\\activate`, `. x/bin/activate`..."""
    parts = cmd.strip().split(None, 1)
    if parts and parts[0].lower() in ('source', '.', '&', 'call'):
        parts = parts[1].split(None, 1) if len(parts) > 1 else []
    if len(parts) != 1:
        return None
    path = parts[0].strip('"\'')
    if os.path.basename(path.replace('\\', '/')).lower() in ACTIVATE_NAMES:
        return path
    return None


class TerminalSession:
    """One terminal: its own output, input line, working folder, history and process."""

    def __init__(self, app, parent, title, cwd):
        self.app = app
        self.title = title
        self.cwd = cwd
        self._initial_cwd = cwd          # feature #7 (history key)
        self.proc = None
        self.queue = queue.Queue()
        # feature #7: load persisted history for this cwd
        self.history = self._load_history()
        self.hist_idx = len(self.history)
        self.venv = None
        self.after_done = None

        # feature #10: timing
        self.command_start_time = None
        self.running_command = None

        # feature #3: ANSI state persists across append calls
        self.ansi_state = {'bold': False, 'fg': None, 'bg': None, 'underline': False}
        self._ansi_tags_configured = set()

        # feature #2: tab-completion caches
        self._path_cache = None
        self._path_cache_time = 0

        # feature #11: search state
        self.search_pattern = None
        self._search_last_end = None

        # feature #6: reverse search state
        self._rsearch_prefix = None
        self._rsearch_idx = 0

        bg = THEME['output_bg']
        self.page = tk.Frame(parent, bg=bg)
        self.output = tk.Text(
            self.page, wrap='char', state='disabled', font=app.font, bg=bg, fg=THEME['output_fg'],
            relief='flat', bd=0, padx=12, pady=6, selectbackground=THEME['select_bg'],
            selectforeground='#ffffff', highlightthickness=0,
        )
        self.output.tag_configure('cmd', foreground=THEME['term_cmd'], font=app.bold_font)
        self.output.tag_configure('info', foreground=THEME['term_info'])
        self.output.tag_configure('err', foreground=THEME['term_err'])
        # feature #3: base ANSI tags
        self.output.tag_configure('ansi_bold', font=app.bold_font)
        self.output.tag_configure('ansi_underline', underline=True)
        self._ansi_tags_configured.update({'ansi_bold', 'ansi_underline'})
        # feature #11: search highlight tags
        self.output.tag_configure('search', background='#4a4523', foreground='#e5c07b')
        self.output.tag_configure('search_cur', background='#6b5a1f', foreground='#ffffff')

        # feature #5 / #12: bindings on output
        self.output.bind('<Control-c>', self._output_ctrl_c)
        self.output.bind('<Button-3>', self._show_context)
        self.output.bind('<Button-2>', self._show_context)   # macOS middle-click

        input_row = tk.Frame(self.page, bg=bg)
        input_row.pack(side='bottom', fill='x')
        tk.Frame(input_row, height=1, bg=THEME['border']).pack(fill='x')
        self.prompt = tk.Label(input_row, text='>', bg=bg, fg=THEME['term_prompt'],
                               font=app.bold_font, padx=12)
        self.prompt.pack(side='left')
        self.input = tk.Entry(input_row, bg=bg, fg=THEME['fg'], insertbackground=THEME['cursor'],
                              relief='flat', bd=0, font=app.font, highlightthickness=0)
        self.input.pack(side='left', fill='x', expand=True, padx=(0, 10), pady=6)
        self.input.bind('<Return>', self.run_cmd)
        self.input.bind('<Up>', self.history_up)
        self.input.bind('<Down>', self.history_down)
        self.input.bind('<Control-c>', self._ctrl_c)
        # feature #6: Ctrl+L / Ctrl+R
        self.input.bind('<Control-l>', self._clear_input_event)
        self.input.bind('<Control-r>', self._reverse_search)
        # feature #2: Tab completion
        self.input.bind('<Tab>', self._tab_complete)
        # feature #13: multi-line paste guard
        self.input.bind('<Control-v>', self._on_input_paste)
        self.input.bind('<Control-Shift-v>', self._on_input_paste)
        # feature #5: context menu
        self.input.bind('<Button-3>', self._show_context)
        self.input.bind('<Button-2>', self._show_context)
        # feature #6: reset reverse-search on any other key
        self.input.bind('<Key>', self._clear_rsearch_event)
        # feature #11: F3 / Shift+F3 on the page
        self.page.bind('<F3>', lambda e: self._search_next(forward=True))
        self.page.bind('<Shift-F3>', lambda e: self._search_next(forward=False))

        scroll = ttk.Scrollbar(self.page, orient='vertical', command=self.output.yview)
        self.output.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        self.output.pack(side='top', fill='both', expand=True)
        self.update_prompt()

    @property
    def running(self):
        return self.proc is not None and self.proc.poll() is None

    # ------------------------------------------------------------------
    # feature #5: clipboard / output helpers
    # ------------------------------------------------------------------

    def _output_ctrl_c(self, event):
        """Ctrl+C copies a selection if one exists, otherwise stops the command."""
        try:
            if self.output.tag_ranges('sel'):
                self.output.event_generate('<<Copy>>')
                return 'break'
        except tk.TclError:
            pass
        self.stop()
        return 'break'

    def _ctrl_c(self, event):
        if self.running and not self.input.selection_present():
            self.stop()
            return 'break'

    def _select_all_output(self):
        try:
            self.output.tag_add('sel', '1.0', 'end-1c')
        except tk.TclError:
            pass

    def _show_context(self, event):
        widget = event.widget
        is_input = widget is self.input
        m = tk.Menu(widget, tearoff=0)
        if is_input:
            m.add_command(label='Cut', command=lambda: widget.event_generate('<<Cut>>'))
            m.add_command(label='Copy', command=lambda: widget.event_generate('<<Copy>>'))
            m.add_command(label='Paste', command=self._on_input_paste)
            m.add_separator()
            snippets = self.app._load_snippets()
            if snippets:
                sub = tk.Menu(m, tearoff=0)
                for name in sorted(snippets):
                    sub.add_command(label=name,
                                    command=lambda t=snippets[name]: self.app._insert_snippet(t))
                sub.add_separator()
                sub.add_command(label='Save Current as Snippet...',
                                command=self.app._save_current_as_snippet)
                sub.add_command(label='Manage Snippets...',
                                command=self.app._manage_snippets)
                m.add_cascade(label='Snippets', menu=sub)
            else:
                m.add_command(label='Save Current as Snippet...',
                              command=self.app._save_current_as_snippet)
            m.add_separator()
            m.add_command(label='Clear Input', command=lambda: widget.delete(0, 'end'))
        else:
            m.add_command(label='Copy',
                          command=lambda: self.output.event_generate('<<Copy>>'))
            m.add_command(label='Select All', command=self._select_all_output)
            m.add_separator()
            m.add_command(label='Find...', command=self._search_output)
            m.add_command(label='Clear Output', command=self.clear)
            m.add_command(label='Save Output...', command=self.app._save_output)
        try:
            m.tk_popup(event.x_root, event.y_root)
        finally:
            m.grab_release()

    # ------------------------------------------------------------------
    # feature #11: search in scrollback
    # ------------------------------------------------------------------

    def _search_output(self, event=None):
        pattern = simpledialog.askstring('Find in output', 'Search:',
                                         parent=self.app.root)
        if not pattern:
            return 'break'
        self.search_pattern = pattern
        self._search_last_end = None
        self._highlight_all_matches(pattern)
        self._search_next(forward=True)
        return 'break'

    def _highlight_all_matches(self, pattern):
        o = self.output
        try:
            o.tag_remove('search', '1.0', 'end')
            o.tag_remove('search_cur', '1.0', 'end')
        except tk.TclError:
            return 0
        count = 0
        idx = '1.0'
        while True:
            pos = o.search(pattern, idx, stopindex='end', nocase=True)
            if not pos:
                break
            end = f'{pos}+{len(pattern)}c'
            o.tag_add('search', pos, end)
            count += 1
            idx = end
        if count:
            self.app.set_status(f'{count} match{"" if count == 1 else "es"} for "{pattern}"')
        else:
            self.app.set_status(f'no matches for "{pattern}"')
        return count

    def _search_next(self, forward=True):
        if not self.search_pattern:
            return 'break'
        o = self.output
        pattern = self.search_pattern
        try:
            o.tag_remove('search_cur', '1.0', 'end')
        except tk.TclError:
            pass
        if forward:
            start = self._search_last_end or '1.0'
            pos = o.search(pattern, start, stopindex='end', nocase=True)
            if not pos:
                pos = o.search(pattern, '1.0', stopindex='end', nocase=True)
        else:
            start = '1.0'
            all_pos = []
            idx = '1.0'
            while True:
                p = o.search(pattern, idx, stopindex='end', nocase=True)
                if not p:
                    break
                all_pos.append(p)
                idx = f'{p}+{len(pattern)}c'
            if not all_pos:
                return 'break'
            cur = self._search_last_end or '1.0'
            # find the match just before cur
            before = [p for p in all_pos if o.compare(p, '<', cur)]
            pos = before[-1] if before else all_pos[-1]
        if pos:
            end = f'{pos}+{len(pattern)}c'
            o.tag_add('search_cur', pos, end)
            o.see(pos)
            self._search_last_end = end
        return 'break'

    # ------------------------------------------------------------------
    # feature #2: Tab completion
    # ------------------------------------------------------------------

    def _get_path_commands(self):
        now = time.time()
        if self._path_cache is None or now - self._path_cache_time > 300:
            cmds = set()
            for d in os.environ.get('PATH', '').split(os.pathsep):
                if os.path.isdir(d):
                    try:
                        for f in os.listdir(d):
                            if not os.path.isdir(os.path.join(d, f)):
                                cmds.add(f)
                    except OSError:
                        pass
            self._path_cache = sorted(cmds)
            self._path_cache_time = now
        return self._path_cache

    def _complete_command(self, prefix):
        return [c for c in self._get_path_commands() if c.startswith(prefix)]

    def _complete_path(self, prefix):
        prefix = prefix.strip('"\'')
        expanded = os.path.expanduser(prefix) if prefix.startswith('~') else prefix
        if os.path.isabs(expanded):
            base_dir = os.path.dirname(expanded)
            name_prefix = os.path.basename(expanded)
        else:
            base_dir = os.path.dirname(expanded) or ''
            name_prefix = os.path.basename(expanded)
        search_dir = (base_dir if os.path.isabs(base_dir)
                      else os.path.join(self.cwd, base_dir) if base_dir else self.cwd)
        try:
            entries = list(os.listdir(search_dir))
        except OSError:
            return []
        if not name_prefix or '.'.startswith(name_prefix):
            for special in ('.', '..'):
                if special.startswith(name_prefix):
                    entries.append(special)
        matches = []
        for e in entries:
            if not e.startswith(name_prefix):
                continue
            full = os.path.join(base_dir, e) if base_dir else e
            is_dir = os.path.isdir(os.path.join(search_dir, e))
            if is_dir and not full.endswith(('/', '\\')):
                full += os.sep
            matches.append(full)
        return sorted(set(matches))

    def _tab_complete(self, event=None):
        text = self.input.get()
        cursor = self.input.index('insert')
        before = text[:cursor]
        if not before.strip():
            return 'break'
        if before.endswith((' ', '\t')):
            matches = self._complete_path('')
            if matches:
                self.append('  ' + '  '.join(matches[:50]) +
                            ('...' if len(matches) > 50 else '') + '\n', 'info')
            return 'break'
        parts = before.rsplit(None, 1)
        if len(parts) == 1:
            prefix = parts[0]
            matches = self._complete_command(prefix)
        else:
            prefix = parts[-1]
            matches = self._complete_path(prefix)
        if not matches:
            return 'break'
        if len(matches) == 1:
            completed = matches[0]
            start = cursor - len(prefix)
            self.input.delete(0, 'end')
            self.input.insert(0, text[:start] + completed + text[cursor:])
            self.input.icursor(start + len(completed))
        else:
            common = os.path.commonprefix(matches)
            if len(common) > len(prefix):
                start = cursor - len(prefix)
                self.input.delete(0, 'end')
                self.input.insert(0, text[:start] + common + text[cursor:])
                self.input.icursor(start + len(common))
            else:
                self.append('  ' + '  '.join(matches[:50]) +
                            ('...' if len(matches) > 50 else '') + '\n', 'info')
        return 'break'

    # ------------------------------------------------------------------
    # feature #6: Ctrl+L / Ctrl+R
    # ------------------------------------------------------------------

    def _clear_input_event(self, event=None):
        self.clear()
        return 'break'

    def _clear_rsearch_event(self, event):
        self._rsearch_prefix = None

    def _reverse_search(self, event=None):
        if self._rsearch_prefix is None:
            self._rsearch_prefix = self.input.get()
            self._rsearch_idx = len(self.history)
        prefix = self._rsearch_prefix
        idx = self._rsearch_idx - 1
        while idx >= 0:
            if prefix.lower() in self.history[idx].lower():
                self.input.delete(0, 'end')
                self.input.insert(0, self.history[idx])
                self._rsearch_idx = idx
                self.app.set_status(f'(reverse-i-search) "{prefix}": {self.history[idx]}')
                return 'break'
            idx -= 1
        self.app.set_status(f'no earlier match for "{prefix}"')
        return 'break'

    # ------------------------------------------------------------------
    # feature #13: multi-line paste guard
    # ------------------------------------------------------------------

    def _on_input_paste(self, event=None):
        try:
            text = self.app.root.clipboard_get()
        except tk.TclError:
            return 'break'
        if '\n' not in text:
            try:
                if self.input.selection_present():
                    self.input.delete('sel.first', 'sel.last')
            except tk.TclError:
                pass
            self.input.insert('insert', text)
            return 'break'
        lines = [l for l in text.splitlines() if l.strip()]
        if not lines:
            return 'break'
        preview = '\n'.join(lines[:5])
        if len(lines) > 5:
            preview += f'\n... ({len(lines) - 5} more)'
        if messagebox.askyesno(
            'Paste multiple lines',
            f'Run {len(lines)} command{"s" if len(lines) != 1 else ""} sequentially?\n\n{preview}',
            parent=self.app.root,
        ):
            for line in lines:
                self.input.delete(0, 'end')
                self.input.insert(0, line)
                self.run_cmd()
        return 'break'

    # ------------------------------------------------------------------
    # feature #7: persistent history
    # ------------------------------------------------------------------

    def _history_path(self):
        base = os.path.join(os.path.expanduser('~'), '.myide', 'history')
        os.makedirs(base, exist_ok=True)
        key = re.sub(r'[^\w]', '_', self._initial_cwd).strip('_') or 'root'
        key = key[-60:]
        return os.path.join(base, f'{key}.json')

    def _load_history(self):
        try:
            with open(self._history_path(), 'r', encoding='utf-8') as f:
                data = json.load(f)
                return data if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def _persist_history(self):
        try:
            with open(self._history_path(), 'w', encoding='utf-8') as f:
                json.dump(self.history[-1000:], f, ensure_ascii=False)
        except OSError:
            pass

    # ------------------------------------------------------------------
    # feature #3: ANSI parsing
    # ------------------------------------------------------------------

    def _parse_ansi(self, s):
        out = []
        pos = 0
        for m in ANSI_SGR_RE.finditer(s):
            if m.start() > pos:
                out.append((s[pos:m.start()], self._ansi_tags()))
            codes = m.group(1)
            if codes:
                for code in codes.split(';'):
                    self._apply_sgr(code)
            else:
                self.ansi_state = {'bold': False, 'fg': None, 'bg': None, 'underline': False}
            pos = m.end()
        if pos < len(s):
            out.append((s[pos:], self._ansi_tags()))
        return out

    def _apply_sgr(self, code):
        if code in ANSI_COLORS:
            self.ansi_state['fg'] = code
        elif code in ('0', ''):
            self.ansi_state = {'bold': False, 'fg': None, 'bg': None, 'underline': False}
        elif code == '1':
            self.ansi_state['bold'] = True
        elif code == '22':
            self.ansi_state['bold'] = False
        elif code == '4':
            self.ansi_state['underline'] = True
        elif code == '24':
            self.ansi_state['underline'] = False
        elif code == '39':
            self.ansi_state['fg'] = None
        elif code == '49':
            self.ansi_state['bg'] = None

    def _ansi_tags(self):
        tags = []
        if self.ansi_state['bold']:
            tags.append('ansi_bold')
        if self.ansi_state['fg']:
            tag = f"ansi_fg_{self.ansi_state['fg']}"
            if tag not in self._ansi_tags_configured:
                self.output.tag_configure(tag, foreground=ANSI_COLORS[self.ansi_state['fg']])
                self._ansi_tags_configured.add(tag)
            tags.append(tag)
        if self.ansi_state['underline']:
            tags.append('ansi_underline')
        return tuple(tags)

    # ------------------------------------------------------------------
    # feature #12: clickable URLs
    # ------------------------------------------------------------------

    def _tag_links(self, start, end):
        try:
            content = self.output.get(start, end)
        except tk.TclError:
            return
        if '://' not in content:
            return
        start_line, start_col = map(int, start.split('.'))
        for i, line in enumerate(content.split('\n')):
            line_num = start_line + i
            col_base = start_col if i == 0 else 0
            for m in URL_RE.finditer(line):
                idx_s = f'{line_num}.{col_base + m.start()}'
                idx_e = f'{line_num}.{col_base + m.end()}'
                tag = f'url_{abs(hash(m.group())) % 100000}'
                try:
                    self.output.tag_add(tag, idx_s, idx_e)
                    self.output.tag_configure(tag, foreground='#61afef', underline=True)
                    self.output.tag_bind(tag, '<Button-1>',
                                         lambda e, url=m.group(): webbrowser.open(url))
                    self.output.tag_bind(tag, '<Enter>',
                                         lambda e: self.output.config(cursor='hand2'))
                    self.output.tag_bind(tag, '<Leave>',
                                         lambda e: self.output.config(cursor=''))
                except tk.TclError:
                    pass

    # ------------------------------------------------------------------
    # prompt / env / venv
    # ------------------------------------------------------------------

    def dirname(self):
        return os.path.basename(self.cwd.rstrip('\\/')) or self.cwd

    def update_prompt(self):
        tag = f'({os.path.basename(self.venv)}) ' if self.venv else ''
        if self.running:
            # feature #1: running = "input mode" indicator
            self.prompt.config(text=f'{tag}... ', fg=THEME['term_info'])
        else:
            self.prompt.config(text=f'{tag}{self.dirname()} >', fg=THEME['term_prompt'])

    def env(self):
        env = dict(os.environ, PYTHONUNBUFFERED='1', PYTHONIOENCODING='utf-8', NO_COLOR='1')
        if self.venv:
            env['VIRTUAL_ENV'] = self.venv
            env['PATH'] = venv_bin(self.venv) + os.pathsep + env.get('PATH', '')
            env.pop('PYTHONHOME', None)
        return env

    def _abs(self, path):
        path = os.path.expandvars(os.path.expanduser(path.strip('"\'')))
        if os.name != 'nt':
            path = path.replace('\\', '/')
        return os.path.normpath(path if os.path.isabs(path) else os.path.join(self.cwd, path))

    def activate(self, venv):
        venv = self._abs(venv)
        if not os.path.isfile(os.path.join(venv, 'pyvenv.cfg')):
            self.append(f'activate: not a virtual environment: {venv}\n', 'err')
            return False
        self.venv = venv
        self.update_prompt()
        self.append(f'\u2192 activated {venv}\n', 'info')
        # feature #16: env banner
        self.append(f'   VIRTUAL_ENV={venv}\n', 'info')
        self.app._refresh_term_tabs()
        return True

    def deactivate(self):
        if self.venv:
            self.venv = None
            self.update_prompt()
            self.append('\u2192 deactivated\n', 'info')
        else:
            self.append('no virtual environment is active\n', 'err')

    def _venv_created_by(self, cmd):
        for rx in VENV_CREATE:
            m = rx.search(cmd.strip())
            if m:
                return m.group(1) or '.venv'
        return None

    def set_cwd(self, path):
        self.cwd = path
        self.update_prompt()
        # feature #15: optional explorer sync (off by default)
        if getattr(self.app, 'sync_terminal_cd', False):
            try:
                self.app._reveal_in_tree(path)
            except Exception:
                pass

    # ------------------------------------------------------------------
    # output
    # ------------------------------------------------------------------

    def append(self, s, tag=None):
        s = s if isinstance(s, str) else str(s)
        o = self.output
        at_bottom = o.yview()[1] >= 0.999
        o.config(state='normal')
        start = o.index('end-1c')
        base = (tag,) if tag else ()
        if '\x1b' in s:
            for text, ansi_tags in self._parse_ansi(s):
                if not text:
                    continue
                combined = ansi_tags + base
                if combined:
                    o.insert('end', text, combined)
                else:
                    o.insert('end', text)
        else:
            if base:
                o.insert('end', s, base)
            else:
                o.insert('end', s)
        end = o.index('end-1c')
        # feature #12: tag links
        self._tag_links(start, end)
        # feature #11: keep search tags consistent by re-running if active
        if self.search_pattern:
            self._highlight_all_matches(self.search_pattern)
        lines = int(o.index('end-1c').split('.')[0])
        if lines > TERM_MAX_LINES:
            o.delete('1.0', f'{lines - TERM_MAX_LINES}.0')
        o.config(state='disabled')
        if at_bottom:
            o.see('end')

    def clear(self):
        self.output.config(state='normal')
        self.output.delete('1.0', 'end')
        self.output.config(state='disabled')
        self.search_pattern = None
        self._search_last_end = None

    # ------------------------------------------------------------------
    # feature #1: stdin-aware Enter handler
    # ------------------------------------------------------------------

    def _looks_like_password_prompt(self):
        try:
            tail = self.output.get('end-200c', 'end-1c').lower()
        except tk.TclError:
            return False
        return 'password' in tail or 'passphrase' in tail

    def run_cmd(self, event=None):
        cmd = self.input.get()

        # feature #1: while a command runs, Enter feeds stdin
        if self.running and self.proc.stdin and not self.proc.stdin.closed:
            self.input.delete(0, 'end')
            if cmd and not self._looks_like_password_prompt():
                self.append(f'  {cmd}\n', 'info')
            try:
                self.proc.stdin.write((cmd + '\n').encode('utf-8'))
                self.proc.stdin.flush()
            except (OSError, ValueError) as e:
                self.append(f'[error writing to stdin: {e}]\n', 'err')
            return 'break'

        cmd = cmd.strip()
        self.input.delete(0, 'end')
        if not cmd:
            return 'break'

        self.history.append(cmd)
        self.hist_idx = len(self.history)
        self._persist_history()                       # feature #7
        self.append(f'{self.dirname()} > {cmd}\n', 'cmd')

        # reset after_done from any prior command
        self.after_done = None

        if cmd.lower() == 'deactivate':
            self.deactivate()
            return 'break'

        pieces = [c.strip() for c in cmd.split('&&')]
        script = parse_activate(pieces[-1])
        if script:
            if len(pieces) == 1:
                self.activate(os.path.dirname(os.path.dirname(self._abs(script))))
                return 'break'
            cmd = ' && '.join(pieces[:-1])
            self.after_done = lambda: self.activate(
                os.path.dirname(os.path.dirname(self._abs(script))))
        else:
            created = self._venv_created_by(pieces[-1])
            if created:
                self.after_done = lambda: self.activate(created)

        if cmd == 'cd' or cmd.startswith('cd ') or cmd.startswith('cd\t'):
            parts = cmd.split(None, 1)
            target = parts[1].strip().strip('"') if len(parts) > 1 else '~'
            target = os.path.expandvars(os.path.expanduser(target))
            new_dir = target if os.path.isabs(target) else os.path.join(self.cwd, target)
            new_dir = os.path.normpath(new_dir)
            if os.path.isdir(new_dir):
                self.set_cwd(new_dir)
                self.append(f'\u2192 {new_dir}\n', 'info')
            else:
                self.append(f'cd: no such directory: {target}\n', 'err')
            return 'break'

        try:
            env = self.env()
            common = dict(stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          cwd=self.cwd, env=env, bufsize=0)
            if os.name == 'nt':
                flags = subprocess.CREATE_NO_WINDOW
                ps = shutil.which('powershell') if USE_POWERSHELL else None
                if ps:
                    prefix = 'try { [Console]::OutputEncoding=[Text.Encoding]::UTF8 } catch {}; '
                    proc = subprocess.Popen(
                        [ps, '-NoLogo', '-NoProfile', '-Command', prefix + cmd],
                        creationflags=flags, **common)
                else:
                    proc = subprocess.Popen(cmd, shell=True,
                                            creationflags=flags, **common)
            else:
                proc = subprocess.Popen(['sh', '-c', cmd],
                                        start_new_session=True, **common)
        except Exception as e:
            self.after_done = None
            self.append(f'[error starting command: {e}]\n', 'err')
            return 'break'

        self.proc = proc
        self.command_start_time = time.perf_counter()          # feature #10
        self.running_command = cmd.split()[0] if cmd.split() else None  # feature #18
        self.update_prompt()                                    # feature #1
        q = self.queue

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
        self.app._refresh_term_tabs()
        return 'break'

    # ------------------------------------------------------------------
    # feature #1 + #10 + #18: poll loop
    # ------------------------------------------------------------------

    def poll(self):
        data = []
        done_rc = None
        try:
            while True:
                kind, value = self.queue.get_nowait()
                if kind == 'data':
                    data.append(value)
                else:
                    done_rc = value
        except queue.Empty:
            pass
        if data:
            text = ''.join(data)
            if len(text) > 65536:
                self._insert_chunked(text)
            else:
                self.append(text)
        if done_rc is not None:
            elapsed = (time.perf_counter() - self.command_start_time
                       if self.command_start_time else 0)
            # close stdin so the child sees EOF
            try:
                if self.proc and self.proc.stdin:
                    self.proc.stdin.close()
            except (OSError, ValueError):
                pass
            after, self.after_done = self.after_done, None
            if done_rc != 0:
                msg = f'[exit code {done_rc}'
                if elapsed >= 1.0:
                    msg += f' in {elapsed:.2f}s'
                msg += ']\n'
                self.append(msg, 'info')
            elif elapsed >= 1.0:
                self.append(f'[{elapsed:.2f}s]\n', 'info')
            self.proc = None
            self.command_start_time = None
            self.running_command = None
            self.update_prompt()
            if after and done_rc == 0:
                after()
            self.app._refresh_term_tabs()

    def _insert_chunked(self, text, chunk=8192):
        chunks = [text[i:i + chunk] for i in range(0, len(text), chunk)]
        self._flush_chunks(chunks)

    def _flush_chunks(self, chunks):
        if not chunks:
            return
        self.append(chunks.pop(0))
        if chunks:
            self.app.root.after_idle(lambda: self._flush_chunks(chunks))

    # ------------------------------------------------------------------
    # feature #4: process-tree kill
    # ------------------------------------------------------------------

    def stop(self, quiet=False):
        proc = self.proc
        if proc is not None and proc.poll() is None:
            try:
                if proc.stdin:
                    proc.stdin.close()
            except (OSError, ValueError):
                pass
            # POSIX: signal the whole process group
            if os.name != 'nt':
                try:
                    os.killpg(os.getpgid(proc.pid), 15)  # SIGTERM
                except (OSError, ProcessLookupError):
                    try:
                        proc.terminate()
                    except OSError:
                        pass
            else:
                try:
                    proc.terminate()
                except OSError:
                    pass

            def force_kill():
                if proc.poll() is None:
                    if os.name == 'nt':
                        try:
                            subprocess.run(['taskkill', '/F', '/T', '/PID', str(proc.pid)],
                                           capture_output=True, timeout=5)
                        except Exception:
                            try:
                                proc.kill()
                            except OSError:
                                pass
                    else:
                        try:
                            os.killpg(os.getpgid(proc.pid), 9)  # SIGKILL
                        except (OSError, ProcessLookupError):
                            try:
                                proc.kill()
                            except OSError:
                                pass

            self.app.root.after(2000, force_kill)
            if not quiet:
                self.append('[stopped]\n', 'info')
        elif not quiet:
            self.app.set_status('No terminal command running')

    # ------------------------------------------------------------------
    # history navigation
    # ------------------------------------------------------------------

    def history_up(self, event):
        self._rsearch_prefix = None
        if not self.history:
            return 'break'
        self.hist_idx = max(0, self.hist_idx - 1)
        self.input.delete(0, 'end')
        self.input.insert(0, self.history[self.hist_idx])
        return 'break'

    def history_down(self, event):
        self._rsearch_prefix = None
        if not self.history:
            return 'break'
        self.hist_idx = min(len(self.history), self.hist_idx + 1)
        self.input.delete(0, 'end')
        if self.hist_idx < len(self.history):
            self.input.insert(0, self.history[self.hist_idx])
        return 'break'


class TerminalMixin:
    # =====================================================================
    # Terminal tab
    # =====================================================================

    def _build_terminal_area(self, parent):
        bg = THEME['output_bg']
        self.term_strip = tk.Frame(parent, bg=bg, height=26)
        self.term_strip.pack(side='top', fill='x')
        tk.Frame(parent, height=1, bg=THEME['border']).pack(side='top', fill='x')
        self.term_holder = tk.Frame(parent, bg=bg)
        self.term_holder.pack(fill='both', expand=True)
        self.terms = []
        self.term = None
        self._term_counter = 0
        self._log_term = None
        self.new_terminal(focus=False)

    @property
    def term_cwd(self):
        return self.term.cwd

    @property
    def term_proc(self):
        return self.term.proc

    @property
    def term_input(self):
        return self.term.input

    def new_terminal(self, focus=True, title=None, cwd=None):
        self._term_counter += 1
        session = TerminalSession(self, self.term_holder,
                                  title or f'Terminal {self._term_counter}',
                                  cwd or self.tree_root)
        self.terms.append(session)
        self.select_terminal(session)
        if focus:
            self.focus_terminal()
        return session

    def select_terminal(self, session):
        if self.term is not None and self.term is not session:
            self.term.page.pack_forget()
        self.term = session
        session.page.pack(fill='both', expand=True)
        self._refresh_term_tabs()

    def close_terminal(self, session=None):
        session = session or self.term
        if session not in self.terms:
            return
        session.stop(quiet=True)
        idx = self.terms.index(session)
        self.terms.remove(session)
        session.page.destroy()
        if session is self._log_term:
            self._log_term = None
        if not self.terms:
            self.term = None
            self.new_terminal(focus=False)
        elif session is self.term:
            self.term = None
            self.select_terminal(self.terms[min(idx, len(self.terms) - 1)])
        else:
            self._refresh_term_tabs()
        if self.panel_tab == 'Terminal':
            self.term.input.focus_set()

    def cycle_terminal(self, step):
        if len(self.terms) > 1:
            i = self.terms.index(self.term)
            self.select_terminal(self.terms[(i + step) % len(self.terms)])
            self.term.input.focus_set()

    # feature #18: tab title shows the running command
    def _tab_label(self, session):
        if session.running:
            if session.running_command:
                return f'\u25cf {session.title} \u2014 {session.running_command}'
            return f'\u25cf {session.title}'
        return session.title

    def _refresh_term_tabs(self):
        strip = self.term_strip
        for child in strip.winfo_children():
            child.destroy()
        bg = THEME['output_bg']
        for s in self.terms:
            active = s is self.term
            cell = tk.Frame(strip, bg=THEME['tab_active'] if active else THEME['tab_inactive'])
            cell.pack(side='left', fill='y', padx=(0, 1))
            text = self._tab_label(s)
            lbl = tk.Label(cell, text=text, font=self.ui_small, cursor='hand2', padx=10,
                           bg=cell['bg'],
                           fg=THEME['tab_fg_active'] if active else THEME['tab_fg'])
            lbl.pack(side='left', fill='y')
            x = tk.Label(cell, text='\u2715', font=self.ui_small, cursor='hand2', padx=6,
                         bg=cell['bg'], fg=THEME['tab_fg'])
            x.pack(side='left', fill='y')
            self.tip(lbl, lambda s=s: f'{s.title}: {s.cwd}')
            self.tip(x, 'Close Terminal')
            lbl.bind('<Button-1>',
                     lambda e, s=s: (self.select_terminal(s), s.input.focus_set()))
            # feature #8: double-click to rename
            lbl.bind('<Double-Button-1>', lambda e, s=s: self._rename_terminal(s))
            x.bind('<Button-1>', lambda e, s=s: self.close_terminal(s))
            x.bind('<Enter>', lambda e, w=x: w.config(fg='#ffffff'))
            x.bind('<Leave>', lambda e, w=x: w.config(fg=THEME['tab_fg']))
        plus = tk.Label(strip, text='+', font=self.ui_bold, cursor='hand2', padx=10, bg=bg,
                        fg=THEME['icon_fg'])
        plus.pack(side='left', fill='y')
        plus.bind('<Button-1>', lambda e: self.new_terminal())
        self.tip(plus, 'New Terminal', 'Ctrl+Shift+`')

    # feature #8: session rename
    def _rename_terminal(self, session=None):
        session = session or self.term
        name = simpledialog.askstring('Rename terminal', 'Title:',
                                      initialvalue=session.title, parent=self.root)
        if name and name.strip():
            session.title = name.strip()
            self._refresh_term_tabs()

    def focus_terminal(self):
        self.show_output(True)
        self._select_tab('Terminal')
        self.term.input.focus_set()

    def _term_append(self, s, tag=None):
        self.term.append(s, tag)

    def clear_terminal(self):
        self.term.clear()

    def _update_term_prompt(self):
        for s in self.terms:
            s.update_prompt()

    def set_terminal_cwd(self, path):
        for s in self.terms:
            s.set_cwd(path)

    def _poll_term_output(self):
        for s in list(self.terms):
            s.poll()
        self.root.after(40, self._poll_term_output)

    def stop_terminal(self, all_sessions=False):
        if all_sessions:
            for s in self.terms:
                s.stop(quiet=True)
        else:
            self.term.stop()

    def _stop_any_terminal(self):
        for s in [self.term] + self.terms:
            if s.running:
                s.stop()
                return True
        return False

    # feature #9: save output
    def _save_output(self):
        session = self.term
        if not session:
            return
        path = filedialog.asksaveasfilename(
            defaultextension='.txt',
            filetypes=[('Text files', '*.txt'), ('All files', '*.*')],
            title='Save terminal output',
            parent=self.root,
        )
        if not path:
            return
        try:
            with open(path, 'w', encoding='utf-8') as f:
                f.write(session.output.get('1.0', 'end-1c'))
        except OSError as e:
            messagebox.showerror('Save failed', str(e))
            return
        self.set_status(f'Saved to {path}')

    # feature #14: snippet library
    def _snippets_file(self):
        d = os.path.join(os.path.expanduser('~'), '.myide')
        os.makedirs(d, exist_ok=True)
        return os.path.join(d, 'snippets.json')

    def _load_snippets(self):
        try:
            with open(self._snippets_file(), 'r', encoding='utf-8') as f:
                data = json.load(f)
                return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_snippets(self, data):
        try:
            with open(self._snippets_file(), 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, sort_keys=True, ensure_ascii=False)
        except OSError as e:
            self.set_status(f'Could not save snippets: {e}')

    def _insert_snippet(self, text):
        if not self.term:
            return
        self.term.input.delete(0, 'end')
        self.term.input.insert(0, text)
        self.term.input.focus_set()

    def _save_current_as_snippet(self):
        if not self.term:
            return
        current = self.term.input.get().strip()
        if not current:
            messagebox.showinfo('Save snippet', 'Type a command first.', parent=self.root)
            return
        name = simpledialog.askstring('Save snippet', 'Name:', parent=self.root)
        if not name or not name.strip():
            return
        snippets = self._load_snippets()
        snippets[name.strip()] = current
        self._save_snippets(snippets)
        self.set_status(f'Saved snippet "{name.strip()}"')

    def _manage_snippets(self):
        snippets = self._load_snippets()
        if not snippets:
            messagebox.showinfo('Snippets', 'No snippets saved.', parent=self.root)
            return
        names = sorted(snippets)
        choice = simpledialog.askstring(
            'Manage snippets',
            'Saved snippets:\n  ' + '\n  '.join(f'{n}: {snippets[n][:60]}' for n in names) +
            '\n\nName to delete (empty to cancel):',
            parent=self.root,
        )
        if choice and choice.strip() in snippets:
            del snippets[choice.strip()]
            self._save_snippets(snippets)
            self.set_status(f'Deleted snippet "{choice.strip()}"')