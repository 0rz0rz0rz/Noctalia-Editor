# Noctalia Editor

A bar icon that opens a panel with your recent text files and a note. A click opens a file in the
[Noctalia Editor](https://github.com/0rz0rz0rz/Noctalia-Editor) app.

![The panel with recent files and a note](screenshots/panel.png)

## Plugin

| Field | Value |
| --- | --- |
| ID | `0rz0rz0rz/noctalia-editor` |
| Entries | Bar widget: `bar`; panel: `main` |
| Version | `0.1.1` |
| Needs Noctalia | `5.4.0` or newer (plugin API 43) |

## Requirements

- `setsid` (util-linux) and `xdg-open` (xdg-utils) open the files.
- Recommended: the [Noctalia Editor](https://github.com/0rz0rz0rz/Noctalia-Editor#setup) app.

## Setup

1. Install the plugin: [how](https://github.com/0rz0rz0rz/Noctalia-Editor#a-noctalia-plugin). If it is already in
   Noctalia's list, enable it in the settings under **Plugins**.
2. Open Noctalia's settings, click your bar (for example **Bar: default**) and add the **Noctalia Editor** widget
   (`bar`) in the tab **Widget List**. A text icon appears in the bar.
3. Install the [app](https://github.com/0rz0rz0rz/Noctalia-Editor#setup). If you use the AppImage without
   `tools/install.sh`, enter its full path in the plugin's settings.

### Without the app

The plugin also works alone. You can write your note in the panel, and its button opens the note in your default app. *Recent
files* stays empty, because the app writes that list.

## Usage

On the icon in the bar:

- **Click** opens or closes the panel.
- **Right click** opens the app.

The note saves itself about a second after the last key, and when the panel closes. The button beside it opens it as a file. If you
delete the whole text, another button brings it back until you close the panel.

The panel also opens from a terminal or a keybind:

```sh
noctalia msg panel-toggle 0rz0rz0rz/noctalia-editor:main
```

## Settings

The gear in the panel opens them.

| Setting | Type | Default | Description |
| --- | --- | --- | --- |
| `command` | `string` | `noctalia-editor` | Starts the app: a name in `PATH`, or the full path of the AppImage |

## Problems

| Problem | Solution |
| --- | --- |
| Files open in another app | The plugin does not find Noctalia Editor. Install it, or enter its command in the settings. |
| *Recent files* is empty | Switch on **⋯ → Remember recent files** in the app. |
| "Another program has changed the note" | The note was open in two places. Choose which text to keep; until then, the text of the panel is in `note-unsaved.md` beside the note. |

## Notes

- *Recent files* shows what you opened in the app.
- The note is the file `~/.local/state/noctalia/plugins/data/0rz0rz0rz/noctalia-editor/note.md`. Only you can read it.
- It works offline and changes no other files.
- The code is under the MIT License, see `LICENSE`.
