#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Assemble a single arm64-only AnyKernel3 flashable ZIP containing all 5 matched
# kernel partitions, the out-of-tree KernelSU-Next LKM module, and 8 strictly
# ELF64 little-endian AArch64 utilities (zero legacy 32-bit ARM binaries).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ANYKERNEL_IN="$SCRIPT_DIR/anykernel.sh.in"
TOOLS_ENV="$SCRIPT_DIR/tools.env"

if [ ! -f "$TOOLS_ENV" ]; then
  echo "ERROR: Missing pinned tool manifest at $TOOLS_ENV" >&2
  exit 1
fi
# shellcheck source=packaging/tools.env
source "$TOOLS_ENV"

DEVICE=""
DIST_DIR=""
OUT_DIR=""
CACHE_DIR="/tmp/pkg_cache"
KVER=""
KMI=""
KSU_KO=""
VENDOR_DLKM_IMG=""
SYSTEM_DLKM_IMG=""
BRANCH="17-qpr2"
RELEASE_ID=""
ZIP_NAME=""

REQUIRED_IMAGES=(
  Image.lz4
  dtbo.img
  vendor_kernel_boot.img
  vendor_dlkm.img
  system_dlkm.img
)

usage() {
  cat >&2 <<EOF
Usage: $(basename "$0") --device <shusky|caimito> --dist-dir <dir> --out-dir <dir> --kver <6.1.x> --release-id <id> --ksu-ko <path> [options]

Options:
  --device <target>      Target kernel device group: shusky or caimito
  --dist-dir <dir>       Kleaf dist directory containing all 5 required images
  --out-dir <dir>        Output directory for the AK3 ZIP and .zip.sha256
  --cache-dir <dir>      Download cache directory (default: /tmp/pkg_cache)
  --kver <version>       Kernel version string (e.g. 6.1.196)
  --kmi <kmi>            Android KMI string for ksud boot-patch (default: android14-<major.minor>)
  --branch <branch>      Source branch name for archive naming (default: 17-qpr2)
  --release-id <id>      Release identifier suffix (e.g. 20261226 or 20261226-b12)
  --zip-name <name.zip>  Optional explicit lowercase output ZIP filename
  --ksu-ko <path>        Path to matched standalone KernelSU-Next kernelsu.ko
  --vendor-dlkm <path>   Override vendor_dlkm.img source path (e.g. vendor_dlkm.flatten.img)
  --system-dlkm <path>   Override system_dlkm.img source path (e.g. system_dlkm.flatten.ext4.img)
  -h, --help             Show this help message
EOF
  exit 2
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --device)      DEVICE="${2:-}"; shift 2 ;;
    --dist-dir)    DIST_DIR="${2:-}"; shift 2 ;;
    --out-dir)     OUT_DIR="${2:-}"; shift 2 ;;
    --cache-dir)   CACHE_DIR="${2:-}"; shift 2 ;;
    --kver)        KVER="${2:-}"; shift 2 ;;
    --kmi)         KMI="${2:-}"; shift 2 ;;
    --branch)      BRANCH="${2:-}"; shift 2 ;;
    --release-id)  RELEASE_ID="${2:-}"; shift 2 ;;
    --zip-name)    ZIP_NAME="${2:-}"; shift 2 ;;
    --ksu-ko)      KSU_KO="${2:-}"; shift 2 ;;
    --vendor-dlkm) VENDOR_DLKM_IMG="${2:-}"; shift 2 ;;
    --system-dlkm) SYSTEM_DLKM_IMG="${2:-}"; shift 2 ;;
    -h|--help)     usage ;;
    *) echo "ERROR: Unknown argument: $1" >&2; usage ;;
  esac
done

[ -n "$DEVICE" ] && [ -n "$DIST_DIR" ] && [ -n "$OUT_DIR" ] && [ -n "$KVER" ] && [ -n "$RELEASE_ID" ] && [ -n "$KSU_KO" ] || usage

case "$DEVICE" in
  shusky)
    DEVICE_LABEL="Pixel 8 / Pixel 8 Pro (zuma)"
    DEVICE_PROPERTIES=$'device.name1=husky\ndevice.name2=shiba\ndevice.name3=shusky'
    HW_CASE="husky|shiba|shusky|zuma"
    ;;
  caimito)
    DEVICE_LABEL="Pixel 9 / Pixel 9 Pro / Pixel 9 Pro XL (zumapro)"
    DEVICE_PROPERTIES=$'device.name1=komodo\ndevice.name2=caiman\ndevice.name3=tokay\ndevice.name4=caimito'
    HW_CASE="komodo|caiman|tokay|caimito|zumapro"
    ;;
  *)
    echo "ERROR: Unsupported --device '$DEVICE' (expected shusky or caimito)" >&2
    exit 2
    ;;
