# Noctalia Editor

A light text editor that looks like a part of the [Noctalia](https://noctalia.dev) shell. A double click on a note, a config
file or a log opens it at once, and no text is ever lost.

A small **Noctalia plugin** shows your recent files and a note in the bar. The editor itself runs as an **AppImage** on any
Linux desktop or from **source**.

<p align="center">
  <img src="docs/screenshots/preview.png" alt="A Markdown file and its preview side by side" width="820">
</p>

<table>
  <tr>
    <td valign="top"><img src="docs/screenshots/editor.png" alt="A config file with syntax colors" width="270"></td>
    <td valign="top"><img src="docs/screenshots/replace.png" alt="Find and replace" width="270"></td>
    <td valign="top"><img src="docs/screenshots/light.png" alt="The same window with a light palette" width="270"></td>
  </tr>
  <tr>
    <td align="center">Config files</td>
    <td align="center">Find and replace</td>
    <td align="center">Light palette</td>
  </tr>
</table>

- **Fast**: a file opens in a fraction of a second. See the [measurements](noctalia-editor-app/README.md#speed).
- **Never loses text**: unsaved text comes back after a crash, a logout or a power cut.
- **Careful with your files**: see [below](#what-happens-to-your-files).
- **Tabs** in one window, line numbers, matching brackets, word wrap, zoom.
- **Find and replace** with match case, whole words and regular expressions.
- **Syntax colors** for about 600 languages, made from Noctalia's palette.
- **Markdown preview** beside the text, with tables, task lists, pictures and code.
- **System files** like `/etc/fstab`: saves them after your system asked for your password. The app itself never runs as root.
- **Follows your theme and your region**: Noctalia's colors, font and corners, also while it is open.
- **Offline**: it never goes online. The preview doesn't load pictures from the internet.

It is made for notes, config files, logs and a quick look at a script. It is not a development environment.

## Setup

| Choose | If you |
| --- | --- |
| [**A: Noctalia plugin**](#a-noctalia-plugin) | use the Noctalia shell and want your files and a note in the bar, with or without the app |
| [**B: AppImage**](#b-appimage) | want one file to download and open, on any desktop. **Not sure? Take this one.** |
| [**C: Source code**](#c-source-code) | want the fastest start, or to change the code |

### A: Noctalia plugin

You need Noctalia 5.4 or newer and `git`.

1. Paste these lines into a terminal:

   ```sh
   noctalia msg plugins source add noctalia-editor git https://github.com/0rz0rz0rz/Noctalia-Editor
   noctalia msg plugins enable 0rz0rz0rz/noctalia-editor
   ```
2. Open Noctalia's settings, click your bar (for example **Bar: default**) and add the **Noctalia Editor** widget in the
   tab **Widget List**. A text icon appears in the bar.
3. Click it.

The plugin is a list of files and a note for the bar, not an editor. With the app (B or C), a click opens the file in it.
Without the app, files open in your default app.

To open it with a key instead, bind this command in your compositor:

```sh
noctalia msg panel-toggle 0rz0rz0rz/noctalia-editor:main
```

**To update**, run `noctalia msg plugins update noctalia-editor`. Noctalia also looks for new versions by itself, unless you switched
that off.

**To remove it**, take the widget off your bar and run:

```sh
noctalia msg plugins disable 0rz0rz0rz/noctalia-editor
noctalia msg plugins source remove noctalia-editor
```

More about the plugin is in its [README](noctalia-editor/README.md).

### B: AppImage

1. Open the [latest release](https://github.com/0rz0rz0rz/Noctalia-Editor/releases/latest) and download the file that ends in
   `.AppImage`, under **Assets**.
2. Allow the file to run: right click it, open **Properties** and switch on **Executable** (some file managers call it
   "Allow running as a program").
3. Double click the file.

Or in a terminal, in the folder with the download:

```sh
chmod +x Noctalia-Editor-0.1.1-x86_64.AppImage
./Noctalia-Editor-0.1.1-x86_64.AppImage
```

To add it to the menu and to *Open with*, [install it](#install).

**To update**, download the new file and use it instead of the old one.

### C: Source code

You need `git`, Python 3.11 or newer, PySide6, Pygments, markdown-it-py and charset-normalizer. On Arch Linux and its relatives:

```sh
sudo pacman -S --needed git pyside6 python-pygments python-markdown-it-py python-charset-normalizer
git clone https://github.com/0rz0rz0rz/Noctalia-Editor.git ~/Noctalia-Editor
python3 ~/Noctalia-Editor/noctalia-editor-app/main.py
```

To add it to the menu and to *Open with*, [install it](#install).

**To update**, run `git -C ~/Noctalia-Editor pull`.

### Install

`tools/install.sh` from the source code adds the app to the menu and to *Open with*, for your user only. It needs `git`,
but no admin password. It works for both B and C.

Get the source code, unless you have it already:

```sh
git clone https://github.com/0rz0rz0rz/Noctalia-Editor.git ~/Noctalia-Editor
```

Then run this line for the source code:

```sh
~/Noctalia-Editor/tools/install.sh
```

Or this one for the AppImage, with the place where you keep it:

```sh
~/Noctalia-Editor/tools/install.sh ~/Downloads/Noctalia-Editor-0.1.1-x86_64.AppImage
```

Keep the folder or the AppImage where it is: the app runs from there. **After an update**, run the same line again; an
AppImage has a new name each time.

### Uninstall

```sh
~/Noctalia-Editor/tools/install.sh --remove
```

This takes the app out of the menu again. Then delete the folder `~/Noctalia-Editor` and the AppImage. Your options stay
in `~/.local/share/noctalia-editor/`. Unsaved text and earlier versions of your files stay in
`~/.local/state/noctalia-editor/`: look there before you delete it.

The plugin is separate: [remove it in Noctalia](#a-noctalia-plugin).

### Default app

Neither way changes your default apps. For types that another app opens without you having chosen it, the editor stays out of
*Open with*, or it would take them over; `tools/install.sh` lists them. To make it the default for plain text, for example:

```sh
xdg-mime default noctalia-editor.desktop text/plain
```

## Keys

| Key | What it does |
| --- | --- |
| `Ctrl+O`, `Ctrl+N`, `Ctrl+W`, `Ctrl+Shift+T` | Open, new tab, close tab, open the closed one again |
| `Ctrl+S`, `Ctrl+Shift+S`, `Ctrl+Alt+S` | Save, save as, save all |
| `Ctrl+Tab`, `Ctrl+Shift+Tab`, `Alt+1` … `Alt+9` | Change the tab |
| `Ctrl+Z`, `Ctrl+Shift+Z` | Undo, redo |
| `Tab`, `Shift+Tab` | Indent and unindent the selected lines |
| `Ctrl+F`, `Ctrl+H` | Find, replace |
| `F3`, `Shift+F3` | Next match, previous match |
| `Ctrl+G` | Go to a line, or to `line:column` |
| `Ctrl+Shift+V` | Text, preview beside it, only the preview (Markdown) |
| `Alt+Z` | Wrap long lines |
| `Ctrl++`, `Ctrl+-`, `Ctrl+0` or `Ctrl` with the wheel | Text size |
| `Ctrl+Q` | Close |

A click on the line at the bottom changes the encoding, the line endings, the indentation or the language. From a terminal,
`noctalia-editor file:12` opens a file at line 12.

## What happens to your files

| You | The app |
| --- | --- |
| open and save | changes only what you edited. Encoding, line endings, tabs, spaces at line ends and the last newline stay, byte for byte. |
| open a file that it can't store again without loss | shows it read-only and says why |
| save | writes a new file beside the old one, waits until it is on the disk, and then swaps them. Rights, owner and links stay. The version before is kept under **⋯ → Earlier versions**: the last 10, for up to 90 days. |
| save a file that another program has changed | asks before anything is overwritten |
| save a file that can't be swapped, for example one with several names | asks, makes a backup and writes into the existing file |
| save a system file | asks your system for the password (`pkexec`) and hands it only this one file |
| type | keeps a copy of the unsaved text, about a second behind you. Only you can read it, and it is deleted after saving. |

## Problems

| Problem | Solution |
| --- | --- |
| The app does not use Noctalia's colors | See [Colors](noctalia-editor-app/README.md#colors). |
| Special characters look wrong | Click the encoding at the bottom and choose *Read again as …* |
| A large file has no colors | Above 3 million characters they are off, so that typing stays fast. |
| A file is too large | The app opens up to 300 MB, or less if there is little free memory. |
| The password window does not appear | It comes from your desktop. In Noctalia, switch on its polkit agent in the settings. |
| The AppImage does not open | Start it in a terminal to see the reason. If it mentions `fuse`, install your distribution's `fuse3` package, or add `--appimage-extract-and-run` after the file name. |

## Development

| Path | Content |
| --- | --- |
| [`noctalia-editor-app/`](noctalia-editor-app/README.md) | The editor |
| [`noctalia-editor/`](noctalia-editor/README.md) | The plugin for the bar |
| `catalog.toml` | What Noctalia reads to install the plugin by its link |
| [`appimage/`](appimage/README.md) | The AppImage build |
| [`tests/`](tests/README.md) | Tests, on generated files only |
| `tools/` | `install.sh`, `screenshots.py` (takes the pictures above), `icons.py` (cuts the icons out of the Tabler font), `collect_licenses.py` (license texts for the AppImage), `catalog.py` (writes `catalog.toml`) |

```sh
python3 tests/run.py                    # all tests
noctalia plugins lint noctalia-editor   # the manifest and the scripts
appimage/build-appimage.sh              # dist/Noctalia-Editor-<version>-x86_64.AppImage
```

The version is written once, in `noctalia-editor/plugin.toml`; the AppImage takes it from there. Run `tools/catalog.py` after
changing it.

**Always check that everything is license compatible.** Before you add a package, library, icon, font or somebody else's
code, make sure that it fits the MIT license. [More on this](appimage/README.md#licenses)

## License

The code is under the [MIT License](LICENSE). The theme code and the way files are saved are based on
[Umbriel-Settings](https://github.com/0rz0rz0rz/Umbriel-Settings) (MIT). The icons are
[Tabler Icons](https://tabler.io/icons) (MIT).

The AppImage also contains software by others under their own licenses, above all **Qt and PySide6 under the LGPL 3**.
[THIRD-PARTY.md](appimage/licenses/THIRD-PARTY.md) lists every part with its license and source code.
