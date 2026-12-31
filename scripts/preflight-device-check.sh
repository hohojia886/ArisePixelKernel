#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Read-only Android 17 device pre-flight inspection for ArisePixelKernel.
# This script NEVER writes to any block device or partition.
# Note for Windows MSYS2 / Git Bash: prefix with MSYS_NO_PATHCONV=1 so Unix device
# paths (e.g. /data/local/tmp) are not rewritten into Windows paths.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TOOLS_ENV="$SCRIPT_DIR/../packaging/tools.env"

if [ ! -f "$TOOLS_ENV" ]; then
  echo "ERROR: Missing pinned tool manifest at $TOOLS_ENV" >&2
  exit 1
fi
# shellcheck source=packaging/tools.env
source "$TOOLS_ENV"

WITH_TOOLS=0
CACHE_DIR="/tmp/apk_preflight_cache"
ADB_SERIAL=""

usage() {
  cat <<EOF
Usage: $(basename "$0") [--with-tools] [--cache-dir <dir>] [--serial <adb-serial>]

Runs STRICTLY READ-ONLY checks on a connected Pixel 8 / 8 Pro / 9 / 9 Pro / 9 Pro XL
device via adb to inspect Android 17 fstab entries, dm-verity / vbmeta layout,
and logical partition sizes before flashing a full-kernel AnyKernel3 ZIP.

Options:
  --with-tools         Download (SHA256-verified) httools_static-arm64 and
                       lptools_static-arm64, push them temporarily to
                       /data/local/tmp/.apk-preflight/, run read-only queries
                       via su (if available), and delete them on exit.
  --cache-dir <dir>    Cache directory for --with-tools (default: $CACHE_DIR).
  --serial <serial>    Target specific ADB device serial.
  -h, --help           Show this help message.
EOF
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --with-tools) WITH_TOOLS=1; shift ;;
    --cache-dir) CACHE_DIR="$2"; shift 2 ;;
    --serial) ADB_SERIAL="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "ERROR: Unknown argument: $1" >&2; usage >&2; exit 2 ;;
  esac
done

ADB=(adb)
if [ -n "$ADB_SERIAL" ]; then
  ADB=(adb -s "$ADB_SERIAL")
fi

if ! command -v adb >/dev/null 2>&1; then
  echo "ERROR: adb not found in PATH." >&2
  exit 1
fi

DEVICE_TMP="/data/local/tmp/.apk-preflight"
cleanup() {
  if [ "$WITH_TOOLS" -eq 1 ]; then
    "${ADB[@]}" shell "rm -rf '$DEVICE_TMP'" >/dev/null 2>&1 || true
  fi
}
trap cleanup EXIT

verify_or_fetch() {
  local url="$1"
  local expected_sha="$2"
  local dest="$3"
  if [ -f "$dest" ]; then
    local cur_sha
    cur_sha="$(sha256sum "$dest" | awk '{print $1}')"
    if [ "$cur_sha" = "$expected_sha" ]; then
      return 0
    fi
    rm -f "$dest"
  fi
  mkdir -p "$(dirname "$dest")"
  curl -fsSL -o "$dest" "$url"
  local got_sha
  got_sha="$(sha256sum "$dest" | awk '{print $1}')"
  if [ "$got_sha" != "$expected_sha" ]; then
    rm -f "$dest"
    echo "ERROR: SHA256 mismatch for $url (expected $expected_sha, got $got_sha)" >&2
    exit 1
  fi
}

echo "=== ArisePixelKernel Read-Only Pre-Flight Check ==="
"${ADB[@]}" get-state >/dev/null

"${ADB[@]}" shell '
echo "--- Device & Build ---"
for prop in \
  ro.product.device \
  ro.product.name \
  ro.boot.hardware \
  ro.build.fingerprint \
  ro.build.version.release \
  ro.build.version.security_patch \
  ro.boot.slot_suffix \
  ro.boot.verifiedbootstate \
  ro.boot.vbmeta.device_state; do
  printf "%s=%s\n" "$prop" "$(getprop "$prop" 2>/dev/null)"
done
printf "uname_r=%s\n" "$(uname -r)"
printf "uname_m=%s\n" "$(uname -m)"

