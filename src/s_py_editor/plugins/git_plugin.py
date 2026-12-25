"""s-py-editor plugin: git status, diff and commit for the open folder."""

import os
import queue
import shutil
import subprocess
import threading
from tkinter import messagebox, simpledialog

MAX_OUTPUT = 100_000      # characters of diff shown, so a huge diff can't freeze the UI
CONFLICTS = {'DD', 'AU', 'UD', 'UA', 'DU', 'AA', 'UU'}


def looks_private(path):
    name = os.path.basename(path.strip('"').rstrip('/')).lower()
    return (name == '.env' or name.startswith('.env.') or name in ('id_rsa', 'id_ed25519')
            or name.endswith(('.pem', '.key', '.keystore', '.jks')))


class Git:
    def __init__(self, app):
        self.app = app
        self.queue = queue.Queue()
        self.busy = False
        self._poll()

    def _poll(self):
        try:
            while True:
                done, result = self.queue.get_nowait()
                self.busy = False
                done(*result)
        except queue.Empty:
            pass
        self.app.root.after(100, self._poll)

    def _run(self, commands, done):
        """Run git commands in order off the UI thread, stopping at the first failure.
        done(ok, outputs) runs on the UI thread."""
        root = os.path.abspath(self.app.tree_root)
        kwargs = {}
        if os.name == 'nt':
            kwargs['creationflags'] = subprocess.CREATE_NO_WINDOW

        def work():
            ok, outputs = True, []
            for args in commands:
                try:
                    r = subprocess.run(
                        ['git', '--no-pager', '-c', 'core.quotepath=false',
                         '-c', 'color.ui=false', *args],
                        cwd=root, stdin=subprocess.DEVNULL, capture_output=True,
                        encoding='utf-8', errors='replace', timeout=120,
                        env=dict(os.environ, GIT_TERMINAL_PROMPT='0'), **kwargs)
                    ok = r.returncode == 0
                    outputs.append(r.stdout if ok else r.stdout + r.stderr)
                except (OSError, subprocess.TimeoutExpired) as e:
                    ok = False
                    outputs.append(str(e))
                if not ok:
                    break
            self.queue.put((done, (ok, outputs)))

        self.busy = True
        threading.Thread(target=work, daemon=True).start()

    def _ready(self):
        if not shutil.which('git'):
            self.app.set_status('Git is not installed or not on PATH')
            return False
        if self.busy:
            self.app.set_status('Git is busy')
            return False
        return True

    def _show(self, title, body):
        if len(body) > MAX_OUTPUT:
            body = body[:MAX_OUTPUT] + '\n... output cut off ...\n'
        self.app.log(f'\n=== {title} ===\n{body.rstrip()}\n')
        self.app.show_log()

    def _fail(self, outputs):
        self._show('git error', outputs[-1])
        self.app.set_status('Git failed (see Terminal tab)')

    def status(self):
        if not self._ready():
            return

        def done(ok, outputs):
            if not ok:
                return self._fail(outputs)
            self._show('git status', outputs[0])
            self.app.set_status('Git status shown in the Plugins tab')

        self._run([['status', '--short', '--branch', '-uall']], done)

    def diff(self):
        if not self._ready():
            return

        def done(ok, outputs):
            if not ok:
                return self._fail(outputs)
            staged, unstaged = outputs
            parts = []
            if staged:
                parts.append('--- Staged ---\n' + staged)
            if unstaged:
                parts.append('--- Not staged ---\n' + unstaged)
            self._show('git diff (saved files; new untracked files are listed by Status)',
                       '\n'.join(parts) or 'No changes to tracked files.')
            self.app.set_status('Git diff shown in the Plugins tab')

        self._run([['diff', '--cached'], ['diff']], done)

    def commit(self):
        if not self._ready():
            return
        unsaved = [d for d in self.app.docs if d.dirty and d.path]
        if unsaved:
            answer = messagebox.askyesnocancel(
                'Unsaved files',
                'Save these before committing?\n\n' + '\n'.join(d.name for d in unsaved[:10]))
            if answer is None:
                return
            if answer:
                for d in unsaved:
                    if not self.app.save_doc(d):
                        return
        self._run([['status', '--porcelain', '-uall']], self._ask_commit)

    def _ask_commit(self, ok, outputs):
        if not ok:
            return self._fail(outputs)
        lines = outputs[0].splitlines()
        if not lines:
            self.app.set_status('Nothing to commit')
            return
        if any(line[:2] in CONFLICTS for line in lines):
            self._show('Resolve these conflicts first', outputs[0])
            return

        staged = [line for line in lines if line[0] not in ' ?']
        chosen = staged or lines
        self._show('Files to be committed', '\n'.join(chosen))

        private = [line[3:] for line in chosen if looks_private(line[3:])]
        if private and not messagebox.askyesno(
                'Possible secrets',
                'These look private:\n\n' + '\n'.join(private[:8]) + '\n\nCommit them anyway?',
                default='no'):
            return
        if not staged and not messagebox.askyesno(
                'Stage all changes',
                f'Nothing is staged. Stage all {len(lines)} changed files and commit?\n\n'
                'The list is in the Plugins tab.'):
            return

        message = simpledialog.askstring('Commit', 'Commit message:', parent=self.app.root)
        if not message or not message.strip():
            self.app.set_status('Commit cancelled')
            return
        if not self._ready():
            return

        def done(ok, outputs):
            if not ok:
                return self._fail(outputs)
            self._show('git commit', outputs[-1])
            self.app.set_status('Committed')

        commands = [] if staged else [['add', '-A']]
        commands.append(['commit', '-m', message.strip()])
        self._run(commands, done)


def register(app):
    git = Git(app)
    app.add_command('Git: Status', git.status)
    app.add_command('Git: Diff', git.diff)
    app.add_command('Git: Commit', git.commit)
    return git