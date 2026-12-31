"""--selftest: open, edit, save, color, search and preview generated texts in a temporary folder."""

import os
import sys
import tempfile
import traceback

import driver

PAGE = """# Noctalia Editor

This picture is from the **self-test**. Everything in it was made in a temporary folder.

| Part | Works |
| --- | --- |
| Open and save | yes |
| Colors | yes |

- [x] Preview
- [ ] Coffee

```python
def answer():
    return 42  # not from the internet
```
"""


def main(picture):
    picture = os.path.abspath(picture) if picture else ""
    with tempfile.TemporaryDirectory(prefix="noctalia-editor-") as home:
        driver.isolate(home)
        try:
            check(home, picture or os.path.join(tempfile.gettempdir(), "noctalia-editor-selftest.png"))
        except Exception as error:
            traceback.print_exc()
            print(f"selftest FAILED: {error}", file=sys.stderr)
            return 1
    return 0


def expect(what, found, wanted):
    if found != wanted:
        raise RuntimeError(f"{what}: {found!r} instead of {wanted!r}")
    print("ok: " + what)


def check(home, target):
    import main as entry
    app = entry.create_app()
    folder = os.path.join(home, "files")
    os.mkdir(folder)
    text = "Привет, это обычный текст на русском языке, чтобы угадать кодировку.\r\n"
    files = {"fstab": b"# /etc/fstab\nUUID=0000-0000 / btrfs rw,noatime 0 0\n", "russian.txt": text.encode("cp1251"),
             "wide.txt": b"\xff\xfe" + "a\r\nb\n".encode("utf-16-le"), "a.md": PAGE.encode()}
    paths = {name: os.path.join(folder, name) for name in files}
    for name, data in files.items():
        with open(paths[name], "wb") as handle:
            handle.write(data)

    window = entry.create_window(app)
    window.resize(1080, 760)
    window.start([[path, 0, 1] for path in paths.values()])
    window.show()
    driver.quiet(window)
    tabs = dict(zip(paths, window.ordered_tabs(), strict=True))
    expect("another encoding", tabs["russian.txt"].editor.text(), text.replace("\r\n", "\n"))
    for name, data in files.items():
        tab = tabs[name]
        window.select(tab)
        tab.editor.insertPlainText("x")
        window.act("save")
        driver.quiet(window)
        mark = len(tab.format.bom)
        with open(paths[name], "rb") as handle:
            expect(f"save {name}", handle.read(), data[:mark] + "x".encode(tab.format.encoding) + data[mark:])
        tab.editor.undo()
        window.act("save")
        driver.quiet(window)
        with open(paths[name], "rb") as handle:
            expect(f"undo and save {name}", handle.read(), data)
    expect("languages", [tab.language_name for tab in tabs.values()], ["fstab", "Plain text", "Plain text", "Markdown"])
    expect("colors", bool(tabs["fstab"].editor.doc_colors and any(tabs["fstab"].editor.doc_colors)), True)

    window.select(tabs["a.md"])
    window._set_mode(window.tab, "both")
    driver.wait(lambda: hasattr(window.tab, "previewed"))
    expect("preview", "not from the internet" in window.tab.preview.toPlainText(), True)
    window.act("find")
    window.find_bar.field.setText("the")
    driver.wait(lambda: window.found and window.found["ready"])
    expect("search", window.find_bar.count.text(), "1 of 2")
    window._close_find()
    window.pick_language()
    driver.wait(window.picker.isVisible)
    print(f"languages to choose from: {len(window.languages)}")
    window.picker.close_with()

    window.tab.editor.go_to(1)
    window.tab.editor.insertPlainText("y")
    window.keep_everything()
    kept = [name for name in os.listdir(window.store.folder) if name.endswith(".unsaved")]
    expect("recovery", len(kept), 1)
    window.tab.editor.undo()
    driver.quiet(window)
    driver.pause(0.2)
    if not window.grab().save(target):
        raise RuntimeError(f"cannot write {target}")
    driver.close(window)
    print(f"selftest passed, picture: {target}")
