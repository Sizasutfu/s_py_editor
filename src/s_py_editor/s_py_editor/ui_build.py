"""Builds the window: fonts, styles, panels, menus, shortcuts and key bindings."""

import os
import tkinter as tk
from tkinter import ttk, font as tkfont, messagebox

from .config import (
    ACTIVITY_WIDTH,
    APP_NAME,
    EDITOR_MIN_HEIGHT,
    OUTPUT_STEP,
    SASH_WIDTH,
    SIDEBAR_WIDTH,
    THEME,
)
from .widgets import ActivityButton, Tooltip


class BuildMixin:
    # =====================================================================
    # setup
    # =====================================================================

    def _build_fonts(self):
        families = set(tkfont.families())
        mono = next((f for f in ('Cascadia Code', 'Cascadia Mono', 'Consolas', 'Menlo',
                                 'DejaVu Sans Mono', 'Courier New') if f in families), 'Courier')
        ui = next((f for f in ('Segoe UI', 'SF Pro Text', 'Helvetica Neue', 'Ubuntu',
                               'Helvetica') if f in families), 'TkDefaultFont')
        try:
            size = int(self.settings.get('font_size', 12))
        except (TypeError, ValueError):
            size = 12
        size = max(6, min(48, size))
        self.font = tkfont.Font(family=mono, size=size)
        self.bold_font = tkfont.Font(family=mono, size=size, weight='bold')
        self.ui_font_name = ui
        self.ui_font = tkfont.Font(family=ui, size=10)
        self.ui_small = tkfont.Font(family=ui, size=9)
        self.ui_bold = tkfont.Font(family=ui, size=9, weight='bold')
        self.link_font = tkfont.Font(family=ui, size=11)
        self.link_font_u = tkfont.Font(family=ui, size=11, underline=True)
        self.title_font = tkfont.Font(family=ui, size=28)

    def _build_style(self):
        st = ttk.Style(self.root)
        try:
            st.theme_use('clam')
        except tk.TclError:
            pass

        # Explorer tree: no built-in +/- indicator (we draw chevrons in the item icon)
        st.layout('Treeview', [('Treeview.treearea', {'sticky': 'nswe'})])
        st.layout('Treeview.Item', [
            ('Treeitem.padding', {'sticky': 'nswe', 'children': [
                ('Treeitem.image', {'side': 'left', 'sticky': ''}),
                ('Treeitem.text', {'side': 'left', 'sticky': ''}),
            ]}),
        ])
        st.configure('Treeview', background=THEME['panel'], foreground=THEME['panel_fg'],
                     fieldbackground=THEME['panel'], borderwidth=0, rowheight=22,
                     font=self.ui_font, indent=12)
        st.map('Treeview', background=[('selected', '#37373d')],
               foreground=[('selected', '#ffffff')])

        # Slim, flat scrollbars without arrow buttons
        for orient, side in (('Vertical', 'ns'), ('Horizontal', 'ew')):
            name = f'{orient}.TScrollbar'
            st.layout(name, [(f'{orient}.Scrollbar.trough', {'sticky': side, 'children': [
                (f'{orient}.Scrollbar.thumb', {'expand': '1', 'sticky': 'nswe'}),
            ]})])
            st.configure(name, background='#424242', lightcolor='#424242', darkcolor='#424242',
                         troughcolor=THEME['bg'], bordercolor=THEME['bg'],
                         arrowsize=12, gripcount=0, relief='flat')
            hover = [('pressed', '#686868'), ('active', '#4f4f4f')]
            st.map(name, background=hover, lightcolor=hover, darkcolor=hover)

    def _icon(self, kind, chevron=None, bare=False):
        """Small pixel-drawn icons for the explorer and tabs (cached)."""
        key = (kind, chevron, bare)
        if key in self.icon_cache:
            return self.icon_cache[key]

        img = tk.PhotoImage(width=16 if bare else 30, height=16)
        ox = 0 if bare else 12
        if not bare:
            c = THEME['icon_fg']
            if chevron == 'right':
                for i in range(4):
                    img.put(c, to=(3 + i, 4 + i, 4 + i, 12 - i))
            elif chevron == 'down':
                for i in range(4):
                    img.put(c, to=(2 + i, 5 + i, 11 - i, 6 + i))

        if kind == 'folder':
            img.put('#c09553', to=(ox + 1, 3, ox + 7, 5))
            img.put('#c09553', to=(ox + 1, 5, ox + 15, 13))
        elif kind == 'py':
            img.put('#3776ab', to=(ox + 2, 1, ox + 10, 9))
            img.put('#ffd43b', to=(ox + 6, 7, ox + 14, 15))
        else:
            color = kind.split(':', 1)[1] if ':' in kind else '#9a9a9a'
            img.put(color, to=(ox + 3, 1, ox + 13, 15))
            img.put(THEME['panel'], to=(ox + 4, 2, ox + 12, 14))
            img.put(color, to=(ox + 6, 5, ox + 11, 6))
            img.put(color, to=(ox + 6, 8, ox + 11, 9))
            img.put(color, to=(ox + 6, 11, ox + 9, 12))

        self.icon_cache[key] = img
        return img

    def tip(self, widget, title, shortcut=''):
        """Show `title` and `shortcut` when the mouse rests on `widget`."""
        return Tooltip(widget, title, shortcut, self.ui_small)

    def _icon_button(self, parent, text, command, bg, size=11, fg=None, tip=None):
        fg = fg or THEME['icon_fg']
        lbl = tk.Label(parent, text=text, bg=bg, fg=fg, font=(self.ui_font_name, size),
                       padx=6, pady=2, cursor='hand2')
        lbl.bind('<Enter>', lambda e: lbl.config(bg=THEME['hover'], fg='#ffffff'))
        lbl.bind('<Leave>', lambda e: lbl.config(bg=bg, fg=fg))
        lbl.bind('<Button-1>', lambda e: command())
        if tip:
            self.tip(lbl, *tip)
        return lbl

    # ----- UI -----

    def _build_ui(self):
        self.root.geometry(self.settings.get('geometry') or '1280x820')
        self.root.minsize(760, 480)
        self.root.configure(bg=THEME['bg'])

        self._build_statusbar()

        main = tk.Frame(self.root, bg=THEME['bg'])
        main.pack(fill='both', expand=True)

        # activity bar
        self.activity = tk.Frame(main, bg=THEME['activity'], width=ACTIVITY_WIDTH)
        self.activity.pack(side='left', fill='y')
        self.activity.pack_propagate(False)
        self.act_explorer = ActivityButton(self.activity, 'explorer', self.toggle_sidebar)
        self.act_explorer.pack(side='top')
        self.act_run = ActivityButton(self.activity, 'run', self.run_or_stop)
        self.act_run.pack(side='top')
        self.act_term = ActivityButton(self.activity, 'terminal', self.focus_terminal)
        self.act_term.pack(side='top')

        self.hpane = tk.PanedWindow(
            main, orient='horizontal', sashwidth=SASH_WIDTH, sashrelief='flat',
            sashcursor='sb_h_double_arrow', bg=THEME['sash'], bd=0, opaqueresize=True,
        )
        self.hpane.pack(side='left', fill='both', expand=True)

        self._build_sidebar()

        self.right = tk.Frame(self.hpane, bg=THEME['bg'])
        self.vpane = tk.PanedWindow(
            self.right, orient='vertical', sashwidth=SASH_WIDTH, sashrelief='flat',
            sashcursor='sb_v_double_arrow', bg=THEME['sash'], bd=0, opaqueresize=True,
        )
        self.vpane.pack(fill='both', expand=True)

        self._build_editor_column()
        self._build_panel()

        self.vpane.add(self.editor_col, stretch='always', minsize=EDITOR_MIN_HEIGHT)
        if self.sidebar_visible:
            self.hpane.add(self.sidebar, width=SIDEBAR_WIDTH, minsize=140, stretch='never')
        self.hpane.add(self.right, stretch='always', minsize=320)
        self.act_explorer.set_active(self.sidebar_visible)
        self.tip(self.act_explorer, 'Explorer', 'Ctrl+B')
        self.tip(self.act_run, lambda: 'Stop' if self.running else 'Run',
                 lambda: 'F6' if self.running else 'F5')
        self.tip(self.act_term, 'Terminal', 'Ctrl+`')

        self._build_welcome()
        self._build_findbar()
        self._build_palette()

        # autocomplete popup lives in the editor stack so it works for every tab
        self.comp_list = tk.Listbox(
            self.editor_stack, height=8, width=34, font=self.font, activestyle='none',
            bg=THEME['panel'], fg=THEME['panel_fg'], selectbackground='#04395e',
            selectforeground='#ffffff', relief='solid', bd=1, highlightthickness=1,
            highlightcolor=THEME['border'], highlightbackground=THEME['border'],
            exportselection=False, takefocus=0,
        )
        self.comp_list.bind('<Button-1>', self._on_comp_click)

    def _status_item(self, bar, text, side, command=None, tip=None):
        lbl = tk.Label(bar, text=text, bg=THEME['status_bg'], fg=THEME['status_fg'],
                       font=self.ui_small, padx=8)
        lbl.pack(side=side, fill='y')
        if command:
            lbl.config(cursor='hand2')
            lbl.bind('<Enter>', lambda e: lbl.config(bg=THEME['status_hover']))
            lbl.bind('<Leave>', lambda e: lbl.config(bg=THEME['status_bg']))
            lbl.bind('<Button-1>', lambda e: command())
        if tip:
            self.tip(lbl, *tip)
        return lbl

    def _build_statusbar(self):
        bar = tk.Frame(self.root, bg=THEME['status_bg'], height=22)
        bar.pack(side='bottom', fill='x')
        bar.pack_propagate(False)

        self.st_branch = self._status_item(bar, '', 'left', tip=('Git branch',))
        self.st_problems = self._status_item(bar, '\u2297 0', 'left', self._show_problem,
                                             tip=('Problems: click to jump to the error',))
        self.status_msg = self._status_item(bar, 'Ready', 'left')

        # right side, packed right-to-left
        self.st_lang = self._status_item(bar, 'Python', 'right', tip=('Language',))
        self.st_enc = self._status_item(bar, 'UTF-8', 'right', tip=('Encoding',))
        self.st_spaces = self._status_item(bar, 'Spaces: 4', 'right', tip=('Indentation',))
        self.st_pos = self._status_item(bar, 'Ln 1, Col 1', 'right', self.palette_goto,
                                        tip=('Go to Line...', 'Ctrl+G'))

    def _build_sidebar(self):
        bg = THEME['panel']
        self.sidebar = tk.Frame(self.hpane, bg=bg)

        hdr = tk.Frame(self.sidebar, bg=bg, height=35)
        hdr.pack(fill='x')
        hdr.pack_propagate(False)
        tk.Label(hdr, text='EXPLORER', font=self.ui_small, bg=bg, fg='#bbbbbb').pack(side='left', padx=20)
        self._icon_button(hdr, '\u27F3', self.refresh_tree, bg, size=12, tip=('Refresh Explorer',)).pack(side='right', padx=6)

        self.section = tk.Label(self.sidebar, text='', font=self.ui_bold, bg=bg, fg='#cccccc',
                                anchor='w', padx=8, pady=3, cursor='hand2')
        self.section.pack(fill='x')
        self.section.bind('<Button-1>', lambda e: self._toggle_tree_section())

        self.tree_frame = tk.Frame(self.sidebar, bg=bg)
        self.tree_frame.pack(fill='both', expand=True)
        self.tree = ttk.Treeview(self.tree_frame, show='tree', selectmode='browse')
        tree_scroll = ttk.Scrollbar(self.tree_frame, orient='vertical', command=self.tree.yview)
        self.tree.configure(yscrollcommand=tree_scroll.set)
        tree_scroll.pack(side='right', fill='y')
        self.tree.pack(side='left', fill='both', expand=True)

        self.tree.bind('<ButtonRelease-1>', self._on_tree_click)
        self.tree.bind('<Double-1>', lambda e: 'break')      # single click already toggles
        self.tree.bind('<Return>', self._on_tree_return)
        self.tree.bind('<Button-3>', self._on_tree_context)

        self.tree_menu = tk.Menu(self.root, tearoff=False, bg=THEME['panel'], fg=THEME['fg'],
                                 activebackground=THEME['accent'], activeforeground='#ffffff', bd=0)

    def _build_editor_column(self):
        bg = THEME['bg']
        self.editor_col = tk.Frame(self.vpane, bg=bg)

        self.tabbar = tk.Frame(self.editor_col, bg=THEME['tab_bar'], height=35)
        self.tabbar.pack(fill='x')
        self.tabbar.pack_propagate(False)
        self.tabs_frame = tk.Frame(self.tabbar, bg=THEME['tab_bar'])
        self.tabs_frame.pack(side='left', fill='y')
        self.run_btn = self._icon_button(
            self.tabbar, '\u25B6', self.run_or_stop, THEME['tab_bar'], size=11,
            tip=(lambda: 'Stop' if self.running else 'Run', lambda: 'F6' if self.running else 'F5'))
        self.run_btn.pack(side='right', padx=10)

        self.crumb = tk.Label(self.editor_col, text='', anchor='w', bg=bg, fg='#a9a9a9',
                              font=self.ui_small, padx=20, pady=3)
        self.crumb.pack(fill='x')

        self.editor_stack = tk.Frame(self.editor_col, bg=bg)
        self.editor_stack.pack(fill='both', expand=True)

    def _build_welcome(self):
        bg = THEME['bg']
        self.welcome = tk.Frame(self.editor_stack, bg=bg)
        box = tk.Frame(self.welcome, bg=bg)
        box.place(relx=0.5, rely=0.42, anchor='center')

        tk.Label(box, text=APP_NAME, font=self.title_font, bg=bg, fg='#cccccc').pack(anchor='w')
        tk.Label(box, text='Python, simplified', font=self.ui_font, bg=bg, fg='#858585').pack(anchor='w', pady=(0, 26))

        tk.Label(box, text='Start', font=self.ui_font, bg=bg, fg='#cccccc').pack(anchor='w', pady=(0, 6))
        for text, command in (('New File', self.new_file), ('Open File...', self.open_dialog),
                              ('Open Folder...', self.open_folder)):
            lbl = tk.Label(box, text=text, font=self.link_font, bg=bg, fg=THEME['link'], cursor='hand2')
            lbl.pack(anchor='w', pady=2)
            lbl.bind('<Enter>', lambda e, l=lbl: l.config(font=self.link_font_u))
            lbl.bind('<Leave>', lambda e, l=lbl: l.config(font=self.link_font))
            lbl.bind('<Button-1>', lambda e, c=command: c())

        # ---- Recent files / folders ----
        self.recent_box = tk.Frame(box, bg=bg)
        self.recent_box.pack(anchor='w', fill='x', pady=(26, 0))

        tk.Label(box, text='Shortcuts', font=self.ui_font, bg=bg, fg='#cccccc').pack(anchor='w', pady=(26, 6))
        grid = tk.Frame(box, bg=bg)
        grid.pack(anchor='w')
        rows = (('Command Palette', 'Ctrl+Shift+P'), ('Find in file', 'Ctrl+F'),
                ('Run', 'F5'), ('Terminal', 'Ctrl+`'), ('Toggle Sidebar', 'Ctrl+B'))
        for r, (label, keys) in enumerate(rows):
            tk.Label(grid, text=label, font=self.ui_small, bg=bg, fg='#858585').grid(row=r, column=0, sticky='w', padx=(0, 40), pady=2)
            tk.Label(grid, text=keys, font=self.ui_small, bg=bg, fg='#cccccc').grid(row=r, column=1, sticky='w', pady=2)

        self._refresh_recent_section()
        self._install_recent_hooks()

    # =====================================================================
    # Recent files / folders on the welcome screen
    # =====================================================================

    RECENT_MAX = 8          # how many entries are persisted
    RECENT_SHOWN = 5        # how many are shown on the welcome screen

    def _load_recent(self):
        """Return the persisted recent list as [(kind, path), ...]."""
        raw = self.settings.get('recent', [])
        if not isinstance(raw, (list, tuple)):
            return []
        out = []
        for item in raw:
            if isinstance(item, (list, tuple)) and len(item) == 2:
                kind, path = item[0], item[1]
            elif isinstance(item, dict):
                kind, path = item.get('kind', 'file'), item.get('path', '')
            else:
                continue
            if kind in ('file', 'folder') and isinstance(path, str) and path:
                out.append((kind, path))
        return out

    def _save_recent(self, items):
        """Persist the recent list. Calls the app's settings-saver if one exists."""
        self.settings['recent'] = [list(it) for it in items]
        for name in ('_save_settings', 'save_settings',
                     '_persist_settings', 'write_settings'):
            fn = getattr(self, name, None)
            if callable(fn):
                try:
                    fn()
                    return
                except Exception:
                    pass

    def _record_recent(self, path, kind='file'):
        """Remember a file or folder the user just opened (deduped, newest first)."""
        if not path:
            return
        try:
            path = os.path.normpath(path)
        except Exception:
            return
        items = self._load_recent()
        if items and items[0][1] == path and items[0][0] == kind:
            return
        items = [(k, p) for k, p in items if p != path]
        items.insert(0, (kind, path))
        self._save_recent(items[:self.RECENT_MAX])
        if hasattr(self, 'recent_box'):
            self._refresh_recent_section()

    def _clear_recent(self):
        self._save_recent([])
        if hasattr(self, 'recent_box'):
            self._refresh_recent_section()

    def _shorten_path(self, path, max_len=44):
        """Middle-truncate a path so it fits on a welcome-screen row."""
        if len(path) <= max_len:
            return path
        keep = max_len - 1
        left = keep // 2
        right = keep - left
        return path[:left] + '\u2026' + path[-right:]

    def _refresh_recent_section(self):
        """Rebuild the Recent block inside the welcome card."""
        if not hasattr(self, 'recent_box'):
            return
        box = self.recent_box
        for child in box.winfo_children():
            child.destroy()

        bg = THEME['bg']
        items = self._load_recent()[:self.RECENT_SHOWN]

        header = tk.Frame(box, bg=bg)
        header.pack(anchor='w', fill='x', pady=(0, 6))
        tk.Label(header, text='Recent', font=self.ui_font, bg=bg, fg='#cccccc').pack(side='left')

        if items:
            clear = tk.Label(header, text='Clear', font=self.ui_small, bg=bg,
                             fg=THEME['link'], cursor='hand2')
            clear.pack(side='right')
            clear.bind('<Enter>', lambda e, l=clear: l.config(fg='#ffffff'))
            clear.bind('<Leave>', lambda e, l=clear: l.config(fg=THEME['link']))
            clear.bind('<Button-1>', lambda e: self._clear_recent())
            self.tip(clear, 'Clear recent items')

        if not items:
            tk.Label(box, text='No recent files or folders',
                     font=self.ui_small, bg=bg, fg='#6b6b6b').pack(anchor='w')
            return

        for kind, path in items:
            row = tk.Frame(box, bg=bg)
            row.pack(anchor='w', fill='x', pady=1)

            marker = '\u25B8' if kind == 'folder' else '\u00B7'
            tk.Label(row, text=marker, font=self.ui_small, bg=bg, fg='#858585',
                     width=2, anchor='w').pack(side='left')

            cleaned = path.rstrip('\\/') or path
            name = os.path.basename(cleaned) or cleaned
            parent = os.path.dirname(cleaned)
            if parent and parent != cleaned:
                display = f'{name}  \u00B7  {self._shorten_path(parent)}'
            else:
                display = name

            lbl = tk.Label(row, text=display, font=self.link_font, bg=bg,
                           fg=THEME['link'], cursor='hand2', anchor='w')
            lbl.pack(side='left', fill='x', expand=True)
            lbl.bind('<Enter>', lambda e, l=lbl: l.config(font=self.link_font_u))
            lbl.bind('<Leave>', lambda e, l=lbl: l.config(font=self.link_font))
            lbl.bind('<Button-1>',
                     lambda e, k=kind, p=path: self._open_recent(k, p))
            self.tip(lbl, path)      # full path on hover

    def _open_recent(self, kind, path):
        """Open a recent entry; prune it if the target no longer exists."""
        if not os.path.exists(path):
            messagebox.showwarning(
                'Recent item missing',
                f'This {kind} no longer exists:\n{path}',
                parent=self.root)
            self._save_recent([(k, p) for k, p in self._load_recent() if p != path])
            if hasattr(self, 'recent_box'):
                self._refresh_recent_section()
            return
        if kind == 'folder':
            self._open_recent_folder(path)
        else:
            try:
                self.open_path(path)
            except Exception as e:
                messagebox.showerror('Could not open', f'{path}\n\n{e}',
                                     parent=self.root)
        self._record_recent(path, kind)

    def _open_recent_folder(self, path):
        """Open a folder from the recent list.

        The folder-opening entry point is defined elsewhere in the app and its
        name isn't guaranteed here, so we probe for a few common ones and fall
        back to setting tree_root directly.
        """
        for name in ('load_folder', 'set_folder', 'open_folder_path',
                     'change_folder', 'set_root', '_set_root'):
            fn = getattr(self, name, None)
            if callable(fn):
                try:
                    fn(path)
                    return True
                except TypeError:
                    continue        # method exists but signature differs
                except Exception as e:
                    messagebox.showerror('Could not open folder',
                                         f'{path}\n\n{e}', parent=self.root)
                    return False
        # Fallback: set tree_root and refresh
        try:
            self.tree_root = path
            if hasattr(self, 'open_dirs'):
                self.open_dirs = set()
            for name in ('refresh_tree', '_update_breadcrumb', 'update_title'):
                fn = getattr(self, name, None)
                if callable(fn):
                    try:
                        fn()
                    except Exception:
                        pass
            self._record_recent(path, 'folder')
            return True
        except Exception as e:
            messagebox.showerror('Could not open folder', f'{path}\n\n{e}',
                                 parent=self.root)
            return False

    def _install_recent_hooks(self):
        """Wrap open_path / open_folder so every file/folder opened is recorded."""
        if getattr(self, '_recent_hooks_installed', False):
            return
        self._recent_hooks_installed = True

        orig_open_path = getattr(self, 'open_path', None)
        if callable(orig_open_path):
            def wrapped_open_path(path, *a, **kw):
                result = orig_open_path(path, *a, **kw)
                try:
                    self._record_recent(path, 'file')
                except Exception:
                    pass
                return result
            self.open_path = wrapped_open_path

        orig_open_folder = getattr(self, 'open_folder', None)
        if callable(orig_open_folder):
            def wrapped_open_folder(*a, **kw):
                prev = getattr(self, 'tree_root', None)
                result = orig_open_folder(*a, **kw)
                try:
                    root = getattr(self, 'tree_root', None)
                    # only record if the folder actually changed
                    # (avoids recording when the user cancelled the dialog)
                    if root and root != prev:
                        self._record_recent(root, 'folder')
                except Exception:
                    pass
                return result
            self.open_folder = wrapped_open_folder

    def _build_findbar(self):
        wbg = THEME['widget']
        ibg = THEME['input_bg']
        self.find_bar = tk.Frame(self.editor_stack, bg=wbg, highlightthickness=1,
                                 highlightbackground='#454545')

        row1 = tk.Frame(self.find_bar, bg=wbg)
        row1.pack(fill='x', padx=4, pady=(4, 2))
        self.find_toggle = self._icon_button(row1, '\u25B8', self._toggle_replace_row, wbg, size=10,
                                           tip=('Toggle Replace', 'Ctrl+H'))
        self.find_toggle.pack(side='left')

        self.find_var = tk.StringVar()
        self.find_case = tk.BooleanVar(value=False)
        self.find_entry = tk.Entry(row1, textvariable=self.find_var, width=24, bg=ibg, fg=THEME['fg'],
                                   insertbackground=THEME['cursor'], relief='flat', bd=0,
                                   highlightthickness=1, highlightbackground=ibg,
                                   highlightcolor=THEME['accent'], font=self.ui_font)
        self.find_entry.pack(side='left', padx=(2, 6), ipady=3)
        self.find_count = tk.Label(row1, text='', width=10, bg=wbg, fg='#cccccc', font=self.ui_small)
        self.find_count.pack(side='left')

        self.find_case_btn = tk.Label(row1, text='Aa', bg=wbg, fg=THEME['icon_fg'], font=self.ui_small,
                                      padx=6, pady=2, cursor='hand2')
        self.find_case_btn.pack(side='left')
        self.find_case_btn.bind('<Button-1>', lambda e: self._toggle_case())
        self.tip(self.find_case_btn, 'Match Case')
        self._icon_button(row1, '\u2191', lambda: self._find_step(-1), wbg, tip=('Previous Match', 'Shift+Enter')).pack(side='left')
        self._icon_button(row1, '\u2193', lambda: self._find_step(1), wbg, tip=('Next Match', 'Enter')).pack(side='left')
        self._icon_button(row1, '\u2715', self.close_find, wbg, size=10, tip=('Close', 'Escape')).pack(side='left')

        self.replace_row = tk.Frame(self.find_bar, bg=wbg)
        self.replace_var = tk.StringVar()
        spacer = tk.Label(self.replace_row, text=' ', width=3, bg=wbg)
        spacer.pack(side='left')
        self.replace_entry = tk.Entry(self.replace_row, textvariable=self.replace_var, width=24, bg=ibg,
                                      fg=THEME['fg'], insertbackground=THEME['cursor'], relief='flat', bd=0,
                                      highlightthickness=1, highlightbackground=ibg,
                                      highlightcolor=THEME['accent'], font=self.ui_font)
        self.replace_entry.pack(side='left', padx=(2, 6), ipady=3)
        self._icon_button(self.replace_row, 'Replace', self._replace_one, wbg, size=9,
                          tip=('Replace', 'Enter')).pack(side='left')
        self._icon_button(self.replace_row, 'All', self._replace_all, wbg, size=9,
                          tip=('Replace All',)).pack(side='left')

        self.replace_visible = False
        self.find_var.trace_add('write', lambda *a: self._find_refresh(move=True))

        self.find_entry.bind('<Return>', lambda e: (self._find_step(1), 'break')[1])
        self.find_entry.bind('<Shift-Return>', lambda e: (self._find_step(-1), 'break')[1])
        self.find_entry.bind('<Escape>', lambda e: (self.close_find(), 'break')[1])
        self.replace_entry.bind('<Return>', lambda e: (self._replace_one(), 'break')[1])
        self.replace_entry.bind('<Escape>', lambda e: (self.close_find(), 'break')[1])

    def _build_palette(self):
        wbg = THEME['widget']
        self.palette = tk.Frame(self.root, bg=wbg, highlightthickness=1, highlightbackground='#454545')
        self.palette_var = tk.StringVar()
        self.palette_entry = tk.Entry(self.palette, textvariable=self.palette_var, bg=THEME['input_bg'],
                                      fg='#ffffff', insertbackground=THEME['cursor'], relief='flat', bd=0,
                                      highlightthickness=1, highlightbackground=THEME['input_bg'],
                                      highlightcolor=THEME['accent'], font=self.ui_font)
        self.palette_entry.pack(fill='x', padx=6, pady=6, ipady=4)
        self.palette_list = tk.Listbox(self.palette, height=10, bg=wbg, fg='#cccccc',
                                       selectbackground='#04395e', selectforeground='#ffffff',
                                       activestyle='none', bd=0, highlightthickness=0,
                                       font=self.ui_font, exportselection=False)
        self.palette_list.pack(fill='x', padx=2, pady=(0, 4))

        self.palette_var.trace_add('write', lambda *a: self._palette_filter())
        self.palette_entry.bind('<Up>', lambda e: (self._palette_move(-1), 'break')[1])
        self.palette_entry.bind('<Down>', lambda e: (self._palette_move(1), 'break')[1])
        self.palette_entry.bind('<Return>', lambda e: (self._palette_run(), 'break')[1])
        self.palette_entry.bind('<Escape>', lambda e: (self.close_palette(), 'break')[1])
        self.palette_entry.bind('<FocusOut>', lambda e: self.root.after(150, self._palette_focus_check))
        self.palette_list.bind('<ButtonRelease-1>', lambda e: self._palette_run())

    def _build_panel(self):
        bg = THEME['bg']
        self.panel = tk.Frame(self.vpane, bg=bg)

        hdr = tk.Frame(self.panel, bg=bg, height=35, cursor='sb_v_double_arrow')
        hdr.pack(fill='x')
        hdr.pack_propagate(False)
        self.panel_hdr = hdr
        tk.Frame(self.panel, height=1, bg=THEME['border']).pack(fill='x')

        self.panel_tabs = {}
        for key, title in (('Output', 'OUTPUT'), ('Terminal', 'TERMINAL')):
            cell = tk.Frame(hdr, bg=bg)
            cell.pack(side='left', padx=(16, 0), fill='y')
            lbl = tk.Label(cell, text=title, font=self.ui_small, bg=bg, fg=THEME['tab_fg'], cursor='hand2')
            lbl.pack(side='top', expand=True)
            under = tk.Frame(cell, height=1, bg=bg)
            under.pack(side='bottom', fill='x')
            lbl.bind('<Button-1>', lambda e, k=key: self._select_tab(k))
            self.panel_tabs[key] = (lbl, under)
            self.tip(lbl, title.title(), 'Ctrl+`' if key == 'Terminal' else '')

        # right-hand header buttons (packed right-to-left)
        self._icon_button(hdr, '\u2715', lambda: self.show_output(False), bg, size=10,
                          tip=('Close Panel', 'Ctrl+E')).pack(side='right', padx=(0, 8))
        self.max_btn = self._icon_button(
            hdr, '\u25B2', self.toggle_maximize_output, bg, size=9,
            tip=(lambda: 'Restore Panel Size' if self.output_maximized else 'Maximize Panel',))
        self.max_btn.pack(side='right')
        self._icon_button(hdr, '\u25A0', self.request_stop, bg, size=10, tip=('Stop', 'F6')).pack(side='right')
        self._icon_button(hdr, '\u2298', self.clear_panel, bg, size=11, tip=('Clear Panel',)).pack(side='right')

        hdr.bind('<B1-Motion>', self._drag_output)
        hdr.bind('<Double-Button-1>', lambda e: self.toggle_maximize_output())

        self.panel_body = tk.Frame(self.panel, bg=bg)
        self.panel_body.pack(fill='both', expand=True)

        # --- Output page ---
        self.out_page = tk.Frame(self.panel_body, bg=bg)
        self.output = tk.Text(
            self.out_page, wrap='char', state='disabled', font=self.font,
            bg=THEME['output_bg'], fg=THEME['output_fg'], relief='flat', bd=0,
            padx=12, pady=6, selectbackground=THEME['select_bg'], selectforeground='#ffffff',
            highlightthickness=1, highlightbackground=THEME['output_bg'],
            highlightcolor=THEME['accent'],
        )
        self.output.tag_configure('input', foreground=THEME['input_fg'])
        out_scroll = ttk.Scrollbar(self.out_page, orient='vertical', command=self.output.yview)
        self.output.configure(yscrollcommand=out_scroll.set)
        out_scroll.pack(side='right', fill='y')
        self.output.pack(side='left', fill='both', expand=True)

        self.output.mark_set('input_start', '1.0')
        self.output.mark_gravity('input_start', 'left')
        self.output.bind('<Key>', self._on_output_key)
        self.output.bind('<<Paste>>', self._on_output_paste)
        self.output.bind('<Button-1>', lambda e: self.output.focus_set(), add='+')

        # --- Terminal page ---
        self.term_page = tk.Frame(self.panel_body, bg=bg)
        self._build_terminal_area(self.term_page)

        self._select_tab('Output')

    def _build_menu(self):
        kw = dict(tearoff=False, bg=THEME['panel'], fg=THEME['fg'],
                  activebackground=THEME['accent'], activeforeground='#ffffff')
        m = tk.Menu(self.root, **kw)
        self.menubar = m
        self.root.config(menu=m)

        f = tk.Menu(m, **kw)
        f.add_command(label='New File', accelerator='Ctrl+N', command=self.new_file)
        f.add_command(label='Open File...', accelerator='Ctrl+O', command=self.open_dialog)
        f.add_command(label='Open Folder...', command=self.open_folder)
        f.add_separator()
        f.add_command(label='Save', accelerator='Ctrl+S', command=self.save)
        f.add_command(label='Save As...', accelerator='Ctrl+Shift+S', command=self.save_as)
        f.add_checkbutton(label='Auto Save', variable=self.auto_save_var, command=self._toggle_auto_save)
        f.add_separator()
        f.add_command(label='Close Editor', accelerator='Ctrl+W', command=self.close_current)
        f.add_command(label='Quit', accelerator='Ctrl+Q', command=self.quit)
        m.add_cascade(label='File', menu=f)

        e = tk.Menu(m, **kw)
        e.add_command(label='Undo', accelerator='Ctrl+Z', command=self.undo)
        e.add_command(label='Redo', accelerator='Ctrl+Y', command=self.redo)
        e.add_separator()
        e.add_command(label='Cut', accelerator='Ctrl+X', command=lambda: self._text_event('<<Cut>>'))
        e.add_command(label='Copy', accelerator='Ctrl+C', command=lambda: self._text_event('<<Copy>>'))
        e.add_command(label='Paste', accelerator='Ctrl+V', command=lambda: self._text_event('<<Paste>>'))
        e.add_command(label='Select All', accelerator='Ctrl+A', command=self.select_all)
        e.add_separator()
        e.add_command(label='Find', accelerator='Ctrl+F', command=self.open_find)
        e.add_command(label='Replace', accelerator='Ctrl+H', command=lambda: self.open_find(replace=True))
        e.add_command(label='Go to Line...', accelerator='Ctrl+G', command=self.palette_goto)
        e.add_separator()
        e.add_command(label='Toggle Line Comment', accelerator='Ctrl+/', command=self.toggle_comment)
        e.add_command(label='Move Line Up', accelerator='Alt+Up', command=lambda: self.move_lines(-1))
        e.add_command(label='Move Line Down', accelerator='Alt+Down', command=lambda: self.move_lines(1))
        e.add_command(label='Duplicate Line', accelerator='Shift+Alt+Down', command=self.duplicate_lines)
        e.add_command(label='Delete Line', accelerator='Ctrl+Shift+K', command=self.delete_lines)
        e.add_command(label='Trigger Autocomplete', accelerator='Ctrl+Space', command=self.show_completions)
        m.add_cascade(label='Edit', menu=e)

        v = tk.Menu(m, **kw)
        v.add_command(label='Command Palette...', accelerator='Ctrl+Shift+P', command=self.open_palette)
        v.add_separator()
        v.add_command(label='Toggle Sidebar', accelerator='Ctrl+B', command=self.toggle_sidebar)
        v.add_command(label='Toggle Panel', accelerator='Ctrl+E', command=self.toggle_output)
        v.add_checkbutton(label='Word Wrap', accelerator='Alt+Z', variable=self.wrap_var, command=self._apply_wrap)
        v.add_separator()
        v.add_command(label='Grow Panel', accelerator='Ctrl+Alt+Up', command=lambda: self.resize_output(OUTPUT_STEP))
        v.add_command(label='Shrink Panel', accelerator='Ctrl+Alt+Down', command=lambda: self.resize_output(-OUTPUT_STEP))
        v.add_command(label='Maximize / Restore Panel', command=self.toggle_maximize_output)
        v.add_separator()
        v.add_command(label='Zoom In', accelerator='Ctrl++', command=lambda: self.zoom(1))
        v.add_command(label='Zoom Out', accelerator='Ctrl+-', command=lambda: self.zoom(-1))
        v.add_command(label='Reset Zoom', accelerator='Ctrl+0', command=lambda: self.zoom(0))
        m.add_cascade(label='View', menu=v)

        r = tk.Menu(m, **kw)
        r.add_command(label='Run', accelerator='F5', command=self.run_current)
        r.add_command(label='Stop', accelerator='F6', command=self.request_stop)
        r.add_command(label='Send EOF to Script', accelerator='Ctrl+D (in Output)', command=self._send_eof)
        r.add_separator()
        r.add_command(label='Focus Terminal', accelerator='Ctrl+`', command=self.focus_terminal)
        r.add_command(label='New Terminal', accelerator='Ctrl+Shift+`', command=self.new_terminal)
        r.add_command(label='Close Terminal', command=self.close_terminal)
        r.add_command(label='Clear Panel', command=self.clear_panel)
        m.add_cascade(label='Run', menu=r)

    def _build_commands(self):
        self.commands = [
            ('File: New File', 'Ctrl+N', self.new_file),
            ('File: Open File...', 'Ctrl+O', self.open_dialog),
            ('File: Open Folder...', '', self.open_folder),
            ('File: Save', 'Ctrl+S', self.save),
            ('File: Save As...', 'Ctrl+Shift+S', self.save_as),
            ('File: Close Editor', 'Ctrl+W', self.close_current),
            ('View: Move Tab Left', 'Ctrl+Shift+PageUp', lambda: self.move_current_tab(-1)),
            ('View: Move Tab Right', 'Ctrl+Shift+PageDown', lambda: self.move_current_tab(1)),
            ('File: Toggle Auto Save', '', self._toggle_auto_save_cmd),
            ('Edit: Find', 'Ctrl+F', self.open_find),
            ('Edit: Replace', 'Ctrl+H', lambda: self.open_find(replace=True)),
            ('Edit: Toggle Line Comment', 'Ctrl+/', self.toggle_comment),
            ('Edit: Move Line Up', 'Alt+Up', lambda: self.move_lines(-1)),
            ('Edit: Move Line Down', 'Alt+Down', lambda: self.move_lines(1)),
            ('Edit: Duplicate Line', 'Shift+Alt+Down', self.duplicate_lines),
            ('Edit: Delete Line', 'Ctrl+Shift+K', self.delete_lines),
            ('Go: Go to Line...', 'Ctrl+G', self.palette_goto),
            ('View: Toggle Sidebar', 'Ctrl+B', self.toggle_sidebar),
            ('View: Toggle Panel', 'Ctrl+E', self.toggle_output),
            ('View: Toggle Word Wrap', 'Alt+Z', self.toggle_wrap),
            ('View: Maximize / Restore Panel', '', self.toggle_maximize_output),
            ('View: Zoom In', 'Ctrl++', lambda: self.zoom(1)),
            ('View: Zoom Out', 'Ctrl+-', lambda: self.zoom(-1)),
            ('View: Reset Zoom', 'Ctrl+0', lambda: self.zoom(0)),
            ('Run: Run File / Selection', 'F5', self.run_current),
            ('Run: Stop', 'F6', self.request_stop),
            ('Terminal: Focus Terminal', 'Ctrl+`', self.focus_terminal),
            ('Terminal: New Terminal', 'Ctrl+Shift+`', self.new_terminal),
            ('Terminal: Close Terminal', '', self.close_terminal),
            ('Terminal: Next Terminal', '', lambda: self.cycle_terminal(1)),
            ('Terminal: Previous Terminal', '', lambda: self.cycle_terminal(-1)),
            ('Terminal: Clear', '', self.clear_terminal),
            ('Output: Clear', '', self.clear_output),
        ]

    def _build_shortcuts(self):
        """Shortcuts are bound on the root AND on every editor so Tk's built-in
        Emacs-style keys (Ctrl+O, Ctrl+E, Ctrl+B, ...) never run first."""
        self.shortcuts = {
            '<F5>': self.run_current,
            '<Control-r>': self.run_current,
            '<F6>': self.request_stop,
            '<Control-s>': self.save,
            '<Control-S>': self.save_as,
            '<Control-o>': self.open_dialog,
            '<Control-n>': self.new_file,
            '<Control-q>': self.quit,
            '<Control-w>': self.close_current,
            '<Control-e>': self.toggle_output,
            '<Control-b>': self.toggle_sidebar,
            '<Control-grave>': self.focus_terminal,
            '<Control-asciitilde>': self.new_terminal,
            '<Control-f>': self.open_find,
            '<Control-h>': lambda: self.open_find(replace=True),
            '<Control-g>': self.palette_goto,
            '<Control-P>': self.open_palette,
            '<Control-Tab>': lambda: self.cycle_tab(1),
            '<Control-Shift-Tab>': lambda: self.cycle_tab(-1),
            '<Control-Shift-Prior>': lambda: self.move_current_tab(-1),
            '<Control-Shift-Next>': lambda: self.move_current_tab(1),
            '<Alt-z>': self.toggle_wrap,
            '<Control-Alt-Up>': lambda: self.resize_output(OUTPUT_STEP),
            '<Control-Alt-Down>': lambda: self.resize_output(-OUTPUT_STEP),
        }

    def _bind_global(self):
        for seq, fn in self.shortcuts.items():
            self.root.bind(seq, lambda e, f=fn: (f(), 'break')[1])
        try:
            self.root.bind('<Control-ISO_Left_Tab>', lambda e: (self.cycle_tab(-1), 'break')[1])
        except tk.TclError:
            pass

    def _bind_text(self, doc):
        t = doc.text
        for seq, fn in self.shortcuts.items():
            t.bind(seq, lambda e, f=fn: (f(), 'break')[1])
        try:
            t.bind('<Control-ISO_Left_Tab>', lambda e: (self.cycle_tab(-1), 'break')[1])
        except tk.TclError:
            pass

        t.bind('<Control-a>', lambda e: (self.select_all(), 'break')[1])
        t.bind('<Control-z>', lambda e: (self.undo(), 'break')[1])
        t.bind('<Control-y>', lambda e: (self.redo(), 'break')[1])
        t.bind('<Control-slash>', lambda e: (self.toggle_comment(), 'break')[1])
        t.bind('<Control-space>', lambda e: (self.show_completions(), 'break')[1])
        t.bind('<Alt-Up>', lambda e: (self.move_lines(-1), 'break')[1])
        t.bind('<Alt-Down>', lambda e: (self.move_lines(1), 'break')[1])
        t.bind('<Shift-Alt-Down>', lambda e: (self.duplicate_lines(), 'break')[1])
        t.bind('<Control-K>', lambda e: (self.delete_lines(), 'break')[1])
        t.bind('<Control-Return>', lambda e: (self.insert_line_below(), 'break')[1])

        t.bind('<Key>', self._on_keypress)
        t.bind('<BackSpace>', self._on_backspace)
        t.bind('<Return>', self._on_return)
        t.bind('<Tab>', self._on_tab)
        t.bind('<Up>', self._on_up)
        t.bind('<Down>', self._on_down)
        t.bind('<Escape>', self._on_escape)
        for seq in ('<Shift-Tab>', '<ISO_Left_Tab>'):
            try:
                t.bind(seq, self._on_shift_tab)
            except tk.TclError:
                pass

        t.bind('<KeyRelease>', self._on_key_release)
        t.bind('<ButtonRelease-1>', self._on_click)
        t.bind('<MouseWheel>', lambda e: self.root.after_idle(doc.gutter.redraw), add='+')
        t.bind('<<Modified>>', lambda e, d=doc: self._on_modified(d))
        t.bind('<Configure>', lambda e: self.root.after_idle(doc.gutter.redraw))
        t.bind('<FocusOut>', lambda e: self.hide_completions())

        t.bind('<Control-MouseWheel>', self._on_ctrl_wheel)
        t.bind('<Control-Button-4>', lambda e: self.zoom(1))
        t.bind('<Control-Button-5>', lambda e: self.zoom(-1))
        for seq in ('<Control-equal>', '<Control-plus>'):
            t.bind(seq, lambda e: (self.zoom(1), 'break')[1])
        t.bind('<Control-minus>', lambda e: (self.zoom(-1), 'break')[1])
        t.bind('<Control-0>', lambda e: (self.zoom(0), 'break')[1])