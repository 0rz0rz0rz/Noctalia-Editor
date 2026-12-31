# shellcheck shell=sh
# Run only the bundled interpreter and packages: ignore host PYTHON* variables that could shadow them.
unset PYTHONPATH PYTHONHOME PYTHONSTARTUP PYTHONUSERBASE
export PYTHONNOUSERSITE=1
# The interpreter itself, not the script in usr/bin: that one makes Python believe its name is the AppImage's, and the editor
# starts its worker processes by that name.
python="{{ python-executable }}"
python="${python##*/}"
exec "$APPDIR/opt/$python/bin/$python" -s "$APPDIR/noctalia-editor/main.py" "$@"
