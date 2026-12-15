"""Helpers for running Python code."""

import ast
import textwrap


# ---------- Code running helpers ----------

LAUNCHER = r'''
import sys, linecache, traceback
path, display, filevar = sys.argv[1], sys.argv[2], sys.argv[3]
with open(path, 'r', encoding='utf-8') as f:
    src = f.read()
linecache.cache[display] = (len(src), None, src.splitlines(True), display)
g = {'__name__': '__main__'}
if filevar:
    g['__file__'] = filevar
sys.argv = [filevar or display]
try:
    exec(compile(src, display, 'exec'), g)
except SystemExit:
    raise
except BaseException:
    et, ev, tb = sys.exc_info()
    traceback.print_exception(et, ev, tb.tb_next)
    sys.exit(1)
'''


def enclosing_loop(text, line):
    """Innermost for/while loop containing the 1-based line, or None."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return None

    best = None
    for node in ast.walk(tree):
        if isinstance(node, (ast.For, ast.While, ast.AsyncFor)):
            if node.lineno <= line <= node.end_lineno:
                if best is None or (node.end_lineno - node.lineno) <= (best.end_lineno - best.lineno):
                    best = node
    if best is None:
        return None
    lines = text.split('\n')
    segment = '\n'.join(lines[best.lineno - 1:best.end_lineno])
    return textwrap.dedent(segment), best.lineno
