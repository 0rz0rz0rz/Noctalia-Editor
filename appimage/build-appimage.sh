#!/usr/bin/env bash
# Build the Noctalia Editor AppImage into ./dist (run from anywhere).
#
#   appimage/build-appimage.sh
#
# Needs network access. Every download (python-appimage, the Python base image,
# appimagetool, the runtime and the wheels from requirements.txt with their dependencies) is
# checked against appimage/pins.sh and the *.lock files first (fetch-pinned.sh;
# downloads are cached under appimage/cache/); the AppImage's pip then installs
# only from those verified wheels.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(dirname "$here")"
dist="$root/dist"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

# One version for the plugin, the AppImage and the release tag.
version="$(sed -n 's/^version = "\(.*\)"$/\1/p' "$root/noctalia-editor/plugin.toml" | head -n 1)"
[ -n "$version" ] || { echo "No version in plugin.toml" >&2; exit 1; }
arch="$(uname -m)"

"$here/fetch-pinned.sh" "$work" "$arch"

# Stage a clean copy: noctalia-editor/ inside the AppImage is noctalia-editor-app/ plus the icon.
mkdir -p "$work/recipe" "$work/extra"
cp "$here"/recipe/* "$work/recipe/"
cp "$here/requirements.txt" "$work/recipe/requirements.txt"
stage="$work/extra/noctalia-editor"
cp -R "$root/noctalia-editor-app" "$stage"
cp "$here/recipe/noctalia-editor.png" "$stage/"
rm -f "$stage/README.md"
find "$work/extra" -name __pycache__ -type d -prune -exec rm -rf {} +

# --no-packaging leaves an AppDir; appimagetool is run here because
# python-appimage mishandles output names derived from a desktop entry name
# containing spaces. PIP_NO_INDEX: the base image's pip installs the
# requirements from the verified wheels only, never PyPI.
(
    cd "$work"
    PIP_NO_INDEX=1 PIP_FIND_LINKS="$work/wheels" PIP_DISABLE_PIP_VERSION_CHECK=1 \
        "$work/venv/bin/python-appimage" build app --no-packaging \
        -b "$(echo "$work"/base/python*.AppImage)" -n noctalia-editor \
        "$work/recipe" \
        -x "$work/extra/noctalia-editor"
)

appdir="$(find "$work" -maxdepth 1 -mindepth 1 -type d -name '*-'"$arch" | head -n 1)"
[ -n "$appdir" ] || { echo "AppDir was not produced" >&2; exit 1; }
chmod -R a+rX "$appdir"

# The app uses five Qt modules and a few plugins. Everything that none of them needs goes.
pyside="$(find "$appdir" -type d -name PySide6 -path '*site-packages*' | head -n 1)"
[ -n "$pyside" ] || { echo "PySide6 not found in AppDir" >&2; exit 1; }
command -v readelf >/dev/null || { echo "readelf (binutils) is required" >&2; exit 1; }
python3 -I "$here/prune-qt.py" "$pyside"

# python-appimage ships pip/build tooling, Tk, the stdlib test suite and a folder
# of C libraries, some of them GPL (readline, gdbm). The app needs none of them.
stdlib="$(find "$appdir/opt" -maxdepth 3 -type d -name 'python3.*' -path '*/lib/*' | head -n 1)"
[ -n "$stdlib" ] || { echo "Python stdlib not found in AppDir" >&2; exit 1; }
find "$stdlib" -maxdepth 1 \( -name test -o -name tkinter -o -name idlelib -o -name turtledemo \
    -o -name lib2to3 -o -name ensurepip -o -name 'config-*' \) -exec rm -rf {} +
for module in "$stdlib"/lib-dynload/*.so; do
    for library in $(readelf -d "$module" | sed -n 's/.*(NEEDED).*\[\(.*\)\]/\1/p'); do
        if [ -e "$appdir/usr/lib/$library" ]; then rm -f "$module"; break; fi
    done
done
rm -rf "$appdir/usr/lib" "$appdir/usr/share/tcltk" "$stdlib"/lib-dynload/{_test,_ctypes_test,_xx,xx}*
for name in pip build pyproject_hooks certifi packaging; do
    rm -rf "${stdlib:?}/site-packages/$name" "${stdlib:?}/site-packages/$name"-*.dist-info
done
find "$appdir/usr/bin" "$stdlib/../../bin" -mindepth 1 ! -name 'python*' -delete

# Everything inside must work together with the MIT license. These packages were
# checked; a new one stops the build until it is, too.
for info in "$stdlib"/site-packages/*.dist-info; do
    case "$(basename "$info")" in
        pyside6_essentials-*|shiboken6-*|pygments-*|markdown_it_py-*|mdurl-*|charset_normalizer-*) ;;
        *) echo "Check the license first: $(basename "$info")" >&2; exit 1 ;;
    esac
done
gpl="$(find "$appdir" | grep -iE '(readline|gdbm|qscintilla|ktexteditor|kf[56])[^/]*\.so' || true)"
[ -z "$gpl" ] || { echo "GPL library in the AppImage: $gpl" >&2; exit 1; }

licenses="$appdir/usr/share/licenses/noctalia-editor"
mkdir -p "$licenses"
cp -R "$here"/licenses/. "$licenses/"
cp "$root/LICENSE" "$licenses/LICENSE"
cp "$root/noctalia-editor-app/fonts/LICENSE-tabler-icons.txt" "$licenses/tabler-icons.txt"
packages="$stdlib/site-packages"
cp "$packages"/pygments-*.dist-info/licenses/LICENSE "$licenses/pygments.txt"
cp "$packages"/pygments-*.dist-info/licenses/AUTHORS "$licenses/pygments-authors.txt"
cp "$packages"/markdown_it_py-*.dist-info/licenses/LICENSE "$licenses/markdown-it-py.txt"
cp "$packages"/markdown_it_py-*.dist-info/licenses/LICENSE.markdown-it "$licenses/markdown-it.txt"
cp "$packages"/mdurl-*.dist-info/LICENSE "$licenses/mdurl.txt"
cp "$packages"/charset_normalizer-*.dist-info/licenses/LICENSE "$licenses/charset-normalizer.txt"
# The versions in the notice and the collected texts must be the ones inside.
qt="$(sed -n 's/^PySide6-Essentials==//p' "$here/requirements.txt")"
grep -qF "inside Qt $qt and PySide6 $qt" "$licenses/qt-third-party.txt" && compgen -G "$pyside/Qt/lib/libicuuc.so.73*" >/dev/null \
    || { echo "Run tools/collect_licenses.py for Qt $qt, and check ICU_VERSION there" >&2; exit 1; }
for version_of in "Qt | $qt" "PySide6 and Shiboken6 | $qt" \
    "Pygments | $(sed -n 's/^pygments==//p' "$here/requirements.txt")" \
    "markdown-it-py | $(sed -n 's/^markdown-it-py==//p' "$here/requirements.txt")" \
    "mdurl | $(sed -n 's/^mdurl==//p' "$here/requirements.txt")" \
    "charset-normalizer | $(sed -n 's/^charset-normalizer==//p' "$here/requirements.txt")" \
    "Python | $(basename "$work"/base/python*.AppImage | sed 's/^python\([0-9.]*\)-.*/\1/')" \
    "AppImage runtime | $(sed -n "s#^RUNTIME_URL_$arch=.*/download/\([^/]*\)/.*#\1#p" "$here/pins.sh")"; do
    grep -qF "| $version_of |" "$licenses/THIRD-PARTY.md" \
        || { echo "licenses/THIRD-PARTY.md does not say: $version_of" >&2; exit 1; }
