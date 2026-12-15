"""s-py-editor plugin: serve the open folder with s-server (pip install s-server)."""

import importlib
import importlib.util
import os
import queue
import socket
import subprocess
import sys
import threading
import webbrowser
from tkinter import messagebox
from urllib.parse import quote

# Runs s-server with its /__browse folder picker switched off: any website open in
# your browser could POST to it and re-point the server at your whole drive.
# (The editor chooses the folder, so the picker isn't needed.)
# sys.path.pop(0) stops files in the current directory shadowing real modules.
LAUNCHER = (
    "import sys; sys.path.pop(0)\n"
    "from s_server import cli\n"
    "cli.handle_browse = lambda client, *a: cli.send_response("
    "client, '403 Forbidden', 'Folder picker is disabled in the editor')\n"
    "cli.main()\n"
)
READY_MARKER = '(localhost only)'      # printed by s-server once it is listening


def lan_ip():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(('10.255.255.255', 1))      # sends nothing, just picks a route
            return s.getsockname()[0]
    except OSError:
        return None


def free_port(start=8000):
    for port in range(start, start + 30):
        with socket.socket() as s:
            s.settimeout(0.2)
            if s.connect_ex(('127.0.0.1', port)) != 0:
                return port
    return None


def private_files(root):
    """Secrets that LAN sharing would expose (top two folder levels)."""
    found = []
    for folder, dirs, files in os.walk(root):
        rel = os.path.relpath(folder, root)
        found += [os.path.normpath(os.path.join(rel, n)) for n in files + dirs
                  if n == '.git' or n == '.env' or n.startswith('.env.')]
        depth = 0 if rel == '.' else rel.count(os.sep) + 1
        dirs[:] = [] if depth >= 1 else [d for d in dirs if d not in ('.git', 'node_modules')]
    return found


class SServer:
    def __init__(self, app):
        self.app = app
        self.proc = None
        self.root = None
        self.port = None
        self.lan = False
        self.open_url = None
        self.queue = queue.Queue()
        self.installing = False
        self._poll()

    @property
    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def _spawn(self, args, tag):
        kwargs = {}
        if os.name == 'nt':
            kwargs['creationflags'] = subprocess.CREATE_NO_WINDOW
        proc = subprocess.Popen(
            args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            encoding='utf-8', errors='replace', cwd=os.path.dirname(os.path.abspath(__file__)),
            env=dict(os.environ, PYTHONUNBUFFERED='1', PYTHONIOENCODING='utf-8'), **kwargs)

        def read():
            for line in proc.stdout:
                self.queue.put((tag, proc, line))
            proc.wait()
            self.queue.put((tag, proc, None))

        threading.Thread(target=read, daemon=True).start()
        return proc

    def _poll(self):
        try:
            while True:
                tag, proc, line = self.queue.get_nowait()
                if line is not None:
                    self.app.log(line)
                    if tag == 'server' and proc is self.proc and READY_MARKER in line:
                        self._ready()
                elif tag == 'install':
                    self.installing = False
                    importlib.invalidate_caches()
                    self.app.set_status('s-server installed. Run the command again'
                                        if proc.returncode == 0 else
                                        'Install failed (see Terminal tab)')
                elif proc is self.proc:
                    self.proc = None
                    self.app.set_status('s-server stopped')
        except queue.Empty:
            pass
        self.app.root.after(100, self._poll)

    def installed(self):
        if importlib.util.find_spec('s_server'):
            return True
        if not self.installing and messagebox.askyesno(
                'Install s-server', 's-server is not installed. Install it from PyPI now?'):
            self.installing = True
            self.app.show_log()
            self._spawn([sys.executable, '-m', 'pip', 'install', 's-server'], 'install')
        return False

    def start(self, lan):
        if not self.installed():
            return False
        root = os.path.abspath(self.app.tree_root)
        if lan:
            secrets = private_files(root)
            if secrets and not messagebox.askyesno(
                    'Private files in this folder',
                    'Anyone on your network with the access code could download these:\n\n'
                    + '\n'.join(secrets[:8]) + '\n\nShare anyway?', default='no'):
                return False
        self.stop()
        port = free_port()
        if port is None:
            self.app.set_status('No free port between 8000 and 8029')
            return False
        self.root, self.port, self.lan = root, port, lan
        self.open_url = f'http://127.0.0.1:{port}/'
        self.app.show_log()
        try:
            self.proc = self._spawn(
                [sys.executable, '-u', '-c', LAUNCHER, '-r', root, '-p', str(port),
                 '--host', '0.0.0.0' if lan else '127.0.0.1'], 'server')
        except OSError as e:
            self.app.set_status(f'Could not start s-server: {e}')
            return False
        return True

    def _ready(self):
        ip = lan_ip() if self.lan else None
        if ip:
            self.app.log(f'\n  On other devices open:  http://{ip}:{self.port}/\n'
                         '  and enter the access code above.\n')
        self.app.set_status(f's-server serving {os.path.basename(self.root)} on port {self.port}')
        if self.open_url:
            webbrowser.open(self.open_url)
            self.open_url = None

    def open_current(self):
        doc = self.app.current
        if not doc:
            self.app.set_status('Open a file first')
            return
        if (doc.dirty or not doc.path or not os.path.isfile(doc.path)) and not self.app.save_doc(doc):
            return
        root = os.path.abspath(self.app.tree_root)
        try:
            rel = os.path.relpath(doc.path, root)
        except ValueError:                      # different drive on Windows
            rel = '..'
        if rel == '..' or rel.startswith('..' + os.sep):
            self.app.set_status('That file is outside the open folder')
            return
        if not (self.running and self.root == root) and not self.start(lan=False):
            return
        url = f'http://127.0.0.1:{self.port}/{quote(rel.replace(os.sep, "/"))}'
        if self.open_url:                       # still starting: open once it's ready
            self.open_url = url
        else:
            webbrowser.open(url)

    def stop(self):
        if self.running:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
            self.app.set_status('s-server stopped')
        elif self.proc is None:
            return
        self.proc = None


def register(app):
    server = SServer(app)
    app.add_command('s-server: Serve Folder (this computer only)', lambda: server.start(lan=False))
    app.add_command('s-server: Share Folder on Network', lambda: server.start(lan=True))
    app.add_command('s-server: Open Current File', server.open_current)
    app.add_command('s-server: Stop', server.stop)
    app.on_quit(server.stop)
    return server
