"""Small custom Tk widgets."""

import tkinter as tk

from .config import ACTIVITY_WIDTH, THEME


# ---------- Widgets ----------

class LineNumbers(tk.Canvas):
    def __init__(self, master, text_widget, font):
        super().__init__(master, width=48, highlightthickness=0, bd=0, bg=THEME['bg'])
        self.text = text_widget
        self.font = font

    def redraw(self):
        self.delete('all')
        t = self.text
        last = int(t.index('end-1c').split('.')[0])
        width = self.font.measure('0' * max(3, len(str(last)))) + 30
        if int(self['width']) != width:
            self.config(width=width)

        cur = t.index('insert').split('.')[0]
        i = t.index('@0,0')
        while True:
            info = t.dlineinfo(i)
            if info is None:
                break
            y = info[1]
            num = i.split('.')[0]
            fill = THEME['gutter_fg_active'] if num == cur else THEME['gutter_fg']
            self.create_text(width - 16, y, anchor='ne', text=num, font=self.font, fill=fill)
            nxt = t.index(f'{i}+1line')
            if nxt == i:
                break
            i = nxt


class ActivityButton(tk.Canvas):
    """Icon button for the left activity bar (icons are drawn, so no font issues)."""

    def __init__(self, master, kind, command):
        super().__init__(master, width=ACTIVITY_WIDTH, height=48, bg=THEME['activity'],
                         highlightthickness=0, cursor='hand2')
        self.kind = kind
        self.command = command
        self.active = False
        self.hover = False
        self.bind('<Enter>', lambda e: self._set_hover(True))
        self.bind('<Leave>', lambda e: self._set_hover(False))
        self.bind('<Button-1>', lambda e: self.command())
        self.draw()

    def _set_hover(self, value):
        self.hover = value
        self.draw()

    def set_active(self, value):
        self.active = value
        self.draw()

    def draw(self):
        self.delete('all')
        bg = THEME['activity']
        col = THEME['activity_fg_active'] if (self.active or self.hover) else THEME['activity_fg']
        if self.active:
            self.create_rectangle(0, 0, 2, 48, fill='#ffffff', outline='')
        if self.kind == 'explorer':
            self.create_rectangle(15, 12, 26, 30, outline=col, width=2)
            self.create_rectangle(22, 18, 33, 36, outline=col, width=2, fill=bg)
        elif self.kind == 'run':
            self.create_polygon(17, 12, 17, 36, 34, 24, outline=col, fill='', width=2)
        elif self.kind == 'terminal':
            self.create_rectangle(12, 14, 36, 34, outline=col, width=2)
            self.create_line(17, 20, 23, 25, 17, 30, fill=col, width=2)
            self.create_line(26, 30, 31, 30, fill=col, width=2)


class Tooltip:
    """Small hover label: a title plus an optional shortcut chip.

    `title` and `shortcut` may be strings or functions returning strings, so the
    text can change with state (for example Run / Stop).
    """

    DELAY_MS = 450

    def __init__(self, widget, title, shortcut='', font=None):
        self.widget = widget
        self.title = title
        self.shortcut = shortcut
        self.font = font
        self.job = None
        self.win = None
        widget.bind('<Enter>', self._schedule, add='+')
        widget.bind('<Leave>', self.hide, add='+')
        # <Button-1> is bound too: Tk runs only the most specific binding per tag,
        # so widgets that bind <Button-1> themselves would otherwise skip <ButtonPress>
        widget.bind('<Button-1>', self.hide, add='+')
        widget.bind('<ButtonPress>', self.hide, add='+')
        widget.bind('<Destroy>', self.hide, add='+')

    @staticmethod
    def _text(value):
        return (value() if callable(value) else value) or ''

    def _schedule(self, event=None):
        self.hide()
        self.job = self.widget.after(self.DELAY_MS, self.show)

    def show(self):
        self.job = None
        title, shortcut = self._text(self.title), self._text(self.shortcut)
        if not title or self.win is not None:
            return
        try:
            win = tk.Toplevel(self.widget)
            win.withdraw()
            win.wm_overrideredirect(True)
            try:
                win.wm_attributes('-topmost', True)
            except tk.TclError:
                pass
            box = tk.Frame(win, bg=THEME['tip_bg'], highlightthickness=1,
                           highlightbackground=THEME['tip_border'])
            box.pack()
            tk.Label(box, text=title, bg=THEME['tip_bg'], fg=THEME['tip_fg'], font=self.font,
                     padx=8, pady=4).pack(side='left')
            if shortcut:
                tk.Label(box, text=shortcut, bg=THEME['tip_key_bg'], fg=THEME['tip_key_fg'],
                         font=self.font, padx=6, pady=1).pack(side='left', padx=(0, 6))
            win.update_idletasks()
            w, h = win.winfo_reqwidth(), win.winfo_reqheight()
            x = self.widget.winfo_rootx()
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
            screen_w, screen_h = win.winfo_screenwidth(), win.winfo_screenheight()
            if y + h > screen_h:                       # no room below: go above
                y = self.widget.winfo_rooty() - h - 4
            x = max(0, min(x, screen_w - w - 4))
            win.wm_geometry(f'+{x}+{max(0, y)}')
            win.deiconify()
            self.win = win
        except tk.TclError:
            self.win = None

    def hide(self, event=None):
        if self.job is not None:
            try:
                self.widget.after_cancel(self.job)
            except tk.TclError:
                pass
            self.job = None
        if self.win is not None:
            try:
                self.win.destroy()
            except tk.TclError:
                pass
            self.win = None
