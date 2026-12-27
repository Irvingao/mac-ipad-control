#!/bin/sh
set -eu
umask 077
cd "$(dirname "$0")/.."
dest=src/ipad_control/pixels.dylib
temp="$(mktemp "$dest.XXXXXXXX")"
trap 'rm -f "$temp"' EXIT
/usr/bin/clang -O3 -dynamiclib -Wall -Wextra -Werror -framework ImageIO -framework CoreFoundation -framework CoreGraphics -Wl,-install_name,@loader_path/pixels.dylib native/pixels.c -o "$temp"
/usr/bin/codesign --force --sign - --timestamp=none --identifier local.codex.ipadcontrol.usb-pixels "$temp"
/usr/bin/codesign --verify --strict "$temp"
mv -f "$temp" "$dest"
