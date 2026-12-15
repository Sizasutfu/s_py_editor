"""Bottom panel tabs and sizing."""

import tkinter as tk

from .config import (
    EDITOR_MIN_HEIGHT,
    OUTPUT_MIN_HEIGHT,
    SASH_WIDTH,
    SIDEBAR_WIDTH,
    THEME,
)


class PanelMixin:
    # =====================================================================
    # panel: tabs, sizing
    # =====================================================================

    def _select_tab(self, key):
        self.panel_tab = key
        for k, (lbl, under) in self.panel_tabs.items():
            active = k == key
            lbl.config(fg=THEME['tab_fg_active'] if active else THEME['tab_fg'])
            under.config(bg='#e7e7e7' if active else THEME['bg'])
        self.out_page.pack_forget()
        self.term_page.pack_forget()
        (self.out_page if key == 'Output' else self.term_page).pack(fill='both', expand=True)
        if key == 'Terminal':
            self.term_input.focus_set()

    def _current_tab(self):
        return self.panel_tab

    def toggle_output(self):
        self.show_output(not self.output_visible)

    def show_output(self, show=True):
        if show and not self.output_visible:
            self.vpane.add(self.panel, height=self.output_height, minsize=OUTPUT_MIN_HEIGHT, stretch='never')
            self.output_visible = True
        elif not show and self.output_visible:
            if not self.output_maximized:
                self.root.update_idletasks()
                h = self.panel.winfo_height()
                if h > OUTPUT_MIN_HEIGHT:
                    self.output_height = h
            self.vpane.forget(self.panel)
            self.output_visible = False
            self.output_maximized = False
            self.max_btn.config(text='\u25B2')
        if self.current:
            self.root.after_idle(self.current.gutter.redraw)

    def _set_sash_y(self, y):
        total = self.vpane.winfo_height()
        y = max(EDITOR_MIN_HEIGHT, min(total - OUTPUT_MIN_HEIGHT - SASH_WIDTH, int(y)))
        try:
            self.vpane.sash_place(0, 0, y)
        except tk.TclError:
            pass
        if self.current:
            self.root.after_idle(self.current.gutter.redraw)

    def _drag_output(self, event):
        if not self.output_visible:
            return
        self.output_maximized = False
        self.max_btn.config(text='\u25B2')
        self._set_sash_y(event.y_root - self.vpane.winfo_rooty())

    def resize_output(self, delta):
        if not self.output_visible:
            self.show_output(True)
            return
        self.root.update_idletasks()
        _, y = self.vpane.sash_coord(0)
        self.output_maximized = False
        self.max_btn.config(text='\u25B2')
        self._set_sash_y(y - delta)

    def toggle_maximize_output(self):
        if not self.output_visible:
            self.show_output(True)
        self.root.update_idletasks()
        if not self.output_maximized:
            _, y = self.vpane.sash_coord(0)
            self._restore_sash_y = y
            self._set_sash_y(0)
            self.output_maximized = True
            self.max_btn.config(text='\u25BC')
        else:
            if self._restore_sash_y is not None:
                self._set_sash_y(self._restore_sash_y)
            else:
                self._set_sash_y(self.vpane.winfo_height() - self.output_height)
            self.output_maximized = False
            self.max_btn.config(text='\u25B2')

    def toggle_sidebar(self):
        if self.sidebar_visible:
            self.hpane.forget(self.sidebar)
        else:
            self.hpane.add(self.sidebar, before=self.right, width=SIDEBAR_WIDTH, minsize=140, stretch='never')
        self.sidebar_visible = not self.sidebar_visible
        self.act_explorer.set_active(self.sidebar_visible)
        if self.current:
            self.root.after_idle(self.current.gutter.redraw)

    def clear_panel(self):
        if self.panel_tab == 'Terminal':
            self.clear_terminal()
        else:
            self.clear_output()