esac

if [[ ! "$KVER" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  echo "ERROR: Invalid --kver '$KVER' (expected X.Y.Z)" >&2
  exit 2
fi
KMAJOR="${KVER%.*}"
if [ -z "$KMI" ]; then
  KMI="android14-${KMAJOR}"
fi
if [[ ! "$BRANCH" =~ ^[a-z0-9][a-z0-9._-]{0,31}$ ]]; then
  echo "ERROR: Invalid --branch '$BRANCH'" >&2
  exit 2
fi
if [[ ! "$RELEASE_ID" =~ ^[a-z0-9][a-z0-9._-]{0,31}$ ]]; then
  echo "ERROR: Invalid --release-id '$RELEASE_ID'" >&2
  exit 2
fi
if [ -z "$ZIP_NAME" ]; then
  ZIP_NAME="arise-pixel-kernel-${DEVICE}-${BRANCH}-${KVER}-${RELEASE_ID}.zip"
fi
if [[ ! "$ZIP_NAME" =~ ^[a-z0-9][a-z0-9._-]+\.zip$ ]]; then
  echo "ERROR: Invalid --zip-name '$ZIP_NAME' (must be lowercase and end with .zip)" >&2
  exit 2
fi

if [ ! -f "$ANYKERNEL_IN" ]; then
  echo "ERROR: Missing template at $ANYKERNEL_IN" >&2
  exit 1
fi
if [ ! -d "$DIST_DIR" ]; then
  echo "ERROR: dist directory not found: $DIST_DIR" >&2
  exit 1
fi
if [ -z "$VENDOR_DLKM_IMG" ]; then
  VENDOR_DLKM_IMG="$DIST_DIR/vendor_dlkm.img"
fi
if [ -z "$SYSTEM_DLKM_IMG" ]; then
  SYSTEM_DLKM_IMG="$DIST_DIR/system_dlkm.img"
fi

resolve_image_src() {
  case "$1" in
    vendor_dlkm.img) echo "$VENDOR_DLKM_IMG" ;;
    system_dlkm.img) echo "$SYSTEM_DLKM_IMG" ;;
    *) echo "$DIST_DIR/$1" ;;
  esac
}

for img in "${REQUIRED_IMAGES[@]}"; do
  src="$(resolve_image_src "$img")"
  if [ ! -s "$src" ]; then
    echo "ERROR: Required image missing or empty: $src (for $img)" >&2
    exit 1
  fi
done
if [ ! -s "$KSU_KO" ]; then
  echo "ERROR: Required KernelSU-Next LKM missing or empty: $KSU_KO" >&2
  exit 1
fi

verify_sha256() {
  local file="$1"
  local expected="$2"
  local label="$3"
  local actual
  if [ ! -s "$file" ]; then
    echo "ERROR: Missing or empty $label at $file" >&2
    exit 1
  fi
  actual="$(sha256sum "$file" | awk '{print $1}')"
  if [ "$actual" != "$expected" ]; then
    echo "ERROR: SHA256 mismatch for $label ($file): expected $expected, got $actual" >&2
    rm -f "$file"
    exit 1
  fi
  echo "Verified $label SHA256: $actual"
}

fetch_pinned() {
  local url="$1"
  local expected="$2"
  local dest="$3"
  local label="$4"
  mkdir -p "$(dirname "$dest")"
  if [ -f "$dest" ]; then
    local actual
    actual="$(sha256sum "$dest" | awk '{print $1}')"
    if [ "$actual" = "$expected" ]; then
      echo "Using cached $label ($actual)"
      return 0
    fi
    echo "WARN: Cached $label SHA256 mismatch; re-downloading..." >&2
    rm -f "$dest"
  fi
  curl -fsSL -o "$dest" "$url"
  verify_sha256 "$dest" "$expected" "$label"
}

mkdir -p "$CACHE_DIR" "$OUT_DIR"

