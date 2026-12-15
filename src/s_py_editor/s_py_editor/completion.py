"""Autocomplete popup."""

import re

try:
    import jedi
except ImportError:
    jedi = None

from .config import AUTOCOMPLETE_DELAY_MS, MAX_BUFFER_WORDS_SIZE, PYTHON_WORDS
from .languages import HTML_ATTRS, HTML_TAGS, VOID_TAGS, embedded_language


class CompletionMixin:
    # =====================================================================
    # autocomplete
    # =====================================================================

    def _schedule_completion(self):
        if self._comp_job is not None:
            self.root.after_cancel(self._comp_job)
        self._comp_job = self.root.after(AUTOCOMPLETE_DELAY_MS, lambda: self.show_completions(force=False))

    def show_completions(self, force=True):
        self._comp_job = None
        d = self.current
        if not d or d.lexer is None:
            return
        t = d.text
        line, col = (int(x) for x in t.index('insert').split('.'))
        before = t.get('insert linestart', 'insert')

        if d.is_python and '#' in before:
            self.hide_completions()
            return

        lang = d.lang
        if lang['name'] == 'HTML':
            lang = embedded_language(t.get('1.0', 'insert'), lang)
        html = lang['name'] == 'HTML'
        dashed = lang['name'] in ('HTML', 'CSS', 'SCSS')
        if lang['line'] == '//' and before.lstrip().startswith('//'):
            self.hide_completions()
            return

        m = re.search(r'[\w-]+$' if dashed else r'\w+$', before)
        word = m.group() if m else ''
        if word and word[0].isdigit():
            self.hide_completions()
            return
        prev = before[len(before) - len(word) - 1] if len(before) > len(word) else ''
        after_dot = prev == '.' and not dashed

        html_items = None
        if html:
            head = before[:len(before) - len(word)]
            if head.endswith('</'):
                seen_tags = re.findall(r'<([A-Za-z][\w-]*)', t.get('1.0', 'insert'))
                html_items = [x + '>' for x in dict.fromkeys(reversed(seen_tags))
                              if x.lower() not in VOID_TAGS]
                if t.get('insert', 'insert+1c') not in ('', '\n'):
                    html_items = []
            elif head.endswith('<'):
                html_items = HTML_TAGS
            elif re.search(r'<[A-Za-z][^<>]*\s$', head) and head.count('"') % 2 == 0:
                html_items = HTML_ATTRS
            elif not word:
                self.hide_completions()
                return

        if not force and not word and not after_dot and html_items is None:
            self.hide_completions()
            return

        items = []
        seen = set()

        if not d.is_python:
            pass
        elif jedi is not None:
            try:
                script = jedi.Script(t.get('1.0', 'end-1c'), path=d.path)
                for c in script.complete(line, col):
                    if c.name not in seen and c.name != word:
                        seen.add(c.name)
                        items.append((c.name, c.get_completion_prefix_length()))
            except Exception as e:
                if not self._jedi_error_shown:
                    self._jedi_error_shown = True
                    self.set_status(f'Jedi error: {type(e).__name__}: {e}')
        elif force and not self._jedi_tip_shown:
            self._jedi_tip_shown = True
            self.set_status('Tip: pip install jedi for smarter completions')

        if html_items is not None:
            for name in html_items:
                if name.startswith(word.lower()) and name != word:
                    items.append((name, len(word)))
        elif word and not after_dot:
            low = word.lower()
            candidates = list(PYTHON_WORDS if d.is_python else lang['words'])
            src = t.get('1.0', 'end-1c')
            if len(src) <= MAX_BUFFER_WORDS_SIZE:
                pattern = r'[A-Za-z_][\w-]{2,}' if dashed else r'[A-Za-z_]\w{2,}'
                candidates += sorted(set(re.findall(pattern, src)))
            for name in candidates:
                if name in seen or name == word:
                    continue
                if name.lower().startswith(low):
                    seen.add(name)
                    items.append((name, len(word)))

        if not items:
            self.hide_completions()
            return

        self.comp_items = items[:200]
        self.comp_navigated = False
        self.comp_list.delete(0, 'end')
        for name, _ in self.comp_items:
            self.comp_list.insert('end', name)
        self.comp_list.selection_clear(0, 'end')
        self.comp_list.selection_set(0)
        self.comp_list.activate(0)
        self.comp_list.see(0)

        bbox = t.bbox(f'insert-{len(word)}c')
        if not bbox:
            self.hide_completions()
            return
        x, y, _, h = bbox
        rows = min(8, len(self.comp_items))
        self.comp_list.config(height=rows)
        popup_h = rows * self.font.metrics('linespace') + 6
        if y + h + popup_h > t.winfo_height() and y - popup_h > 0:
            py = y - popup_h
        else:
            py = y + h
        self.comp_list.place(in_=t, x=x, y=py)
        self.comp_list.lift()
        self.comp_visible = True

    def hide_completions(self):
        if self._comp_job is not None:
            self.root.after_cancel(self._comp_job)
            self._comp_job = None
        if self.comp_visible:
            self.comp_list.place_forget()
            self.comp_visible = False

    def _move_completion(self, step):
        sel = self.comp_list.curselection()
        idx = sel[0] if sel else 0
        idx = max(0, min(len(self.comp_items) - 1, idx + step))
        self.comp_list.selection_clear(0, 'end')
        self.comp_list.selection_set(idx)
        self.comp_list.activate(idx)
        self.comp_list.see(idx)
        self.comp_navigated = True

    def _on_up(self, event):
        if self.comp_visible:
            self._move_completion(-1)
            return 'break'

    def _on_down(self, event):
        if self.comp_visible:
            self._move_completion(1)
            return 'break'

    def _on_escape(self, event):
        if self.comp_visible:
            self.hide_completions()
            return 'break'
        if self.find_visible:
            self.close_find()
            return 'break'

    def _on_comp_click(self, event):
        idx = self.comp_list.nearest(event.y)
        self.comp_list.selection_clear(0, 'end')
        self.comp_list.selection_set(idx)
        self._accept_completion()
        return 'break'

    def _accept_completion(self):
        sel = self.comp_list.curselection()
        t = self.T()
        if not sel or t is None:
            self.hide_completions()
            return
        name, prefix_len = self.comp_items[sel[0]]
        if prefix_len:
            t.delete(f'insert-{prefix_len}c', 'insert')
        t.insert('insert', name)
        self.hide_completions()
        t.focus_set()