done

# Compiled once here: the AppImage can only be read, so Python would compile everything again at every start. The files say that
# they are not to be compared with the source, whose dates change when the AppImage is built.
find "$appdir" -name __pycache__ -type d -prune -exec rm -rf {} +
"$(find "$appdir/opt" -path '*/bin/python3.*' -type f | head -n 1)" -I -m compileall -q -j 0 --invalidation-mode unchecked-hash \
    -s "$appdir" "$appdir/noctalia-editor" "$stdlib" >/dev/null || { echo "Compiling failed" >&2; exit 1; }

chmod -R a+rX "$appdir"
# The verified appimagetool, extracted so packaging needs no FUSE.
(cd "$work" && ./appimagetool.AppImage --appimage-extract >/dev/null && mv squashfs-root appimagetool)
appimagetool="$work/appimagetool/AppRun"

mkdir -p "$dist"
output="$dist/Noctalia-Editor-$version-$arch.AppImage"
# zstd 22 costs no start time; block size does (FUSE decompresses whole blocks
# on every launch). 256K blocks measured best for this kind of app.
ARCH="$arch" "$appimagetool" --no-appstream --runtime-file "$work/runtime" --comp zstd \
    --mksquashfs-opt -Xcompression-level --mksquashfs-opt 22 \
    --mksquashfs-opt -b --mksquashfs-opt 256K "$appdir" "$output"
chmod +x "$output"
# Only the new one stays. Older ones are on the release pages.
find "$dist" -maxdepth 1 -type f -name "Noctalia-Editor-*-$arch.AppImage" ! -name "$(basename "$output")" -print -delete | sed 's/^/Removed /'
echo "Built $output"
