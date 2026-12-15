"""Typing behaviour, comments, line operations, cursor tracking."""

import re
import tkinter as tk

from .config import BRACKET_CLOSE, BRACKET_OPEN, BRACKET_SCAN_LIMIT, CLOSERS, OPEN_CLOSE
from .languages import VOID_TAGS, embedded_language


class EditingMixin:
    # =====================================================================
    # editing behaviour
    # =====================================================================

    def _on_keypress(self, event):
        ch = event.char
        if not ch or len(ch) != 1 or (event.state & 0x4):
            return None
        t = event.widget
        has_sel = bool(t.tag_ranges('sel'))
        nxt = t.get('insert', 'insert+1c')

        doc = self.current
        if ch == '>' and doc and not has_sel and doc.lang['name'] == 'HTML':
            if self._close_html_tag(doc):
                return 'break'

        # typing a closing char over an auto-inserted one just steps over it
        if ch in CLOSERS and nxt == ch and not has_sel:
            t.mark_set('insert', 'insert+1c')
            return 'break'

        if ch in OPEN_CLOSE:
            closer = OPEN_CLOSE[ch]
            if has_sel:
                s, e = t.index('sel.first'), t.index('sel.last')
                t.edit_separator()
                t.mark_set('_wrap_end', e)
                t.mark_gravity('_wrap_end', 'left')
                t.insert(e, closer)
                t.insert(s, ch)
                t.tag_remove('sel', '1.0', 'end')
                t.tag_add('sel', f'{s}+1c', '_wrap_end')
                t.mark_unset('_wrap_end')
                t.edit_separator()
                return 'break'

            if ch in '"\'':
                prev = t.get('insert-1c', 'insert') if t.compare('insert', '>', 'insert linestart') else ''
                if prev.isalnum() or prev in ('_', '\\', ch) or nxt.isalnum():
                    return None
            if nxt == '' or nxt.isspace() or nxt in ')]},;:.':
                t.insert('insert', ch + closer)
                t.mark_set('insert', 'insert-1c')
                return 'break'
        return None

    def _close_html_tag(self, doc):
        """Typing '>' after '<div ...' also inserts '</div>'."""
        t = doc.text
        before = t.get('1.0', 'insert')
        if embedded_language(before, doc.lang) is not doc.lang:
            return False
        m = re.search(r'<([A-Za-z][\w:-]*)(?:\s(?:[^<>"\']|"[^"]*"|\'[^\']*\')*)?$', before[-2000:])
        if not m or m.group().endswith('/') or m.group(1).lower() in VOID_TAGS:
            return False
        closing = f'</{m.group(1)}>'
        t.insert('insert', '>')
        if t.get('insert', f'insert+{len(closing)}c') != closing:
            t.insert('insert', closing)
            t.mark_set('insert', f'insert-{len(closing)}c')
        return True

    def _indent_after(self, doc, stripped):
        """Should the line after `stripped` be indented one more level?"""
        lang = doc.lang['name']
        if lang in ('Python', 'YAML'):
            return stripped.endswith((':', '(', '[', '{'))
        if lang in ('Plain Text', 'Markdown'):
            return False
        if lang in ('HTML', 'XML'):
            tag = re.search(r'<([A-Za-z][\w:-]*)(?:\s(?:[^<>"\']|"[^"]*"|\'[^\']*\')*)?>$', stripped)
            if tag and not tag.group().endswith('/>') and tag.group(1).lower() not in VOID_TAGS:
                return True
        return stripped.endswith(('{', '[', '('))

    def _on_backspace(self, event):
        t = event.widget
        if t.tag_ranges('sel'):
            return None
        if t.compare('insert', '==', '1.0'):
            return None
        prev = t.get('insert-1c', 'insert')
        nxt = t.get('insert', 'insert+1c')
        if prev in OPEN_CLOSE and nxt and OPEN_CLOSE[prev] == nxt:
            t.delete('insert-1c', 'insert+1c')
            return 'break'
        before = t.get('insert linestart', 'insert')
        if before and before.strip() == '' and before.endswith(' '):
            size = len(self.current.indent)
            n = len(before) % size or size      # back up to the previous tab stop
            t.delete(f'insert-{n}c', 'insert')
            return 'break'
        return None

    def _on_return(self, event):
        if self.comp_visible and self.comp_navigated:
            self._accept_completion()
            return 'break'
        self.hide_completions()

        t = event.widget
        if t.tag_ranges('sel'):
            t.delete('sel.first', 'sel.last')
        before = t.get('insert linestart', 'insert')
        after = t.get('insert', 'insert lineend')
        indent = before[:len(before) - len(before.lstrip(' \t'))]
        stripped = before.rstrip()
        doc = self.current
        unit = doc.indent
        if self._indent_after(doc, stripped):
            rest = after.lstrip()
            pair = stripped[-1:] + rest[:1] in ('{}', '[]', '()')
            tags = stripped.endswith('>') and rest.startswith('</')
            if pair or tags:       # cursor between a pair: open a blank indented line
                t.insert('insert', '\n' + indent + unit)
                pos = t.index('insert')
                t.insert('insert', '\n' + indent)
                t.mark_set('insert', pos)
                t.see('insert')
                return 'break'
            indent += unit
        elif (doc.is_python and re.match(r'\s*(return|pass|break|continue|raise)\b', before)
              and after.strip() == ''
              and not stripped.endswith(('(', '[', '{', '\\', ','))
              and indent.endswith(unit)):
            indent = indent[:-len(unit)]
        t.insert('insert', '\n' + indent)
        t.see('insert')
        return 'break'

    def insert_line_below(self):
        t = self.T()
        if t is None:
            return
        line = t.get('insert linestart', 'insert lineend')
        indent = line[:len(line) - len(line.lstrip(' \t'))]
        if self._indent_after(self.current, line.rstrip()):
            indent += self.current.indent
        t.mark_set('insert', 'insert lineend')
        t.insert('insert', '\n' + indent)
        t.see('insert')

    def _on_tab(self, event):
        if self.comp_visible:
            self._accept_completion()
            return 'break'
        t = event.widget
        first, last = self.selected_lines()
        if t.tag_ranges('sel') and first != last:
            t.edit_separator()
            for ln in range(first, last + 1):
                t.insert(f'{ln}.0', self.current.indent)
            t.edit_separator()
        else:
            if t.tag_ranges('sel'):
                t.delete('sel.first', 'sel.last')
            t.insert('insert', self.current.indent)
        return 'break'

    def _on_shift_tab(self, event):
        t = event.widget
        first, last = self.selected_lines()
        t.edit_separator()
        for ln in range(first, last + 1):
            line = t.get(f'{ln}.0', f'{ln}.end')
            if line.startswith('\t'):
                n = 1
            else:
                n = min(len(self.current.indent), len(line) - len(line.lstrip(' ')))
            if n:
                t.delete(f'{ln}.0', f'{ln}.{n}')
        t.edit_separator()
        return 'break'

    def toggle_comment(self):
        t = self.T()
        if t is None:
            return
        first, last = self.selected_lines()
        lines = {ln: t.get(f'{ln}.0', f'{ln}.end') for ln in range(first, last + 1)}
        non_blank = [(ln, s) for ln, s in lines.items() if s.strip()]
        lang = embedded_language(t.get('1.0', f'{first}.0'), self.current.lang)

        if lang['line']:
            self._toggle_line_comment(t, non_blank, lang['line'])
        elif lang['block']:
            self._toggle_block_comment(t, non_blank, *lang['block'])
        else:
            self.set_status(f"{lang['name']} has no comment syntax")

    def _toggle_line_comment(self, t, non_blank, mark):
        uncomment = bool(non_blank) and all(s.lstrip().startswith(mark) for _, s in non_blank)
        t.edit_separator()
        for ln, s in non_blank:
            stripped = s.lstrip()
            lead = len(s) - len(stripped)
            if uncomment:
                n = len(mark) + (1 if stripped.startswith(mark + ' ') else 0)
                t.delete(f'{ln}.{lead}', f'{ln}.{lead + n}')
            else:
                t.insert(f'{ln}.{lead}', mark + ' ')
        t.edit_separator()

    def _toggle_block_comment(self, t, non_blank, opener, closer):
        if not non_blank:
            return
        (a, top), (b, bottom) = non_blank[0], non_blank[-1]
        lead = len(top) - len(top.lstrip())
        end = len(bottom.rstrip())
        t.edit_separator()
        if top.lstrip().startswith(opener) and bottom.rstrip().endswith(closer):
            start = end - len(closer)          # remove the end first so columns stay valid
            if start > 0 and bottom[start - 1] == ' ':
                start -= 1
            t.delete(f'{b}.{start}', f'{b}.{end}')
            n = len(opener) + (1 if top.lstrip().startswith(opener + ' ') else 0)
            t.delete(f'{a}.{lead}', f'{a}.{lead + n}')
        elif any(opener in s or closer in s for _, s in non_blank):
            self.set_status('Selection already contains a comment; block comments cannot nest')
        else:
            t.insert(f'{b}.{end}', ' ' + closer)
            t.insert(f'{a}.{lead}', opener + ' ')
        t.edit_separator()

    def move_lines(self, delta):
        t = self.T()
        if t is None:
            return
        first, last = self.selected_lines()
        total = int(t.index('end-1c').split('.')[0])
        if (delta < 0 and first <= 1) or (delta > 0 and last >= total):
            return
        had_sel = bool(t.tag_ranges('sel'))
        col = int(t.index('insert').split('.')[1])
        block = t.get(f'{first}.0', f'{last}.end')

        t.edit_separator()
        if delta < 0:
            above = t.get(f'{first - 1}.0', f'{first - 1}.end')
            t.delete(f'{first - 1}.0', f'{last}.end')
            t.insert(f'{first - 1}.0', block + '\n' + above)
            new_first = first - 1
        else:
            below = t.get(f'{last + 1}.0', f'{last + 1}.end')
            t.delete(f'{first}.0', f'{last + 1}.end')
            t.insert(f'{first}.0', below + '\n' + block)
            new_first = first + 1
        new_last = new_first + (last - first)
        t.edit_separator()

        t.tag_remove('sel', '1.0', 'end')
        if had_sel:
            t.tag_add('sel', f'{new_first}.0', f'{new_last}.end')
            t.mark_set('insert', f'{new_last}.end')
        else:
            t.mark_set('insert', f'{new_first}.{col}')
        t.see('insert')
        self._on_cursor_moved()

    def duplicate_lines(self):
        t = self.T()
        if t is None:
            return
        first, last = self.selected_lines()
        col = int(t.index('insert').split('.')[1])
        block = t.get(f'{first}.0', f'{last}.end')
        t.edit_separator()
        t.insert(f'{last}.end', '\n' + block)
        t.edit_separator()
        t.tag_remove('sel', '1.0', 'end')
        t.mark_set('insert', f'{last + 1}.{col}')
        t.see('insert')
        self._on_cursor_moved()

    def delete_lines(self):
        t = self.T()
        if t is None:
            return
        first, last = self.selected_lines()
        total = int(t.index('end-1c').split('.')[0])
        t.edit_separator()
        if last < total:
            t.delete(f'{first}.0', f'{last + 1}.0')
        elif first > 1:
            t.delete(f'{first - 1}.end', f'{last}.end')
        else:
            t.delete(f'{first}.0', f'{last}.end')
        t.edit_separator()
        self._on_cursor_moved()

    def select_all(self):
        t = self.T()
        if t is None:
            return
        t.tag_add('sel', '1.0', 'end-1c')
        t.mark_set('insert', 'end-1c')

    def undo(self):
        t = self.T()
        if t is None:
            return
        try:
            t.edit_undo()
        except tk.TclError:
            self.set_status('Nothing to undo')

    def redo(self):
        t = self.T()
        if t is None:
            return
        try:
            t.edit_redo()
        except tk.TclError:
            self.set_status('Nothing to redo')

    def zoom(self, delta):
        size = 12 if delta == 0 else max(6, min(48, self.font.cget('size') + delta))
        self.font.configure(size=size)
        self.bold_font.configure(size=size)
        for d in self.docs:
            d.set_indent(d.indent)
        if self.current:
            self.current.gutter.redraw()

    def _on_ctrl_wheel(self, event):
        self.zoom(1 if event.delta > 0 else -1)
        return 'break'

    def toggle_wrap(self):
        self.wrap_var.set(not self.wrap_var.get())
        self._apply_wrap()

    def _apply_wrap(self):
        mode = 'word' if self.wrap_var.get() else 'none'
        for d in self.docs:
            d.text.configure(wrap=mode)
        if self.current:
            self.root.after_idle(self.current.gutter.redraw)
        self.set_status(f'Word wrap {"on" if self.wrap_var.get() else "off"}')

    def goto_line(self, n):
        d = self.current
        if not d:
            return
        total = int(d.text.index('end-1c').split('.')[0])
        n = max(1, min(total, int(n)))
        d.text.mark_set('insert', f'{n}.0')
        d.text.see(f'{n}.0')
        d.text.focus_set()
        self._on_cursor_moved()

    # ----- cursor tracking: status, current line, bracket match -----

    def _on_click(self, event):
        self.hide_completions()
        self.root.after_idle(self._on_cursor_moved)

    _IGNORED_KEYS = {
        'Up', 'Down', 'Return', 'Tab', 'Escape', 'Shift_L', 'Shift_R', 'Control_L',
        'Control_R', 'Alt_L', 'Alt_R', 'Caps_Lock', 'ISO_Left_Tab',
    }
    _CURSOR_KEYS = {'Left', 'Right', 'Home', 'End', 'Prior', 'Next'}

    def _on_key_release(self, event):
        self._on_cursor_moved()

        if event.keysym in self._IGNORED_KEYS:
            return
        if event.state & 0x4:      # Ctrl+<key> shortcuts shouldn't touch the popup
            return
        if event.keysym in self._CURSOR_KEYS:
            self.hide_completions()
            return

        ch = event.char
        typed_word_char = bool(ch) and (ch.isalnum() or ch == '_')
        doc = self.current
        lang = doc.lang['name'] if doc else ''
        trigger = ch == '.' or (lang == 'HTML' and ch in ('<', '/')) or (lang in ('CSS', 'SCSS', 'HTML') and ch == '-')
        if typed_word_char or trigger or (event.keysym == 'BackSpace' and self.comp_visible):
            self._schedule_completion()
        else:
            self.hide_completions()

    def _on_cursor_moved(self):
        d = self.current
        if not d:
            return
        t = d.text
        line, col = t.index('insert').split('.')
        self.st_pos.config(text=f'Ln {line}, Col {int(col) + 1}')
        t.tag_remove('curline', '1.0', 'end')
        t.tag_add('curline', 'insert linestart', 'insert lineend+1c')
        self._match_bracket(t)
        d.gutter.redraw()

    def _match_bracket(self, t):
        t.tag_remove('bracket', '1.0', 'end')
        for off in ('insert-1c', 'insert'):
            if off == 'insert-1c' and t.compare('insert', '==', '1.0'):
                continue
            ch = t.get(off, f'{off}+1c')
            if ch in BRACKET_OPEN:
                seg = t.get(off, f'{off}+{BRACKET_SCAN_LIMIT}c')
                target, depth = BRACKET_OPEN[ch], 0
                for i, c in enumerate(seg):
                    if c == ch:
                        depth += 1
                    elif c == target:
                        depth -= 1
                        if depth == 0:
                            t.tag_add('bracket', off, f'{off}+1c')
                            t.tag_add('bracket', f'{off}+{i}c', f'{off}+{i + 1}c')
                            return
                return
            if ch in BRACKET_CLOSE:
                end = f'{off}+1c'
                seg = t.get(f'{end}-{BRACKET_SCAN_LIMIT}c', end)
                target, depth = BRACKET_CLOSE[ch], 0
                for i in range(len(seg) - 1, -1, -1):
                    c = seg[i]
                    if c == ch:
                        depth += 1
                    elif c == target:
                        depth -= 1
                        if depth == 0:
                            pos = f'{end}-{len(seg) - i}c'
                            t.tag_add('bracket', off, end)
                            t.tag_add('bracket', pos, f'{pos}+1c')
                            return
                return
