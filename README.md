# s-py-editor

A terminal-based Python code editor with syntax highlighting, auto-completion,
line numbers, a file sidebar, and a built-in runner. Run a selection, a loop,
or a whole file without leaving the editor. It also works well on phones
(Termux).

## Install

```bash
pipx install s-py-editor
```

Or with pip:

```bash
pip install s-py-editor
```

## Usage

```bash
spy                  # start with an empty buffer
spy myfile.py        # open a specific file
spy -v               # print the version and exit
spy --version        # same as -v
spy -h               # print help and exit
spy --help           # same as -h
```

The sidebar always lists the directory you launched `spy` from.

## Key bindings

| Key | Action |
|-----|--------|
| `F1` / `Ctrl+O` | Show in-editor key bindings |
| `F5` / `Ctrl+R` | Run selection → enclosing loop → whole file |
| `Ctrl+S` | Save (asks for a filename if the buffer is untitled) |
| `Ctrl+A` | Select all |
| `Ctrl+Z` / `Ctrl+Y` | Undo / redo |
| `Tab` / `Shift+Tab` | Indent / dedent (`Tab` also accepts a completion) |
| `Ctrl+B` | Show / hide the sidebar |
| `Ctrl+E` | Show / hide the output panel |
| `Ctrl+G` / `F6` | Focus the input bar (while a script is running) |
| `Ctrl+X` | Stop running code |
| `Ctrl+T` | Toggle mouse support |
| `Ctrl+K` | Release mouse temporarily to open the keyboard (Termux) |
| `Ctrl+Q` / `Ctrl+C` | Quit |

If the buffer has unsaved changes, quitting or opening another file asks you to
repeat the action to confirm.

## Help panel

Press `F1` or `Ctrl+O` (or tap the **`[?]`** button on the bottom bar on
Termux) to show a scrollable reference of every key binding, right inside the
editor. The output panel and input bar stay visible while help is open, so you
can read it next to a running script.

Close help with `F1`, `Ctrl+O`, `Esc`, or the `[?]` button. Scroll it with
`↑` / `↓` / `PgUp` / `PgDn` / `Home` / `End`.

## Running code

`F5` picks what to run, in this order:

1. **Selection**, if you have text selected
2. **Enclosing loop**, if the cursor is inside a `for` / `while`
3. **Whole file**

Code runs in a separate Python process, so:

- `Ctrl+X` stops it for real, even during `time.sleep()` or a tight loop
- `sys.exit()` and crashes can't affect the editor
- Every run starts fresh, so variables from earlier runs don't carry over
- Tracebacks show your real file name and the correct line numbers, even when
  running a selection or loop

### Input Bar

If your script calls `input()`, the editor automatically opens an input bar at the bottom of the screen.

- **Enter**: Sends the typed text to the script's standard input.
- **Ctrl+D**: Sends EOF (End of File).
- **Esc**: Returns focus to the editor without stopping the script.

You can return to the input bar at any time by pressing `Ctrl+G`.

## Output panel

Output appears in a panel docked above the status bar. It uses the full terminal
width, wraps long lines, and resizes with the terminal (for example when a
soft keyboard opens). It keeps the last 100,000 characters.

| Key | Action |
|-----|--------|
| `Alt+↑` / `Alt+↓` | Scroll one line (`Ctrl+↑` / `Ctrl+↓` also work) |
| `Alt+PgUp` / `Alt+PgDn` | Scroll one page |
| `Alt+Home` | Jump to the oldest output |
| `Alt+End` | Jump to the newest output and follow it |
| Swipe / mouse wheel over the panel | Scroll 3 lines (mouse mode must be on) |

While you're scrolled up, the header shows your position, and the view holds
still even if the script keeps printing. Each new run jumps back to the newest
output.

## Header Bar

The top line of the screen always shows the editor name and version, the current file name (with an asterisk if unsaved), and the Python version running your code.

## Sidebar

When the sidebar is focused (`Ctrl+B`):

- `↑` / `↓`: move selection
- `→` / `←`: expand / collapse folders
- `Enter`: open file or toggle folder
- `Ctrl+R`: refresh directory listing
- `Tab`: focus the editor

## Saving

- Saves are atomic (a temp file is swapped in), so a crash mid-save can't wipe your file
- `.py` is only added when the filename has no extension (`notes.txt` stays `notes.txt`)
- Saving over an existing file asks you to press `Enter` a second time to confirm
- On a phone, the filename prompt appears as a bar on the bottom line, right above the keyboard

## Termux / Android

- **Help panel**: `F1` isn't available on most Termux keyboards. Use
  **`Ctrl+O`** (tap CTRL, then O) or tap the **`[?]`** button on the bottom bar
  (visible when mouse mode is on). Both open the same in-editor help.
- **Mouse support starts off on Termux**, because mouse reporting stops taps from
  reopening the soft keyboard. Press `Ctrl+T` to turn it on (needed for swipe
  scrolling) and off again.
- **Soft Keyboard**: If you turn mouse support on but need the keyboard back, tap the **`[KB]`** button on the bottom bar (or press `Ctrl+K`). This temporarily releases the mouse so your next tap opens the keyboard.
- **Input Prompt**: If a script is waiting for `input()`, a green **`[IN]`** button appears on the bottom bar. Tap it to jump straight to the input bar.
- For `Alt` shortcuts, tap **ALT** in the extra-keys row, then the key.
- Add `CTRL`, `ESC`, `ALT` and a keyboard toggle to your extra keys in
  `~/.termux/termux.properties`, then run `termux-reload-settings`:

```
extra-keys = [['ESC','TAB','CTRL','ALT','KEYBOARD','UP','DOWN','LEFT','RIGHT']]
```

## Requirements

- Python 3.9+
- `prompt_toolkit>=3.0`
- `pygments>=2.0`
- `jedi>=0.18` (installed automatically, for smart completions)

## License

MIT — see [LICENSE](https://github.com/Sizasutfu/s_py_editor/blob/main/LICENSE) for details.