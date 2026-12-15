"""Command palette and go-to-line."""

import tkinter as tk


class PaletteMixin:
    # =====================================================================
    # command palette
    # =====================================================================

    def open_palette(self, prefill=''):
        self.palette.place(relx=0.5, y=46, anchor='n', width=600)
        self.palette.lift()
        self.palette_var.set(prefill)
        self._palette_filter()
        self.palette_entry.focus_force()
        self.palette_entry.icursor('end')

    def palette_goto(self):
        if self.current:
            self.open_palette(':')

    def close_palette(self):
        self.palette.place_forget()
        if self.current:
            self.current.text.focus_set()

    def _palette_focus_check(self):
        try:
            fw = self.root.focus_get()
        except (KeyError, tk.TclError):
            fw = None
        if fw not in (self.palette_entry, self.palette_list):
            self.palette.place_forget()

    def _palette_filter(self):
        q = self.palette_var.get()
        items = []
        if q.startswith(':'):
            n = q[1:].strip()
            if n.isdigit():
                items = [(f'Go to line {int(n)}', '', lambda v=int(n): self.goto_line(v))]
            else:
                items = [('Type a line number to go to...', '', None)]
        else:
            words = q.lower().split()
            for label, shortcut, fn in self.commands:
                if all(w in label.lower() for w in words):
                    items.append((label, shortcut, fn))
        self.palette_items = items
        self.palette_list.delete(0, 'end')
        for label, shortcut, _ in items:
            self.palette_list.insert('end', f'{label}      {shortcut}' if shortcut else label)
        if items:
            self.palette_list.selection_set(0)
            self.palette_list.activate(0)
        self.palette_list.config(height=max(1, min(10, len(items))))

    def _palette_move(self, step):
        n = len(self.palette_items)
        if not n:
            return
        sel = self.palette_list.curselection()
        idx = max(0, min(n - 1, (sel[0] if sel else 0) + step))
        self.palette_list.selection_clear(0, 'end')
        self.palette_list.selection_set(idx)
        self.palette_list.activate(idx)
        self.palette_list.see(idx)

    def _palette_run(self):
        sel = self.palette_list.curselection()
        if not sel:
            return
        fn = self.palette_items[sel[0]][2]
        self.close_palette()
        if fn:
            fn()
