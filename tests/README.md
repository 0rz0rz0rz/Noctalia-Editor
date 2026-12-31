# Tests

```sh
python3 tests/run.py             # everything, in about 15 seconds
python3 tests/run.py save Crash  # only the files and classes with these words in their names
```

| File | What it checks |
| --- | --- |
| `test_textfile.py` | Reading and writing without loss: encodings, byte order marks, line endings, binary and broken files |
| `test_save.py` | Saving: links, rights, owner, other writers, root, and a kill or a full disk before, after and in the middle of every system call |
| `test_processes.py` | The real app as a process: killed while typing and saving, ended by a logout, started twice |
| `test_window.py` | The real window, used with keys and clicks: tabs, questions, changes from outside, finding, status bar, theme changes |
| `test_preview.py` | The preview: pictures, links, scrolling, and that it loads nothing from the internet |
| `test_worker.py` | Colors, search and preview in their own processes, every language, and expressions that never end |
| `test_plugin.py` | The plugin's panel on Luau, its texts and `noctalia plugins lint` |
| `test_install.py` | `tools/install.sh` in a temporary home |
| `test_licenses.py` | That the app uses no package that is missing in `THIRD-PARTY.md` |
| `test_readmes.py` | Links, anchors, versions, keys and settings in the READMEs |
| `sandbox.py`, `windows.py`, `remote.py` | A temporary home with generated files. Nothing outside it is read or written, and no window opens. |

They need PySide6, Pygments, markdown-it-py and charset-normalizer; `luau` and `noctalia` for the plugin. The password window for
system files can't be tested this way: `test_save.py` runs the same script in a user namespace instead.
