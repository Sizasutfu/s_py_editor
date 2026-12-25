"""s-py-editor plugin: format Python files with Black (pip install black)."""

import difflib
import importlib
import importlib.util
import os
import queue
import subprocess
import sys
import threading
from tkinter import messagebox

# sys.path.pop(0) stops files in the current directory shadowing real modules.
LAUNCHER = (
    "import sys; sys.path.pop(0)\n"
    "from black import patched_main\n"
    "patched_main()\n"
)


def split_lines(text):
    """Split on '\\n' only, the same way tk.Text counts lines."""
    parts = text.split('\n')
    lines = [p + '\n' for p in parts[:-1]]
    if parts[-1]:
        lines.append(parts[-1])
    return lines


class Formatter:
    def __init__(self, app):
        self.app = app
        self.queue = queue.Queue()
        self.busy = False
        self._poll()

    def _run(self, args, data, cwd, done):
        """Run a subprocess off the UI thread; done(code, out, err) runs on it."""
        kwargs = {}
        if os.name == 'nt':
            kwargs['creationflags'] = subprocess.CREATE_NO_WINDOW

        def work():
            try:
                r = subprocess.run(
                    args, input=data, capture_output=True, cwd=cwd, timeout=300,
                    env=dict(os.environ, PYTHONIOENCODING='utf-8'), **kwargs)
                result = (r.returncode, r.stdout.decode('utf-8', 'replace'),
                          r.stderr.decode('utf-8', 'replace'))
            except (OSError, subprocess.TimeoutExpired) as e:
                result = (1, '', str(e))
            self.queue.put((done, result))

        self.busy = True
        threading.Thread(target=work, daemon=True).start()

    def _poll(self):
        try:
            while True:
                done, result = self.queue.get_nowait()
                self.busy = False
                done(*result)
        except queue.Empty:
            pass
        self.app.root.after(100, self._poll)

    def _install(self):
        if not messagebox.askyesno(
                'Install Black', 'Black is not installed. Install it from PyPI now?'):
            return
        self.app.set_status('Installing Black...')

        def done(code, out, err):
            importlib.invalidate_caches()
            if code == 0:
                self.app.set_status('Black installed. Run Format Document again')
            else:
                self.app.log(out + err)
                self.app.show_log()
                self.app.set_status('Install failed (see Terminal tab)')

        self._run([sys.executable, '-m', 'pip', 'install', 'black'], None, None, done)

    def format_current(self):
        doc = self.app.current
        if not doc:
            self.app.set_status('Open a file first')
            return
        if not doc.is_python:
            self.app.set_status('Only Python files can be formatted for now')
            return
        if self.busy:
            self.app.set_status('Formatter is busy')
            return
        if not importlib.util.find_spec('black'):
            self._install()
            return

        source = doc.text.get('1.0', 'end-1c')
        if not source.strip():
            return
        # --stdin-filename lets Black find the project's pyproject.toml
        path = os.path.abspath(doc.path) if doc.path else None
        args = [sys.executable, '-c', LAUNCHER, '-q']
        if path:
            args += ['--stdin-filename', path]
        args.append('-')
        cwd = os.path.dirname(path) if path else None
        if cwd and not os.path.isdir(cwd):
            cwd = None

        def done(code, out, err):
            if doc not in self.app.docs:
                return
            if code != 0:
                self.app.log(f'\nFormat failed for {doc.name}:\n{err}')
                self.app.show_log()
                self.app.set_status('Format failed (see Terminal tab)')
                return
            if doc.text.get('1.0', 'end-1c') != source:
                self.app.set_status('File changed while formatting. Run it again')
                return
            result = out.replace('\r\n', '\n')
            if not result or result == source:
                self.app.set_status('No formatting changes')
                return
            self._apply(doc, source, result)
            self.app.set_status(f'Formatted {doc.name}')

        self.app.set_status('Formatting...')
        self._run(args, source.encode('utf-8'), cwd, done)

    def _apply(self, doc, old_text, new_text):
        """Replace only the changed lines, as a single undo step."""
        text = doc.text
        old, new = split_lines(old_text), split_lines(new_text)
        cursor = text.index('insert')
        top = text.yview()[0]
        ops = difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes()

        def index(i):
            return f'{i + 1}.0' if i < len(old) else 'end-1c'

        text.configure(autoseparators=False)
        text.edit_separator()
        try:
            # bottom-up, so earlier line numbers stay valid
            for tag, i1, i2, j1, j2 in reversed(ops):
                if tag == 'equal':
                    continue
                start = index(i1)
                if i2 > i1:
                    text.delete(start, index(i2))
                if j2 > j1:
                    text.insert(start, ''.join(new[j1:j2]))
        finally:
            text.edit_separator()
            text.configure(autoseparators=True)

        # keep the cursor on the same code when lines above it moved
        line, col = map(int, cursor.split('.'))
        row = line - 1
        for tag, i1, i2, j1, j2 in ops:
            if i1 <= row < i2:
                row = j1 + (row - i1 if tag == 'equal' else min(row - i1, max(j2 - j1 - 1, 0)))
                break
        text.mark_set('insert', f'{row + 1}.{col}')
        text.yview_moveto(top)


def register(app):
    formatter = Formatter(app)
    app.add_command('Format Document (Shift+Alt+F)', formatter.format_current)

    def shortcut(event):
        formatter.format_current()
        return 'break'

    app.root.bind_all('<Shift-Alt-F>', shortcut)
    return formatter