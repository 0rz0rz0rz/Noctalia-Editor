# Software inside the AppImage

Noctalia Editor itself is under the MIT License. The AppImage also contains the software below, unchanged and as separate
files. Each keeps its own license. In the AppImage, this list and all texts are in `usr/share/licenses/noctalia-editor/`.

| Software | Version | License | Text |
| --- | --- | --- | --- |
| Qt | 6.12.0 | LGPL-3.0 | `LGPL-3.0.txt`, `GPL-3.0.txt` |
| PySide6 and Shiboken6 | 6.12.0 | LGPL-3.0 | `LGPL-3.0.txt`, `GPL-3.0.txt` |
| Libraries inside Qt and PySide6 | | mostly MIT, BSD and Apache-2.0; two small parts LGPL-2.1 and MPL-2.0 | `qt-third-party.txt` |
| ICU | 73 | Unicode-3.0 | `icu.txt` |
| Python | 3.12.15 | PSF-2.0, the libraries in it MIT, BSD and similar | `python.txt` |
| Pygments | 2.21.1 | BSD-2-Clause; its Robot Framework lexer Apache-2.0 | `pygments.txt`, `pygments-authors.txt`, `Apache-2.0.txt` |
| markdown-it-py | 4.2.0 | MIT | `markdown-it-py.txt`, `markdown-it.txt` |
| mdurl | 0.1.2 | MIT | `mdurl.txt` |
| charset-normalizer | 3.5.1 | MIT | `charset-normalizer.txt` |
| Tabler Icons | | MIT | `tabler-icons.txt` |
| Start files of python-appimage | 1.4.7 | MIT | `python-appimage.txt` |
| AppImage runtime | 20251108 | MIT | `appimage-runtime/` |
| libfuse, inside the runtime | 3.15.0 | LGPL-2.1 | `appimage-runtime/` |
| musl, squashfuse, zstd, zlib, inside the runtime | | MIT, BSD, zlib | `appimage-runtime/` |

`GPL-3.0.txt` is here because the LGPL-3.0 is written as an addition to it. Nothing in the AppImage is available under the
GPL only.

Where a part offers a choice that includes the GPL, such as FreeType, the other license is used. The LGPL-2.1 and MPL-2.0
parts are the description of KDE's menu protocol and the Public Suffix List; their source is part of Qt's.

## Notes on Pygments

- `pygments/lexers/robotframework.py`: Copyright 2012 Nokia Siemens Networks Oyj, Apache License 2.0, unchanged.
- The MIPS lexer is based on [emacs-mips-mode](https://github.com/hlissner/emacs-mips-mode), and the word lists of the xtlang
  lexer come from [extempore-emacs-mode](https://github.com/extemporelang/extempore-emacs-mode). Both are MIT.
- The editor uses none of its color themes.

## Notes on Qt

This software is based in part on the work of the Independent JPEG Group. Portions of this software are copyright The
FreeType Project (<https://freetype.org>). All rights reserved.

## Source code

- Pygments, markdown-it-py, mdurl and charset-normalizer: <https://pypi.org>, by name and version
- Qt: <https://download.qt.io/official_releases/qt/6.12/6.12.0/single/>
- ICU: <https://github.com/unicode-org/icu/tree/release-73-2>
- PySide6 and Shiboken6: <https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.12.0-src/>
- libfuse: <https://github.com/libfuse/libfuse/releases/tag/fuse-3.15.0>; its patch and the source and build scripts of the
  runtime: <https://github.com/AppImage/type2-runtime/tree/20251108>

## Using your own version of them

You may change these libraries and run Noctalia Editor with your version:

1. Unpack the AppImage: `./Noctalia-Editor-*.AppImage --appimage-extract`
2. Replace the files in `squashfs-root/opt/python3.12/lib/python3.12/site-packages/`, in `PySide6` or `shiboken6`.
3. Start `squashfs-root/AppRun`, or pack the folder again with
   [appimagetool](https://github.com/AppImage/appimagetool). Its option `--runtime-file` takes your own runtime.

You may also reverse engineer the AppImage to find errors in such changes.
