"""Running code and the Output tab."""

import os
import sys
import codecs
import queue
import shutil
import subprocess
import tempfile
import textwrap
import threading
import webbrowser
import pathlib
import tkinter as tk

from .config import OUTPUT_MAX_LINES, THEME
from .runner import LAUNCHER, enclosing_loop


class RunningMixin:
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
        elif self._stop_any_terminal():
            pass
        else:
            self.set_status('Nothing running')
