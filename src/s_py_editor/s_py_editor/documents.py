"""Open, close, save and tab handling."""

import os
import re
import tkinter as tk
from tkinter import filedialog, messagebox

from .config import APP_NAME, AUTOSAVE_DELAY_MS, THEME
from .document import Doc
from .languages import detect_indent, icon_kind_for
from .utils import find_git_branch


class DocumentsMixin:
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

        self.tip(name, lambda d=doc: d.path or d.name)
        self.tip(close, 'Close', 'Ctrl+W')

        doc.tab = {'frame': tab, 'strip': strip, 'row': row, 'icon': icon, 'name': name, 'close': close}

        for w in (tab, strip, row, icon, name):
            w.bind('<Button-1>', lambda e, d=doc: self.switch_to(d))
            w.bind('<Button-2>', lambda e, d=doc: self.close_doc(d))
        close.bind('<Button-1>', lambda e, d=doc: (self.close_doc(d), 'break')[1])
        # drag a tab left or right to reorder it
        for w in (tab, strip, row, icon, name):
            w.bind('<ButtonPress-1>', lambda e, d=doc: self._tab_press(d, e), add='+')
            w.bind('<B1-Motion>', lambda e, d=doc: self._tab_drag(d, e))
            w.bind('<ButtonRelease-1>', lambda e, d=doc: self._tab_release(d), add='+')
        for w in (tab, strip, row, icon, name, close):
            w.bind('<Enter>', lambda e, d=doc: self._tab_hover(d, True), add='+')
            w.bind('<Leave>', lambda e, d=doc: self.root.after(15, self._tab_hover_check, d), add='+')

        tab.pack(side='left', fill='y', padx=(0, 1))
        self._refresh_tab(doc)

    # ----- reordering tabs -----

    TAB_DRAG_THRESHOLD = 5

    def _tab_press(self, doc, event):
        self._drag = {'doc': doc, 'x': event.x_root, 'active': False}

    def _tab_drag(self, doc, event):
        drag = getattr(self, '_drag', None)
        if not drag or drag['doc'] is not doc or doc not in self.docs:
            return
        if not drag['active']:
            if abs(event.x_root - drag['x']) < self.TAB_DRAG_THRESHOLD:
                return
            drag['active'] = True
            doc.tab['frame'].config(cursor='fleur')
        # the dragged tab goes after every other tab whose centre is left of the pointer
        new = 0
        for other in self.docs:
            if other is doc or other.tab is None:
                continue
            f = other.tab['frame']
            if event.x_root > f.winfo_rootx() + f.winfo_width() / 2:
                new += 1
        if new != self.docs.index(doc):
            self._move_tab(doc, new)

    def _tab_release(self, doc):
        drag = getattr(self, '_drag', None)
        self._drag = None
        if drag and drag['active'] and doc.tab is not None:
            doc.tab['frame'].config(cursor='')

    def _move_tab(self, doc, index):
        self.docs.remove(doc)
        self.docs.insert(max(0, min(len(self.docs), index)), doc)
        for d in self.docs:
            if d.tab is not None:
                d.tab['frame'].pack_forget()
        for d in self.docs:
            if d.tab is not None:
                d.tab['frame'].pack(side='left', fill='y', padx=(0, 1))

    def move_current_tab(self, step):
        """Move the active tab one place left (-1) or right (+1)."""
        d = self.current
        if d and d in self.docs:
            i = self.docs.index(d) + step
            if 0 <= i < len(self.docs):
                self._move_tab(d, i)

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
            self.set_terminal_cwd(self.tree_root)
            self.open_dirs.clear()
            self.refresh_tree()
            self._update_breadcrumb()
            self.update_title()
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