AK3_TAR="$CACHE_DIR/ak3-${AK3_COMMIT:0:12}.tar.gz"
MAGISK_APK="$CACHE_DIR/Magisk-${MAGISK_VERSION}.apk"
KSUD_BIN="$CACHE_DIR/ksud-aarch64-unknown-linux-musl-${KSUD_VERSION}"
HTTOOLS_BIN="$CACHE_DIR/httools_static-arm64"
LPTOOLS_BIN="$CACHE_DIR/lptools_static-arm64"
FEC_BIN="$CACHE_DIR/fec_static-arm64"
SNAPSHOTUPDATER_BIN="$CACHE_DIR/snapshotupdater_static-arm64"

fetch_pinned "$AK3_URL" "$AK3_SHA256" "$AK3_TAR" "AnyKernel3 ${AK3_COMMIT:0:12}"
fetch_pinned "$MAGISK_URL" "$MAGISK_SHA256" "$MAGISK_APK" "Magisk ${MAGISK_VERSION}"
fetch_pinned "$KSUD_ARM64_URL" "$KSUD_ARM64_SHA256" "$KSUD_BIN" "ksud-aarch64-unknown-linux-musl ${KSUD_VERSION}"
fetch_pinned "$HTTOOLS_URL" "$HTTOOLS_SHA256" "$HTTOOLS_BIN" "httools_static-arm64 ${HTTOOLS_VERSION}"
fetch_pinned "$LPTOOLS_URL" "$LPTOOLS_SHA256" "$LPTOOLS_BIN" "lptools_static-arm64 ${LPTOOLS_VERSION}"
fetch_pinned "$FEC_URL" "$FEC_SHA256" "$FEC_BIN" "fec_static-arm64 ${FEC_VERSION}"
fetch_pinned "$SNAPSHOTUPDATER_URL" "$SNAPSHOTUPDATER_SHA256" "$SNAPSHOTUPDATER_BIN" "snapshotupdater_static-arm64 ${SNAPSHOTUPDATER_VERSION}"

STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT

mkdir -p "$STAGE/ak3_src" "$STAGE/ak3/tools"
tar -xzf "$AK3_TAR" --strip-components=1 -C "$STAGE/ak3_src"

# Copy only architecture-independent AnyKernel3 files (never copy upstream 32-bit ARM binaries).
cp -a "$STAGE/ak3_src/META-INF" "$STAGE/ak3/META-INF"
cp -a "$STAGE/ak3_src/LICENSE" "$STAGE/ak3/LICENSE"
cp -a "$STAGE/ak3_src/tools/ak3-core.sh" "$STAGE/ak3/tools/ak3-core.sh"
chmod 755 "$STAGE/ak3/META-INF/com/google/android/update-binary" "$STAGE/ak3/tools/ak3-core.sh"

# Install strictly 64-bit arm64 binaries into tools/.
unzip -p "$MAGISK_APK" "lib/arm64-v8a/libmagiskboot.so" > "$STAGE/ak3/tools/magiskboot"
unzip -p "$MAGISK_APK" "lib/arm64-v8a/libbusybox.so" > "$STAGE/ak3/tools/busybox"
unzip -p "$MAGISK_APK" "lib/arm64-v8a/libmagiskpolicy.so" > "$STAGE/ak3/tools/magiskpolicy"
cp -f "$KSUD_BIN" "$STAGE/ak3/tools/ksud"
cp -f "$HTTOOLS_BIN" "$STAGE/ak3/tools/httools_static"
cp -f "$LPTOOLS_BIN" "$STAGE/ak3/tools/lptools_static"
cp -f "$FEC_BIN" "$STAGE/ak3/tools/fec"
cp -f "$SNAPSHOTUPDATER_BIN" "$STAGE/ak3/tools/snapshotupdater_static"
chmod 755 \
  "$STAGE/ak3/tools/magiskboot" \
  "$STAGE/ak3/tools/busybox" \
  "$STAGE/ak3/tools/magiskpolicy" \
  "$STAGE/ak3/tools/ksud" \
  "$STAGE/ak3/tools/httools_static" \
  "$STAGE/ak3/tools/lptools_static" \
  "$STAGE/ak3/tools/fec" \
  "$STAGE/ak3/tools/snapshotupdater_static"

# Enforce ELF 64-bit little-endian AArch64 on EVERY binary in tools/.
python3 - "$STAGE/ak3/tools" <<'PY'
import os, struct, sys

