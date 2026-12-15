"""Find and replace bar."""

import tkinter as tk

from .config import MAX_FIND_MATCHES, THEME


class FindMixin:
    # =====================================================================
    # find / replace
    # =====================================================================

    def open_find(self, replace=False):
        d = self.current
        if not d:
            return
        t = d.text
        self.find_visible = True
        self.find_bar.place(in_=self.editor_stack, relx=1.0, x=-26, y=4, anchor='ne')
        self.find_bar.lift()
        self._set_replace_row(replace or self.replace_visible)

        if t.tag_ranges('sel'):
            sel = t.get('sel.first', 'sel.last')
            if sel and '\n' not in sel:
                self.find_var.set(sel)
        self.find_entry.focus_set()
        self.find_entry.select_range(0, 'end')
        self.find_entry.icursor('end')
        self._find_refresh(move=True)

    def close_find(self):
        if not self.find_visible:
            return
        self.find_visible = False
        self.find_bar.place_forget()
        d = self.current
        if d:
            t = d.text
            if 0 <= self.find_idx < len(self.find_matches):
                s, e = self.find_matches[self.find_idx]
                t.tag_remove('sel', '1.0', 'end')
                t.tag_add('sel', s, e)
                t.mark_set('insert', e)
            t.tag_remove('find_match', '1.0', 'end')
            t.tag_remove('find_current', '1.0', 'end')
            t.focus_set()
        self.find_matches = []
        self.find_idx = -1

    def _toggle_replace_row(self):
        self._set_replace_row(not self.replace_visible)

    def _set_replace_row(self, show):
        self.replace_visible = show
        if show:
            self.replace_row.pack(fill='x', padx=4, pady=(0, 4))
            self.find_toggle.config(text='\u25BE')
        else:
            self.replace_row.pack_forget()
            self.find_toggle.config(text='\u25B8')

    def _toggle_case(self):
        self.find_case.set(not self.find_case.get())
        self.find_case_btn.config(bg=THEME['accent'] if self.find_case.get() else THEME['widget'],
                                  fg='#ffffff' if self.find_case.get() else THEME['icon_fg'])
        self._find_refresh(move=True)

    def _find_refresh(self, move=False):
        self._find_job = None
        d = self.current
        self.find_matches = []
        self.find_idx = -1
        if not d:
            return
        t = d.text
        t.tag_remove('find_match', '1.0', 'end')
        t.tag_remove('find_current', '1.0', 'end')
        pat = self.find_var.get()
        if not self.find_visible or not pat:
            self.find_count.config(text='')
            return

        cnt = tk.IntVar()
        idx = '1.0'
        while len(self.find_matches) < MAX_FIND_MATCHES:
            pos = t.search(pat, idx, stopindex='end', nocase=not self.find_case.get(), count=cnt)
            if not pos or cnt.get() <= 0:
                break
            end = t.index(f'{pos}+{cnt.get()}c')
            self.find_matches.append((pos, end))
            idx = end

        if not self.find_matches:
            self.find_count.config(text='No results')
            return

        flat = [x for pair in self.find_matches for x in pair]
        for k in range(0, len(flat), 4000):
            t.tag_add('find_match', *flat[k:k + 4000])

        start = 0
        for i, (s, _e) in enumerate(self.find_matches):
            if t.compare(s, '>=', 'insert'):
                start = i
                break
        self._find_set_current(start, move_cursor=False)

    def _find_set_current(self, i, move_cursor=True):
        d = self.current
        if not d or not self.find_matches:
            return
        t = d.text
        t.tag_remove('find_current', '1.0', 'end')
        self.find_idx = i
        s, e = self.find_matches[i]
        t.tag_add('find_current', s, e)
        t.see(s)
        if move_cursor:
            t.mark_set('insert', s)
        more = '+' if len(self.find_matches) >= MAX_FIND_MATCHES else ''
        self.find_count.config(text=f'{i + 1} of {len(self.find_matches)}{more}')

    def _find_step(self, direction):
        if not self.find_matches:
            self._find_refresh(move=True)
            return
        i = (self.find_idx + direction) % len(self.find_matches)
        self._find_set_current(i, move_cursor=True)

    def _replace_one(self):
        d = self.current
        if not d or not self.find_matches:
            return
        t = d.text
        i = self.find_idx if 0 <= self.find_idx < len(self.find_matches) else 0
        s, e = self.find_matches[i]
        repl = self.replace_var.get()
        t.edit_separator()
        t.delete(s, e)
        t.insert(s, repl)
        t.edit_separator()
        t.mark_set('insert', f'{s}+{len(repl)}c')
        self._find_refresh(move=True)

    def _replace_all(self):
        d = self.current
        if not d or not self.find_matches:
            return
        t = d.text
        repl = self.replace_var.get()
        n = len(self.find_matches)
        t.edit_separator()
        for s, e in reversed(self.find_matches):
            t.delete(s, e)
            t.insert(s, repl)
        t.edit_separator()
        self.set_status(f'Replaced {n} occurrence{"s" if n != 1 else ""}')
        self._find_refresh(move=False)
