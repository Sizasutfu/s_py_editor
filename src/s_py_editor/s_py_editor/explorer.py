"""Sidebar file tree."""

import os
import shutil
import subprocess
import sys
import tkinter as tk
from tkinter import messagebox, simpledialog

from .languages import icon_kind_for


class ExplorerMixin:
    # =====================================================================
    # explorer tree
    # =====================================================================

    # --- keyboard bindings (feature #1) ----------------------------------

    def _bind_tree_keys(self):
        """Bind keyboard shortcuts on the tree (idempotent)."""
        if getattr(self, '_tree_keys_bound', False):
            return
        for seq in ('<Right>', '<Left>', '<F2>', '<Delete>'):
            self.tree.bind(seq, self._on_tree_key)
        self.tree.tag_configure('cut', foreground='gray')
        self._tree_keys_bound = True

    def _on_tree_key(self, event):
        node = self.tree.focus()
        if not node:
            kids = self.tree.get_children('')
            if not kids:
                return 'break'
            node = kids[0]
            self.tree.focus(node)
            self.tree.selection_set(node)
            return 'break'
        path = self.node_path.get(node)
        if not path:
            return 'break'
        ks = event.keysym
        if ks == 'Right':
            if os.path.isdir(path) and path not in self.open_dirs:
                self._open_dir(node)
            else:
                kids = self.tree.get_children(node)
                if kids:
                    self.tree.focus(kids[0])
                    self.tree.selection_set(kids[0])
        elif ks == 'Left':
            if os.path.isdir(path) and path in self.open_dirs:
                self._close_dir(node)
            else:
                parent = self.tree.parent(node)
                if parent:
                    self.tree.focus(parent)
                    self.tree.selection_set(parent)
        elif ks == 'F2':
            self._ctx_rename(path)
        elif ks == 'Delete':
            self._ctx_delete(path)
        return 'break'

    # ---------------------------------------------------------------------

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
        self._bind_tree_keys()          # <-- feature #1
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
        # feature #2: show cut state
        clip = getattr(self, '_clip', None)
        cut_src = clip[0] if clip and clip[1] else None
        for name in entries:
            full = os.path.join(path, name)
            if os.path.isdir(full):
                child = self.tree.insert(parent, 'end', text=name, image=self._icon('folder', 'right'))
                self.tree.insert(child, 'end')       # placeholder so it can be expanded
            else:
                child = self.tree.insert(parent, 'end', text=name, image=self._icon(icon_kind_for(name), None))
            if cut_src and full == cut_src:
                self.tree.item(child, tags=('cut',))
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
        # ---- feature #2: clipboard menu items ----
        if path:
            m.add_separator()
            m.add_command(label='Copy', command=lambda: self._ctx_copy(path, cut=False))
            m.add_command(label='Cut', command=lambda: self._ctx_copy(path, cut=True))
        clip = getattr(self, '_clip', None)
        if clip and os.path.exists(clip[0]):
            label = 'Paste (move here)' if clip[1] else 'Paste here'
            m.add_command(label=label, command=lambda: self._ctx_paste(target_dir))
        # ---- feature #3: copy path / reveal ----
        m.add_separator()
        m.add_command(label='Copy Path', command=lambda: self._ctx_copy_path(path or target_dir))
        m.add_command(label='Reveal in File Manager',
                      command=lambda: self._ctx_reveal(path or target_dir))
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
        self._remap_paths(path, new)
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
        # feature #2: clear clipboard if the cut source was deleted
        clip = getattr(self, '_clip', None)
        if clip and (clip[0] == path or clip[0].startswith(path + os.sep)):
            self._clip = None
        for d in list(self.docs):
            if d.path and (d.path == path or d.path.startswith(path + os.sep)):
                self.close_doc(d, force=True)
        self.refresh_tree()

    # ----- feature #2: copy / cut / paste -------------------------------

    def _ctx_copy(self, path, cut=False):
        """Remember path for paste. If cut, dim it in the tree."""
        self._clip = (path, cut)
        # clear any previous cut tag
        for n in list(self.path_node.values()):
            try:
                if 'cut' in self.tree.item(n, 'tags'):
                    self.tree.item(n, tags=())
            except tk.TclError:
                pass
        if cut:
            node = self.path_node.get(path)
            if node:
                try:
                    self.tree.item(node, tags=('cut',))
                except tk.TclError:
                    pass

    def _ctx_paste(self, directory):
        clip = getattr(self, '_clip', None)
        if not clip:
            return
        src, cut = clip
        if not os.path.exists(src):
            messagebox.showerror('Source missing', src)
            self._clip = None
            return
        dst = os.path.join(directory, os.path.basename(src))
        src_abs = os.path.abspath(src)
        dst_abs = os.path.abspath(dst)
        if src_abs == dst_abs:
            return  # no-op: same location
        if os.path.isdir(src):
            dir_abs = os.path.abspath(directory)
            if dir_abs == src_abs or dir_abs.startswith(src_abs + os.sep):
                messagebox.showerror('Invalid paste', 'Cannot paste a folder into itself.')
                return
        if os.path.exists(dst):
            messagebox.showerror('Already exists', dst)
            return
        try:
            if cut:
                shutil.move(src, dst)
            elif os.path.isdir(src):
                shutil.copytree(src, dst)
            else:
                shutil.copy2(src, dst)
        except OSError as e:
            messagebox.showerror('Paste failed', str(e))
            return
        if cut:
            self._clip = None
            self._remap_paths(src, dst)
        self.open_dirs.add(directory)
        self.refresh_tree()

    def _remap_paths(self, old, new):
        """Update open docs, open_dirs, breadcrumb, title after a move/rename."""
        for d in self.docs:
            if not d.path:
                continue
            if d.path == old:
                d.path = new
            elif d.path.startswith(old + os.sep):
                d.path = new + d.path[len(old):]
            else:
                continue
            self._refresh_tab(d)
            self.highlight(d)
            self._check_syntax(d)
        if self.current:
            self._update_lang(self.current)
        self.open_dirs = {(new + p[len(old):]) if (p == old or p.startswith(old + os.sep)) else p
                          for p in self.open_dirs}
        self._update_breadcrumb()
        self.update_title()

    # ----- feature #3: copy path / reveal in file manager ---------------

    def _ctx_copy_path(self, path):
        self.root.clipboard_clear()
        self.root.clipboard_append(path)

    def _ctx_reveal(self, path):
        p = os.path.abspath(path)
        try:
            if sys.platform == 'win32':
                subprocess.Popen(f'explorer /select,"{os.path.normpath(p)}"')
            elif sys.platform == 'darwin':
                subprocess.Popen(['open', '-R', p])
            else:
                parent = os.path.dirname(p)
                subprocess.Popen(['xdg-open', parent if parent else p])
        except OSError as e:
            messagebox.showerror('Could not reveal', str(e))