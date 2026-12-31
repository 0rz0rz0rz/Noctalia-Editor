# Replace one file as root: sh -c <this text> noctalia-editor <file> <old SHA-256 or "missing"> <new SHA-256> <new size>
# The new content comes from stdin. save.py starts it with pkexec, which asks for the password.
set -eu
PATH=/usr/bin:/bin:/usr/sbin:/sbin
export PATH LC_ALL=C
file=$1 old=$2 new=$3 size=$4
folder=$(dirname -- "$file")
case $file in /*) ;; *) echo "not a full path" >&2; exit 11 ;; esac

sum() { sha256sum < "$1" | cut -d' ' -f1; }
unchanged() {
    [ ! -L "$file" ] || { echo "the file is a link now" >&2; exit 10; }
    if [ -e "$file" ]; then
        [ -f "$file" ] || { echo "not a regular file" >&2; exit 11; }
        [ "$(sum "$file")" = "$old" ] || exit 10
    else
        [ "$old" = missing ] || exit 10
    fi
}

# In a folder that everybody may write to, somebody could exchange files while this runs.
[ -z "$(find "$folder" -maxdepth 0 -perm -0002)" ] || { echo "everybody may write to this folder" >&2; exit 11; }
if [ -e "$file" ] && [ "$(stat -c %h -- "$file")" != 1 ]; then echo "the file has several hard links" >&2; exit 11; fi
unchanged

temporary=
trap '[ -z "$temporary" ] || rm -f -- "$temporary"' EXIT
trap 'exit 12' HUP INT TERM
# What a killed run left here. Ten minutes: another one may be running.
find "$folder" -maxdepth 1 -type f -user 0 -name '.noctalia-editor.????????.tmp' -mmin +10 -delete
temporary=$(mktemp -- "$folder/.noctalia-editor.XXXXXXXX.tmp")
cat > "$temporary"
# The app may have been closed in the middle of sending.
[ "$(stat -c %s -- "$temporary")" = "$size" ] && [ "$(sum "$temporary")" = "$new" ] || { echo "the text did not arrive completely" >&2; exit 13; }
if [ -e "$file" ]; then
    cp --attributes-only --preserve=all -- "$file" "$temporary"  # owner, permissions, ACLs, attributes
    touch -- "$temporary"
else
    chmod 644 -- "$temporary"
fi
sync -- "$temporary"
unchanged
mv -T -- "$temporary" "$file"
temporary=
sync -- "$folder"
