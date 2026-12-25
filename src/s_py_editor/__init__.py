"""s-py-editor — a terminal-based Python code editor.

The package version is defined here so that both the build backend
(``pyproject.toml`` → ``version = { attr = "s_py_editor.__version__" }``)
and the runtime (``_get_version()`` in ``__main__.py``) can read it
from a single source of truth.
"""

__version__ = "0.1.11"

__all__ = ["__version__"]