echo ""
echo "--- fstab entries (system_dlkm / vendor_dlkm / vbmeta) ---"
grep -rnE "system_dlkm|vendor_dlkm|vbmeta" /vendor/etc/fstab.* /system/etc/fstab.* 2>/dev/null || echo "(none readable without root)"

echo ""
echo "--- Block devices (vbmeta* & *dlkm*) ---"
ls -l /dev/block/by-name/*vbmeta* /dev/block/by-name/boot* /dev/block/by-name/dtbo* /dev/block/by-name/vendor_kernel_boot* /dev/block/mapper/*dlkm* 2>/dev/null || echo "(listing restricted)"

echo ""
echo "--- /proc/mounts (dlkm) ---"
grep -E "system_dlkm|vendor_dlkm" /proc/mounts 2>/dev/null || echo "(not shown)"
'

HAS_ROOT=0
if "${ADB[@]}" shell 'su -c id' >/dev/null 2>&1; then
  HAS_ROOT=1
  echo ""
  echo "--- Partition sizes (read-only via su) ---"
  "${ADB[@]}" shell 'su -c '\''
    SLOT="$(getprop ro.boot.slot_suffix)"
    for part in boot init_boot dtbo vendor_kernel_boot vbmeta vbmeta_system vbmeta_vendor; do
      p="/dev/block/by-name/${part}${SLOT}"
      [ -e "$p" ] && printf "%-26s %s bytes\n" "$part$SLOT" "$(blockdev --getsize64 "$p" 2>/dev/null)"
    done
    for part in system_dlkm vendor_dlkm; do
      for p in "/dev/block/mapper/${part}${SLOT}" "/dev/block/mapper/${part}-verity"; do
        [ -e "$p" ] && printf "%-26s %s bytes\n" "$(basename "$p")" "$(blockdev --getsize64 "$p" 2>/dev/null)"
      done
    done
  '\'''
else
  echo ""
  echo "INFO: No su root shell detected; skipping root-only partition size and httools/lptools queries."
fi

if [ "$WITH_TOOLS" -eq 1 ]; then
  if [ "$HAS_ROOT" -ne 1 ]; then
    echo "WARN: --with-tools requested, but su root shell is unavailable. Skipping tool probe." >&2
    exit 0
  fi
  echo ""
  echo "--- httools_static & lptools_static read-only probe ---"
  HT_BIN="$CACHE_DIR/httools_static-arm64"
  LP_BIN="$CACHE_DIR/lptools_static-arm64"
  verify_or_fetch "$HTTOOLS_URL" "$HTTOOLS_SHA256" "$HT_BIN"
  verify_or_fetch "$LPTOOLS_URL" "$LPTOOLS_SHA256" "$LP_BIN"

  "${ADB[@]}" shell "rm -rf '$DEVICE_TMP' && mkdir -p '$DEVICE_TMP'"
  "${ADB[@]}" push "$HT_BIN" "$DEVICE_TMP/httools_static" >/dev/null
  "${ADB[@]}" push "$LP_BIN" "$DEVICE_TMP/lptools_static" >/dev/null
  "${ADB[@]}" shell "chmod 755 '$DEVICE_TMP/httools_static' '$DEVICE_TMP/lptools_static'"

  "${ADB[@]}" shell "su -c '
    HT=$DEVICE_TMP/httools_static
    LP=$DEVICE_TMP/lptools_static
    echo \"httools_version=\$(\$HT --version 2>&1)\"
    echo \"disable_flags=\$(\$HT disable-flags 2>&1)\"
    for p in vendor_dlkm system_dlkm; do
      echo \"avb[\$p]=\$(\$HT avb \$p 2>&1)\"
      echo \"dump[\$p]=\$(\$HT dump \$p 2>&1)\"
    done
    echo \"lptools_free=\$(\$LP free 2>&1)\"
  '"
else
  echo ""
  echo "TIP: Re-run with --with-tools on a rooted device to run read-only httools_static"
  echo "     and lptools_static queries (disable-flags, avb, dump, super free space)."
fi

echo ""
echo "=== Pre-flight complete (read-only; no partitions modified) ==="
