# The app

<img src="../docs/screenshots/editor.png" alt="The editor" width="520">

```sh
python3 noctalia-editor-app/main.py [file, file:line or file:line:column …]
python3 noctalia-editor-app/main.py --selftest      # checks itself without a window and saves a picture
```

Only one window opens. Starting the app again opens the files in it, as tabs.

## Speed

Measured on 2026-12-31 (Ryzen 7 5800X3D, Umbriel without a screen, 1280 × 720 at 240 Hz, files in the disk cache) from starting
the program until its text was on the screen, and from sending a key at the end of the file until the screen changed. Median of
8 starts and 40 keys. Another program kept the processor partly busy, so read the numbers as a comparison. Kate had a new profile.

| | First file | Another file, window open | Key, 1 MB | Key, 50 MB | Memory, 1 MB | 50 MB |
| --- | --- | --- | --- | --- | --- | --- |
| **Noctalia Editor** | 205 ms | 80 ms | 23 ms | 20 ms | 99 MB | 350 MB |
| **Noctalia Editor**, AppImage | 401 ms | 152 ms | 23 ms | | 146 MB | |
| Kate 26.12 | 140 ms | 124 ms | 15 ms | 13 ms | 61 MB | 213 MB |

Kate starts faster and needs less memory. With the window open, which is the usual case, this app is the faster one. Of the time
for a key, about 2 ms are the app's; the rest is the way to the screen. Until the text of the 50 MB file was visible, it took
750 ms here and 470 ms in Kate.

### How the colors keep up with typing

Pygments knows all the languages, but it always reads a text from its start. These prototypes were compared:

| Prototype | Result |
| --- | --- |
| Pygments in the window's process, whole text | 40 to 300 ms for 300 KB, up to 900 ms for 1 MB. Typing stops for that long. |
| In a thread | The same work, and it competes with the window for Python's interpreter |
| In a process of its own, whole text | Typing never waits. In a 1 MB file, new colors come up to a second late. |
| **In a process of its own, from the last checkpoint** | **Typing never waits, and the colors of an edited line come within a few milliseconds.** |

The process remembers the state of the lexer every 40 lines. After an edit it goes on from the checkpoint before it, and stops as
soon as the state is the same as before again. 433 of the 605 languages allow this; the others are read in full. Until the
new colors arrive, the old ones move along with the text. tree-sitter was not needed.

A line above 50,000 characters would need more than 20 ms per key in Qt's text widget, so such files are shown read-only. Colors are
off above 3 million characters and in lines above 5,000.

## How it works

| File | Job |
| --- | --- |
| `main.py`, `instance.py` | Command line, single window |
| `window.py`, `tab.py` | The window with its tabs: opening, saving, questions, menus |
| `editor.py` | The text: line numbers, colors, brackets, indenting |
| `findbar.py`, `picker.py`, `previewpane.py` | Find and replace, the lists for language and encoding, the preview |
| `controls.py`, `icons.py`, `style.py`, `syntax.py` | Buttons, cards, questions, Noctalia's look, and the colors of the languages |
| `textfile.py` | From bytes to text and back, without losing anything |
| `save.py`, `root-save.sh` | Everything that writes to a file of yours |
| `recovery.py` | The copies of unsaved text |
| `work.py`, `worker.py` | Processes for colors, search and preview, with a time limit for each job |
| `lexing.py`, `languages.py`, `lexers.py` | Pygments with checkpoints, how a language is found, and languages that Pygments lacks |
| `preview.py` | From Markdown to a page that is safe to show. More kinds can be added to `RENDERERS`; CSV as a table, SVG and HTML are planned. |
| `jobs.py`, `recent.py`, `strings.py` | Reading and writing in the background, recent files, texts and number formats |
| `host/` | Colors, font and corners |
| `selftest.py`, `driver.py` | The self-test |

- A regular expression can take for ever. The search runs in a process that the system ends after 4 seconds, whatever it does.
- Saving compares the file with what was read, twice, and the second time right before the swap.
- Files that can't be swapped are written in place after a backup. If the app is killed in the middle of that, the next start finds
  the half-written file and offers the text again.
- The text for a system file goes to a short shell script that `pkexec` starts as root. It checks the file, writes beside it, and
  swaps the files.
- Waiting until a file and its folder are really on the disk costs less than 2 ms on an SSD, so the app always does it.
- The page of the preview is built from a list of allowed tags. Scripts and styles are dropped, and only pictures beside the file are
  loaded.

## Files

| Path | Content |
| --- | --- |
| `~/.local/share/noctalia-editor/state.json` | Text size, word wrap, whether recent files are remembered |
| `~/.local/share/noctalia-editor/recent.json`, `languages.json` | The last 24 opened files, for the start page and the plugin, and the languages you chose |
| `~/.local/state/noctalia-editor/recovery/` | Unsaved text, deleted after saving |
| `~/.local/state/noctalia-editor/backups/` | Earlier versions of files you saved: the last 10 of each, for up to 90 days |
| `~/.local/state/noctalia-editor/saving/` | Notes about a save that is running |

Only you can read them. Switch off **⋯ → Remember recent files** and the list is deleted.

## Colors

The app takes the first of these that exists, and follows changes while it is open:

1. `~/.config/noctalia-editor/noctalia-palette.conf`, written by a Noctalia user template
2. `~/.config/umbriel-settings/noctalia-palette.conf`, the same file of
   [Umbriel-Settings](https://github.com/0rz0rz0rz/Umbriel-Settings)
3. The color scheme chosen in qt6ct, which Noctalia can write
4. The colors of your desktop

For exact colors without Umbriel-Settings, save this as `~/.config/noctalia/templates/noctalia-editor-palette.conf`:

```
<* for name, value in colors *>
{{ name }}={{ value.default.hex }}
<* endfor *>
```

and register it in Noctalia's configuration:

```toml
[theme.templates.user.noctalia_editor]
input_path = "$XDG_CONFIG_HOME/noctalia/templates/noctalia-editor-palette.conf"
output_path = "$XDG_CONFIG_HOME/noctalia-editor/noctalia-palette.conf"
```

The font and the corner radius come from Noctalia's `[shell]` settings. The text itself uses the fixed-width font of your system.
