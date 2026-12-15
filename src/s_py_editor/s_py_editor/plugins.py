"""Plugin loading and the plugin API."""

import os
import traceback
import importlib.util
import tkinter as tk

from .config import PLUGIN_DIR


class PluginsMixin:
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
        """Plugin API: write to the 'Plugins' terminal tab (created on first use)."""
        if self._log_term is None or self._log_term not in self.terms:
            current = self.term
            self._log_term = self.new_terminal(focus=False, title='Plugins')
            self.select_terminal(current)
        self._log_term.append(text)

    def show_log(self):
        """Plugin API: bring the Plugins terminal tab into view."""
        self.log('')
        self.show_output(True)
        self._select_tab('Terminal')
        self.select_terminal(self._log_term)