tools_dir = sys.argv[1]
binaries = []
for name in sorted(os.listdir(tools_dir)):
    if name == "ak3-core.sh":
        continue
    path = os.path.join(tools_dir, name)
    if not os.path.isfile(path):
        continue
    with open(path, "rb") as f:
        hdr = f.read(20)
    if len(hdr) < 20 or hdr[:4] != b"\x7fELF":
        raise SystemExit(f"ERROR: {name} is not an ELF binary")
    ei_class, ei_data = hdr[4], hdr[5]
    e_machine = struct.unpack("<H", hdr[18:20])[0]
    if ei_class != 2 or ei_data != 1 or e_machine != 183:
        raise SystemExit(
            f"ERROR: {name} is not ELF64 little-endian AArch64 "
            f"(class={ei_class}, data={ei_data}, e_machine={e_machine})"
        )
    binaries.append(name)

expected = [
    "busybox",
    "fec",
    "httools_static",
    "ksud",
    "lptools_static",
    "magiskboot",
    "magiskpolicy",
    "snapshotupdater_static",
]
if binaries != expected:
    raise SystemExit(f"ERROR: Unexpected tools/ binaries: {binaries} != {expected}")
print(f"OK: Verified {len(binaries)} ELF64 AArch64 binaries in tools/: {', '.join(binaries)}")
PY

# Copy all 5 required full-kernel images + matched kernelsu.ko and record IMAGES.sha256.
for img in "${REQUIRED_IMAGES[@]}"; do
  src="$(resolve_image_src "$img")"
  cp -L "$src" "$STAGE/ak3/$img"
done
cp -L "$KSU_KO" "$STAGE/ak3/kernelsu.ko"
(cd "$STAGE/ak3" && sha256sum "${REQUIRED_IMAGES[@]}" kernelsu.ko > IMAGES.sha256 && sha256sum -c IMAGES.sha256)

# Render per-device anykernel.sh.
FULL_RELEASE_ID="${BRANCH}-${RELEASE_ID}"
python3 - "$ANYKERNEL_IN" "$STAGE/ak3/anykernel.sh" "$DEVICE" "$DEVICE_LABEL" "$DEVICE_PROPERTIES" "$HW_CASE" "$KVER" "$KMAJOR" "$KMI" "$FULL_RELEASE_ID" <<'PY'
import re, sys

tmpl_path, out_path, device, label, props, hw_case, kver, kmajor, kmi, release_id = sys.argv[1:]
with open(tmpl_path, "r", encoding="utf-8") as f:
    txt = f.read()

replacements = {
    "@DEVICE_TARGET@": device,
    "@DEVICE_LABEL@": label,
    "@DEVICE_PROPERTIES@": props,
    "@HW_CASE@": hw_case,
    "@KVER@": kver,
    "@KMAJOR@": kmajor,
    "@KMI_VERSION@": kmi,
    "@RELEASE_ID@": release_id,
}
for token, val in replacements.items():
    if token not in txt:
        raise SystemExit(f"ERROR: Missing placeholder {token} in {tmpl_path}")
    txt = txt.replace(token, val)

leftover = re.findall(r"@[A-Z0-9_]+@", txt)
if leftover:
    raise SystemExit(f"ERROR: Unreplaced placeholder(s) {leftover} in {out_path}")

with open(out_path, "w", encoding="utf-8") as f:
    f.write(txt)
PY

chmod 755 "$STAGE/ak3/anykernel.sh"
bash -n "$STAGE/ak3/anykernel.sh"

OUT_ZIP="$(cd "$OUT_DIR" && pwd)/${ZIP_NAME}"
rm -f "$OUT_ZIP" "$OUT_ZIP.sha256"

if command -v zip >/dev/null 2>&1; then
  (cd "$STAGE/ak3" && zip -r9 "$OUT_ZIP" .)
else
  python3 - "$STAGE/ak3" "$OUT_ZIP" <<'PY'
import os, sys, zipfile
src, dst = sys.argv[1], sys.argv[2]
with zipfile.ZipFile(dst, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
    for root, dirs, files in os.walk(src):
        dirs.sort()
        files.sort()
        for f in files:
            full = os.path.join(root, f)
            rel = os.path.relpath(full, src)
            zf.write(full, rel)
PY
fi

(cd "$OUT_DIR" && sha256sum "$(basename "$OUT_ZIP")" > "$(basename "$OUT_ZIP").sha256" && sha256sum -c "$(basename "$OUT_ZIP").sha256")
echo "Created $OUT_ZIP"
ls -lh "$OUT_ZIP" "$OUT_ZIP.sha256"
