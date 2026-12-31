# The AppImage

<img src="recipe/noctalia-editor.png" alt="Icon of Noctalia Editor" width="96">

```sh
appimage/build-appimage.sh
```

builds `dist/Noctalia-Editor-<version>-<arch>.AppImage` (42 MB). It needs `python3`, `curl`, `readelf` (binutils) and, the
first time, a network connection. Only x86_64 has been built and tested. When the build is done, it removes older versions from
`dist/`.

| File | Job |
| --- | --- |
| `build-appimage.sh` | Builds the AppImage |
| `prune-qt.py` | Leaves out the parts of Qt that the app does not use |
| `fetch-pinned.sh` | Downloads Python, Qt, the Python packages and the build tools into `cache/` and checks every file |
| `pins.sh`, `*.lock` | The versions and checksums of those files |
| `requirements.txt` | The Python packages inside the AppImage |
| `licenses/` | The licenses of everything inside, and where to get the source code |
| `recipe/` | Desktop entry, start script and icon |
| `icon.svg` | The icon's source: `rsvg-convert -w 256 appimage/icon.svg -o appimage/recipe/noctalia-editor.png` |

## Self-test

The AppImage brings its own Python and Qt, so tests with those of the system prove nothing for it. Run this after every build:

```sh
dist/Noctalia-Editor-*.AppImage --selftest /tmp/noctalia-editor.png
```

It opens, edits and saves generated files in several encodings, and checks colors, search, preview and recovery.

## Licenses

Everything inside must be compatible with the MIT license, and nothing may be available under the GPL only. That is why
QScintilla and KTextEditor, which look like the obvious choice for an editor, are not used.

**Always check the license before you add or update something**, also of the libraries inside a wheel. Then:

1. Add it to [`licenses/THIRD-PARTY.md`](licenses/THIRD-PARTY.md), with its license text if it brings none.
2. Add it to the list of checked packages in `build-appimage.sh`.
3. After a new version of Qt or Python, run `python3 tools/collect_licenses.py`. It collects the texts of the libraries
   inside them from the official source code.

The build stops at packages that are not on that list, at the GPL libraries it knows, and when a version in the notice is
out of date. It can't judge a license for you. In the finished AppImage the texts are in
`usr/share/licenses/noctalia-editor/`.
