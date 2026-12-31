#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Verify ArisePixelKernel full-kernel build outputs and arm64 AnyKernel3 ZIP."""

import argparse
import glob
import gzip
import hashlib
import os
import posixpath
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import zipfile


DEVICE_CODENAMES = {
    "shusky": ["husky", "shiba", "shusky"],
    "caimito": ["komodo", "caiman", "tokay", "caimito"],
}

REQUIRED_IMAGES = [
    "Image.lz4",
    "dtbo.img",
    "vendor_kernel_boot.img",
    "vendor_dlkm.img",
    "system_dlkm.img",
]

REQUIRED_ZIP_SHA_FILES = REQUIRED_IMAGES + ["kernelsu.ko"]

REQUIRED_ARM64_TOOLS = [
    "busybox",
    "fec",
    "httools_static",
    "ksud",
    "lptools_static",
    "magiskboot",
    "magiskpolicy",
    "snapshotupdater_static",
]

# Full-kernel required .config lines verified on both common and device configs.
# CONFIG_VMAP_STACK=y is enforced because DMA/crypto stack buffers crash on Pixel.
REQUIRED_CONFIG = [
    "CONFIG_MODVERSIONS=y",
    "CONFIG_MODULE_SIG=y",
    "CONFIG_MODULE_SIG_PROTECT=y",
    "CONFIG_KPROBES=y",
    "CONFIG_KALLSYMS_ALL=y",
    "CONFIG_INIT_ON_ALLOC_DEFAULT_ON=y",
    "CONFIG_POSIX_MQUEUE=y",
    "CONFIG_VMAP_STACK=y",
    "CONFIG_NET_SCH_FQ=y",
    "CONFIG_NET_SCH_DEFAULT=y",
    "CONFIG_DEFAULT_FQ=y",
    'CONFIG_DEFAULT_NET_SCH="fq"',
    "CONFIG_TCP_CONG_CUBIC=y",
    "CONFIG_TCP_CONG_WESTWOOD=y",
    "CONFIG_TCP_CONG_BBR=y",
    "CONFIG_TCP_CONG_BBR3=y",
    "CONFIG_DEFAULT_BBR3=y",
    "# CONFIG_DEFAULT_CUBIC is not set",
    'CONFIG_DEFAULT_TCP_CONG="bbr3"',
    "CONFIG_IP_NF_TARGET_TTL=y",
    "CONFIG_IP6_NF_MATCH_HL=y",
    "CONFIG_IP6_NF_TARGET_HL=y",
    "CONFIG_NETFILTER_XT_TARGET_HL=y",
    "CONFIG_NETFILTER_XT_MATCH_HL=y",
    "CONFIG_NTFS3_FS=y",
    "CONFIG_NTFS3_LZX_XPRESS=y",
    "CONFIG_CIFS=y",
    "CONFIG_CRYPTO_CCM=y",
    "CONFIG_CRYPTO_CMAC=y",
    "CONFIG_CRYPTO_MD5=y",
    "CONFIG_WQ_POWER_EFFICIENT_DEFAULT=y",
    "CONFIG_KFENCE_DEFERRABLE=y",
    "# CONFIG_ARM64_BTI_KERNEL is not set",
    "CONFIG_UNWIND_PATCH_PAC_INTO_SCS=y",
    "CONFIG_HIBERNATION=y",
    "CONFIG_BINFMT_MISC=y",
    "CONFIG_RCU_LAZY=y",
    "# CONFIG_RCU_LAZY_DEFAULT_OFF is not set",
    "# CONFIG_SCHEDSTATS is not set",
    "CONFIG_CC_OPTIMIZE_FOR_PERFORMANCE=y",
    "CONFIG_FTRACE=y",
    "CONFIG_BPF_SYSCALL=y",
]

# Disallowed .config lines (keep KernelSU-Next out-of-tree only and avoid GrapheneOS
# strict-locking options that break Stock Android or module loading).
BANNED_EXACT_CONFIG = [
    "CONFIG_MODULE_SIG_FORCE=y",
    "CONFIG_SECURITY_LOCKDOWN_LSM=y",
    "CONFIG_RANDSTRUCT_FULL=y",
    "CONFIG_INIT_ON_FREE_DEFAULT_ON=y",
    "CONFIG_DEBUG_SG=y",
    "CONFIG_DEBUG_CREDENTIALS=y",
    "CONFIG_RESET_ATTACK_MITIGATION=y",
    "CONFIG_EFI_DISABLE_PCI_DMA=y",
    "CONFIG_ARM64_BTI_KERNEL=y",
    "CONFIG_NET_SCH_CAKE=y",
    "CONFIG_NET_SCH_CAKE=m",
    "CONFIG_KSU=y",
    "CONFIG_KSU=m",
    "CONFIG_RCU_LAZY_DEFAULT_OFF=y",
    "CONFIG_SCHEDSTATS=y",
    "CONFIG_CC_OPTIMIZE_FOR_PERFORMANCE_O3=y",
]

TRIMMED_TEST_MODULES = {
    "shusky": [
        "exynos-debug-test.ko",
        "acpm_mbox_test.ko",
    ],
    "caimito": [
        "exynos-debug-test.ko",
        "acpm_mbox_test.ko",
        "gs-panel-common-test.ko",
        "panel-gs-tk4c-test.ko",
    ],
}

RECOVERY_REQUIRED_VENDOR_MODULES = {
    "shusky": [
        "stmvl53l1.ko",
        "lwis.ko",
        "cl_dsp-core.ko",
        "cs40l26-core.ko",
        "cs40l26-i2c.ko",
        "goodixfp.ko",
        "heatmap.ko",
        "goog_touch_interface.ko",
        "sec_touch.ko",
        "ftm5.ko",
        "goodix_brl_touch.ko",
        "fps_touch_handler.ko",
    ],
    "caimito": [
        "stmvl53l1.ko",
        "lwis.ko",
        "cl_dsp-core.ko",
        "cs40l26-core.ko",
        "cs40l26-i2c.ko",
        "goodixfp.ko",
        "qbt_handler.ko",
        "heatmap.ko",
        "goog_touch_interface.ko",
        "sec_touch.ko",
        "syna_touch.ko",
        "fps_touch_handler.ko",
    ],
}

RECOVERY_REQUIRED_INSMOD_CFG = {
    "shusky": "init.insmod.husky.cfg",
    "caimito": "init.insmod.komodo.cfg",
}

BANNED_CONFIG_PATTERNS = [
    re.compile(r"KERNELSU", re.IGNORECASE),
    re.compile(r"SUSFS", re.IGNORECASE),
    re.compile(r"SCHED_BORE", re.IGNORECASE),
]

SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
EXT4_SUPER_MAGIC = 0xEF53
EROFS_SUPER_MAGIC = 0xE0F5E1E2
BOOT_MAGIC = b"ANDROID!"
BOOT_HEADER_V4_SIZE = 1584
PAGE_SIZE = 4096


def fail(msg: str) -> None:
    if os.environ.get("GITHUB_ACTIONS") == "true":
        escaped = msg.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        print(f"::error::{escaped}", flush=True)
    print(f"FAIL: {msg}", file=sys.stderr)
    raise SystemExit(1)


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_sha256_map(path: str) -> dict[str, str]:
    if not os.path.isfile(path):
        fail(f"Missing checksum file: {path}")
    mapping: dict[str, str] = {}
    with open(path, "r", encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if not line:
                continue
            parts = line.split(None, 1)
            if len(parts) != 2:
                fail(f"Malformed checksum line in {path}: {line!r}")
            digest = parts[0].lower()
            name = parts[1].lstrip("*")
            if not SHA256_HEX_RE.match(digest):
                fail(f"Invalid SHA256 digest format in {path}: {parts[0]!r}")
            if name in mapping:
                fail(f"Duplicate filename in {path}: {name}")
            mapping[name] = digest
    if not mapping:
        fail(f"Empty checksum file: {path}")
    return mapping


def parse_single_sha256_file(path: str, expected_name: str) -> str:
    mapping = parse_sha256_map(path)
    if len(mapping) != 1 or expected_name not in mapping:
        fail(f"Checksum file {path} must contain exactly {expected_name!r}, found {list(mapping.keys())}")
    return mapping[expected_name]


def verify_elf64_aarch64(path: str, label: str) -> None:
    with open(path, "rb") as f:
        hdr = f.read(20)
    if len(hdr) < 20 or hdr[:4] != b"\x7fELF":
        fail(f"{label} is not an ELF binary")
    ei_class, ei_data = hdr[4], hdr[5]
    e_machine = struct.unpack("<H", hdr[18:20])[0]
    if ei_class != 2 or ei_data != 1 or e_machine != 183:
        fail(
            f"{label} must be ELF64 little-endian AArch64 "
            f"(got class={ei_class}, data={ei_data}, e_machine={e_machine})"
        )


def verify_dlkm_fs_magic(path: str, label: str) -> str:
    size = os.path.getsize(path)
    if size < 2048:
        fail(f"{label} is too small ({size} bytes) to hold ext4/EROFS superblock")
    with open(path, "rb") as f:
        f.seek(1024)
        erofs_magic = struct.unpack("<I", f.read(4))[0]
        f.seek(1080)
        ext4_magic = struct.unpack("<H", f.read(2))[0]
    if ext4_magic == EXT4_SUPER_MAGIC:
        return "ext4"
    if erofs_magic == EROFS_SUPER_MAGIC:
        return "erofs"
    fail(f"{label} has unrecognized filesystem magic (ext4=0x{ext4_magic:04x}, erofs=0x{erofs_magic:08x})")
    return ""


def find_config_paths(kernel_tree: str, device: str, dist_dir: str | None) -> list[str]:
    dev_cfg = os.path.join(kernel_tree, f"bazel-bin/private/devices/google/{device}/{device}/kernel_config/out_dir/.config")
    common_cfg = os.path.join(kernel_tree, "bazel-bin/common/ack/kernel_aarch64_config/out_dir/.config")
    both = [p for p in (common_cfg, dev_cfg) if os.path.isfile(p)]
    if both:
        return both

    candidates = [
        os.path.join(kernel_tree, "bazel-bin/common/kernel_aarch64_config/out_dir/.config"),
        os.path.join(kernel_tree, f"out/{device}/dist/.config"),
    ]
    if dist_dir:
        candidates.append(os.path.join(dist_dir, ".config"))
    for cand in candidates:
        if os.path.isfile(cand):
            return [cand]

    # Fallback recursive search for GrapheneOS Kleaf cache/output layouts
    matches = []
    for root in ("bazel-bin", "out"):
        base = os.path.join(kernel_tree, root)
        if os.path.isdir(base):
            matches.extend(glob.glob(os.path.join(base, "**", ".config"), recursive=True))
    matches = [p for p in matches if os.path.isfile(p)]
    if matches:
        matches.sort(
            key=lambda p: (
                0 if ("kernel_config" in p or "kernel_aarch64_config" in p) else 1,
                p,
            )
        )
        return [matches[0]]
    return []


def verify_config(kernel_tree: str, device: str, dist_dir: str | None) -> None:
    cfg_paths = find_config_paths(kernel_tree, device, dist_dir)
    if not cfg_paths:
        fail(f"Missing generated .config in {kernel_tree} (or dist dir)")

    required = list(REQUIRED_CONFIG)
    banned_exact = list(BANNED_EXACT_CONFIG)

    for cfg_path in cfg_paths:
        with open(cfg_path, "r", encoding="utf-8") as f:
            lines = [ln.rstrip("\n") for ln in f]
        line_set = set(lines)

        missing = [req for req in required if req not in line_set]
        if missing:
            fail(f"Missing required .config options in {cfg_path}: {missing}")

        banned_exact_hits = [b for b in banned_exact if b in line_set]
        if banned_exact_hits:
            fail(f"Found disallowed exact .config entries in {cfg_path}: {banned_exact_hits}")

        banned_pat_hits = []
        for ln in lines:
            if any(pat.search(ln) for pat in BANNED_CONFIG_PATTERNS):
                banned_pat_hits.append(ln)
        if banned_pat_hits:
            fail(f"Found disallowed pattern .config entries in {cfg_path}: {banned_pat_hits[:5]}")

        print(f"OK: .config verified ({cfg_path}; {len(required)} required, 0 banned)")


def verify_release(kernel_tree: str, expected_kver: str, device: str | None = None) -> str:
    rel_candidates = []
    if device:
        rel_candidates.append(
            os.path.join(kernel_tree, f"bazel-bin/private/devices/google/{device}/{device}/kernel/kernel.release")
        )
    rel_candidates.extend([
        os.path.join(kernel_tree, "bazel-bin/common/ack/kernel_aarch64/kernel.release"),
        os.path.join(kernel_tree, "bazel-bin/common/kernel_aarch64/kernel.release"),
    ])
    rel_path = next((p for p in rel_candidates if os.path.isfile(p)), None)
    if not rel_path:
        # Fallback glob inside bazel-bin/ and out/ for GrapheneOS layout differences
        matches = []
        for root in ("bazel-bin", "out"):
            base = os.path.join(kernel_tree, root)
            if os.path.isdir(base):
                matches.extend(glob.glob(os.path.join(base, "**", "kernel.release"), recursive=True))
        matches = sorted(p for p in matches if os.path.isfile(p))
        rel_path = matches[0] if matches else None
    if not rel_path:
        fail(f"Missing kernel.release under {kernel_tree}/bazel-bin or out")

    with open(rel_path, "r", encoding="utf-8") as f:
        rel = f.read().strip()
    if "dirty" in rel:
        fail(f"kernel.release contains 'dirty': {rel}")
    if not rel.startswith(expected_kver):
        fail(f"kernel.release '{rel}' does not start with expected version '{expected_kver}'")
    print(f"OK: kernel.release = {rel} ({rel_path})")
    return rel


def _find_debugfs() -> str:
    dbg = shutil.which("debugfs") or "/usr/sbin/debugfs"
    if not os.path.isfile(dbg) or not os.access(dbg, os.X_OK):
        fail("debugfs binary not found (install e2fsprogs) — required to verify flattened DLKM images")
    return dbg


def _run_debugfs(dbg: str, img_path: str, cmd: str) -> str:
    res = subprocess.run([dbg, "-R", cmd, img_path], capture_output=True, text=True)
    if res.returncode != 0:
        fail(f"debugfs command {cmd!r} failed on {img_path} (rc={res.returncode}): {res.stderr.strip()}")
    return res.stdout


def _parse_debugfs_ls(output: str) -> tuple[list[str], list[str]]:
    dirs: list[str] = []
    files: list[str] = []
    for raw in output.splitlines():
        line = raw.strip()
        if not line or not line.startswith("/"):
            continue
        parts = line.split("/")
        if len(parts) < 7:
            continue
        mode_str, name = parts[2], parts[5]
        if name in ("", ".", "..", "lost+found"):
            continue
        try:
            mode = int(mode_str, 8)
        except ValueError:
            continue
        if stat.S_ISDIR(mode):
            dirs.append(name)
        else:
            files.append(name)
    return dirs, files


def verify_flattened_dlkm_image(img_path: str, kind: str, device: str) -> None:
    """Verify Stock-layout flat DLKM image (required by OrangeFox R12 ko-fetch depth <= 3)."""
    if kind not in ("vendor_dlkm", "system_dlkm"):
        fail(f"Unsupported DLKM kind: {kind!r}")
    fs_type = verify_dlkm_fs_magic(img_path, f"flattened {kind}")
    if fs_type != "ext4":
        fail(f"Flattened {kind} image must be ext4 for debugfs inspection (got {fs_type}): {img_path}")

    size = os.path.getsize(img_path)
    with open(img_path, "rb") as f:
        f.seek(max(0, size - 64))
        tail = f.read(64)
    if len(tail) < 64 or tail[:4] != b"AVBf":
        fail(f"Flattened {kind} image missing trailing AVB 2.0 footer (AVBf): {img_path}")

    dbg = _find_debugfs()
    mod_dirs, mod_files = _parse_debugfs_ls(_run_debugfs(dbg, img_path, "ls -p /lib/modules"))
    if mod_dirs:
        fail(
            f"Flattened {kind} image {img_path} must NOT contain subdirectories under /lib/modules "
            f"(found {sorted(mod_dirs)[:10]})"
        )
    mod_file_set = set(mod_files)
    ko_files = sorted(n for n in mod_files if n.endswith(".ko"))
    if not ko_files:
        fail(f"Flattened {kind} image {img_path} contains zero .ko files directly under /lib/modules/")

    if kind == "vendor_dlkm":
        expected_prefix = "/vendor/lib/modules/"
        required_meta = ["modules.dep", "modules.load", "modules.alias", "modules.blocklist"]
        missing_meta = [m for m in required_meta if m not in mod_file_set]
        if missing_meta:
            fail(f"Flattened {kind} image missing metadata file(s) in /lib/modules/: {missing_meta}")

        req_kos = RECOVERY_REQUIRED_VENDOR_MODULES.get(device, [])
        missing_kos = [m for m in req_kos if m not in mod_file_set]
        if missing_kos:
            fail(
                f"Flattened {kind} image for {device} missing required OrangeFox Recovery module(s) "
                f"directly in /lib/modules/: {missing_kos}"
            )

        trimmed = TRIMMED_TEST_MODULES.get(device, [])
        present_trimmed = [m for m in trimmed if m in mod_file_set]
        if present_trimmed:
            fail(f"Trimmed leaf test module(s) still present in flattened {kind} /lib/modules/: {present_trimmed}")

        _, etc_files = _parse_debugfs_ls(_run_debugfs(dbg, img_path, "ls -p /etc"))
        req_cfg = RECOVERY_REQUIRED_INSMOD_CFG[device]
        if req_cfg not in set(etc_files):
            fail(f"Flattened {kind} image missing /etc/{req_cfg} (found: {sorted(etc_files)})")
    else:
        expected_prefix = "/system/lib/modules/"
        required_meta = ["modules.dep", "modules.load", "modules.alias"]
        missing_meta = [m for m in required_meta if m not in mod_file_set]
        if missing_meta:
            fail(f"Flattened {kind} image missing metadata file(s) in /lib/modules/: {missing_meta}")

    dep_txt = _run_debugfs(dbg, img_path, "cat /lib/modules/modules.dep")
    dep_pat = re.compile(rf"^{re.escape(expected_prefix)}([^/]+\.ko)$")
    bad_dep_tokens = []
    missing_dep_targets = []
    for raw in dep_txt.splitlines():
        line = raw.strip()
        if not line:
            continue
        for tok in line.split():
            clean = tok.rstrip(":")
            m = dep_pat.match(clean)
            if not m:
                bad_dep_tokens.append(clean)
            elif m.group(1) not in mod_file_set:
                missing_dep_targets.append(clean)
    if bad_dep_tokens:
        fail(
            f"Flattened {kind} modules.dep has invalid path(s) (expected prefix {expected_prefix}): "
            f"{bad_dep_tokens[:10]}"
        )
    if missing_dep_targets:
        fail(
            f"Flattened {kind} modules.dep references missing module(s) in /lib/modules/: "
            f"{sorted(set(missing_dep_targets))[:10]}"
        )

    load_txt = _run_debugfs(dbg, img_path, "cat /lib/modules/modules.load")
    bad_load_entries = []
    missing_load_entries = []
    for raw in load_txt.splitlines():
        entry = raw.strip()
        if not entry:
            continue
        if "/" in entry or not entry.endswith(".ko"):
            bad_load_entries.append(entry)
        elif entry not in mod_file_set:
            missing_load_entries.append(entry)
    if bad_load_entries:
        fail(f"Flattened {kind} modules.load must contain flat .ko basenames only: {bad_load_entries[:10]}")
    if missing_load_entries:
        fail(f"Flattened {kind} modules.load references missing .ko file(s): {missing_load_entries[:10]}")

    print(
        f"OK: Flattened {kind} verified ({len(ko_files)} flat .ko files, 0 subdirs, "
        f"AVBf footer, valid modules.dep/modules.load"
        + (f", {len(RECOVERY_REQUIRED_VENDOR_MODULES.get(device, []))} Recovery touch/haptics .ko + /etc/{RECOVERY_REQUIRED_INSMOD_CFG[device]}" if kind == "vendor_dlkm" else "")
        + ")"
    )


def verify_dist_dir(
    dist_dir: str,
    expected_rel: str | None,
    device: str | None = None,
) -> None:
    if not os.path.isdir(dist_dir):
        fail(f"dist directory not found: {dist_dir}")

    for img in REQUIRED_IMAGES:
        path = os.path.join(dist_dir, img)
        if not os.path.isfile(path) or os.path.getsize(path) == 0:
            fail(f"Required dist image missing or empty: {path}")

    vdlkm_path = os.path.join(dist_dir, "vendor_dlkm.img")
    vdlkm_fs = verify_dlkm_fs_magic(vdlkm_path, "vendor_dlkm.img")
    sdlkm_fs = verify_dlkm_fs_magic(os.path.join(dist_dir, "system_dlkm.img"), "system_dlkm.img")
    print(f"OK: dist images verified (vendor_dlkm={vdlkm_fs}, system_dlkm={sdlkm_fs})")

    if device:
        for flat_name in ("vendor_dlkm.flatten.img", "system_dlkm.flatten.ext4.img"):
            flat_path = os.path.join(dist_dir, flat_name)
            if not os.path.isfile(flat_path) or os.path.getsize(flat_path) == 0:
                fail(f"Required flattened DLKM image missing or empty: {flat_path}")
        verify_flattened_dlkm_image(os.path.join(dist_dir, "vendor_dlkm.flatten.img"), "vendor_dlkm", device)
        verify_flattened_dlkm_image(os.path.join(dist_dir, "system_dlkm.flatten.ext4.img"), "system_dlkm", device)

        trimmed = TRIMMED_TEST_MODULES.get(device, [])
        present_in_dist = [m for m in trimmed if os.path.exists(os.path.join(dist_dir, m))]
        if present_in_dist:
            fail(f"Trimmed leaf test module(s) still present in {dist_dir}: {present_in_dist}")
        with open(vdlkm_path, "rb") as vf:
            vdlkm_bytes = vf.read()
        present_in_img = [m for m in trimmed if m.encode("ascii") in vdlkm_bytes]
        if present_in_img:
            fail(f"Trimmed leaf test module(s) still present in vendor_dlkm.img: {present_in_img}")
        print(f"OK: Trimmed leaf test modules absent ({len(trimmed)} checked for {device})")

    ko_files = sorted(glob.glob(os.path.join(dist_dir, "*.ko")))
    if ko_files and expected_rel:
        checked = 0
        mismatches = []
        vermagic_re = re.compile(rb"vermagic=([^\x00]+)")
        for ko in ko_files:
            with open(ko, "rb") as f:
                data = f.read()
            m = vermagic_re.search(data)
            if not m:
                continue
            vermagic = m.group(1).decode("ascii", errors="replace")
            checked += 1
            if not vermagic.startswith(expected_rel + " "):
                mismatches.append((os.path.basename(ko), vermagic))
        if mismatches:
            fail(f"Kernel module vermagic mismatch against {expected_rel!r}: {mismatches[:5]}")
        print(f"OK: Verified vermagic on {checked} .ko module(s) against {expected_rel}")
    elif ko_files:
        print(f"INFO: Found {len(ko_files)} .ko module(s) in dist-dir (skipping vermagic match; no kernel.release provided)")


def safe_extract_zip(zf: zipfile.ZipFile, dest_dir: str) -> None:
    bad_member = zf.testzip()
    if bad_member is not None:
        fail(f"Corrupt ZIP member: {bad_member}")

    dest_real = os.path.realpath(dest_dir)
    seen: set[str] = set()
    for info in zf.infolist():
        name = info.filename
        if name in seen:
            fail(f"Duplicate ZIP entry: {name}")
        seen.add(name)

        if not name or "\\" in name or name.startswith("/"):
            fail(f"Unsafe ZIP entry path: {name}")
        first_seg = name.split("/", 1)[0]
        if ":" in first_seg:
            fail(f"Unsafe ZIP entry with drive prefix: {name}")
        norm = posixpath.normpath(name)
        if norm == ".." or norm.startswith("../") or "/../" in f"/{name}/":
            fail(f"Path traversal in ZIP entry: {name}")
        if stat.S_ISLNK(info.external_attr >> 16):
            fail(f"Symlink entry disallowed in ZIP: {name}")

        rel = norm if not info.is_dir() else name.rstrip("/")
        if rel and rel != ".":
            target = os.path.realpath(os.path.join(dest_real, rel))
            if os.path.commonpath([dest_real, target]) != dest_real:
                fail(f"ZIP entry escapes destination directory: {name}")

    zf.extractall(dest_real)


def build_synthetic_boot_v4(kernel_payload: bytes, out_path: str, with_avbf: bool = True) -> None:
    def align_up(n: int, align: int) -> int:
        return ((n + align - 1) // align) * align

    hdr = bytearray(BOOT_HEADER_V4_SIZE)
    hdr[0:8] = BOOT_MAGIC
    struct.pack_into("<I", hdr, 8, len(kernel_payload))   # kernel_size
    struct.pack_into("<I", hdr, 12, 0)                     # ramdisk_size
    struct.pack_into("<I", hdr, 16, 0)                     # os_version
    struct.pack_into("<I", hdr, 20, BOOT_HEADER_V4_SIZE)   # header_size
    struct.pack_into("<I", hdr, 40, 4)                     # header_version = 4
    # signature_size = 0 (offset 1580)
    hdr_padded = bytes(hdr) + b"\x00" * (align_up(len(hdr), PAGE_SIZE) - len(hdr))
    kern_padded = kernel_payload + b"\x00" * (align_up(len(kernel_payload), PAGE_SIZE) - len(kernel_payload))
    image = hdr_padded + kern_padded
    if with_avbf:
        orig_sz = len(image)
        # Minimal 256-byte AVB0 vbmeta header (required_libavb_version 1.0)
        avb0 = bytearray(256)
        avb0[0:4] = b"AVB0"
        struct.pack_into(">II", avb0, 4, 1, 0)
        vbmeta_offset = orig_sz
        vbmeta_size = len(avb0)
        # Big-endian AvbFooter (64 bytes): magic, version_major, version_minor,
        # original_image_size, vbmeta_offset, vbmeta_size, reserved[28].
        footer = struct.pack(
            ">4sIIQQQ28s",
            b"AVBf",
            1,
            0,
            orig_sz,
            vbmeta_offset,
            vbmeta_size,
            b"\x00" * 28,
        )
        tail_pad = b"\x00" * (align_up(vbmeta_size + len(footer), PAGE_SIZE) - vbmeta_size - len(footer))
        image += bytes(avb0) + tail_pad + footer
    with open(out_path, "wb") as f:
        f.write(image)


def verify_magiskboot_repack(image_lz4_path: str, magiskboot: str, work_dir: str, boot_source: str | None) -> None:
    repack_dir = os.path.join(work_dir, "repack_test")
    os.makedirs(repack_dir, exist_ok=True)
    boot_orig = os.path.join(repack_dir, "boot-orig.img")
    boot_new = os.path.join(repack_dir, "boot-new.img")

    with open(image_lz4_path, "rb") as f:
        new_kern_bytes = f.read()

    if boot_source and os.path.isfile(boot_source):
        shutil.copy2(boot_source, boot_orig)
        src_label = f"dist boot.img ({boot_source})"
    else:
        build_synthetic_boot_v4(new_kern_bytes, boot_orig, with_avbf=True)
        src_label = "synthetic boot v4 + AVBf"

    with open(boot_orig, "rb") as f:
        orig_bytes = f.read()
    had_avbf = len(orig_bytes) >= 64 and orig_bytes[-64:-60] == b"AVBf"

    subprocess.run([magiskboot, "unpack", boot_orig], cwd=repack_dir, check=True, capture_output=True)
    shutil.copy2(image_lz4_path, os.path.join(repack_dir, "kernel"))
    subprocess.run([magiskboot, "repack", boot_orig, boot_new], cwd=repack_dir, check=True, capture_output=True)

    if had_avbf:
        with open(boot_new, "rb") as f:
            new_bytes = f.read()
        if len(new_bytes) < 64 or new_bytes[-64:-60] != b"AVBf":
            fail("Repacked boot-new.img lost trailing AVBf footer")

    check_dir = os.path.join(repack_dir, "check_unpacked")
    os.makedirs(check_dir, exist_ok=True)
    subprocess.run([magiskboot, "unpack", boot_new], cwd=check_dir, check=True, capture_output=True)
    if not os.path.isfile(os.path.join(check_dir, "kernel")):
        fail("Unpacked repacked boot-new.img is missing kernel")

    print(f"OK: Host magiskboot repack verified using {src_label} (had_avbf={had_avbf})")


def build_synthetic_init_boot_v4(out_path: str, total_size: int = 8 * 1024 * 1024) -> None:
    def align_up(n: int, align: int) -> int:
        return ((n + align - 1) // align) * align

    def make_newc_cpio(entries: list[tuple[str, int, bytes]]) -> bytes:
        buf = bytearray()
        for ino, (name, mode, data) in enumerate(entries, start=1):
            nb = name.encode("utf-8") + b"\x00"
            hdr = (
                f"070701{ino:08x}{mode:08x}{0:08x}{0:08x}{1:08x}{0:08x}"
                f"{len(data):08x}{0:08x}{0:08x}{0:08x}{0:08x}{len(nb):08x}{0:08x}"
            ).encode("ascii")
            buf += hdr + nb
            if len(buf) % 4:
                buf += b"\x00" * (4 - (len(buf) % 4))
            buf += data
            if len(buf) % 4:
                buf += b"\x00" * (4 - (len(buf) % 4))
        nb = b"TRAILER!!!\x00"
        hdr = (
            f"070701{0:08x}{0:08x}{0:08x}{0:08x}{1:08x}{0:08x}"
            f"{0:08x}{0:08x}{0:08x}{0:08x}{0:08x}{len(nb):08x}{0:08x}"
        ).encode("ascii")
        buf += hdr + nb
        if len(buf) % 4:
            buf += b"\x00" * (4 - (len(buf) % 4))
        return bytes(buf)

    cpio_bytes = make_newc_cpio([("init", 0o100755, b"#!/bin/sh\necho stock-init\n")])
    ramdisk = gzip.compress(cpio_bytes)

    hdr = bytearray(BOOT_HEADER_V4_SIZE)
    hdr[0:8] = BOOT_MAGIC
    struct.pack_into("<I", hdr, 8, 0)                      # kernel_size = 0
    struct.pack_into("<I", hdr, 12, len(ramdisk))          # ramdisk_size
    struct.pack_into("<I", hdr, 16, 0)                     # os_version
    struct.pack_into("<I", hdr, 20, BOOT_HEADER_V4_SIZE)   # header_size
    struct.pack_into("<I", hdr, 40, 4)                     # header_version = 4
    img = bytes(hdr) + b"\x00" * (align_up(len(hdr), PAGE_SIZE) - len(hdr))
    img += ramdisk + b"\x00" * (align_up(len(ramdisk), PAGE_SIZE) - len(ramdisk))
    if len(img) > total_size:
        fail(f"Synthetic init_boot exceeds target size ({len(img)} > {total_size})")
    img += b"\x00" * (total_size - len(img))
    with open(out_path, "wb") as f:
        f.write(img)


def verify_ksud_init_boot_patch(
    ksu_ko_path: str,
    ksud: str,
    magiskboot: str | None,
    work_dir: str,
    kmi: str = "android14-6.1",
) -> None:
    if not os.path.isfile(ksud):
        fail(f"Host ksud binary not found: {ksud}")

    max_size = 8 * 1024 * 1024
    patch_dir = os.path.join(work_dir, "ksud_patch_test")
    ktmp = os.path.join(patch_dir, "tmp")
    os.makedirs(ktmp, exist_ok=True)
    stock_ib = os.path.join(patch_dir, "stock_init_boot.img")
    build_synthetic_init_boot_v4(stock_ib, total_size=max_size)
    env = dict(os.environ, TMPDIR=ktmp)

    for step_name, src_img, out_name in (
        ("stock init_boot -> KSU LKM", stock_ib, "patched1.img"),
        ("re-patch existing KSU LKM", os.path.join(patch_dir, "patched1.img"), "patched2.img"),
    ):
        res = subprocess.run(
            [
                ksud,
                "boot-patch",
                "-b",
                src_img,
                "-m",
                ksu_ko_path,
                "--kmi",
                kmi,
                "--arch",
                "aarch64",
                "--out",
                patch_dir,
                "--out-name",
                out_name,
            ],
            env=env,
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            fail(f"ksud boot-patch failed ({step_name}): rc={res.returncode}\n{res.stdout}\n{res.stderr}")

        out_path = os.path.join(patch_dir, out_name)
        if not os.path.isfile(out_path):
            fail(f"ksud boot-patch did not produce {out_path} ({step_name})")
        with open(out_path, "rb") as f:
            magic = f.read(8)
        if magic != BOOT_MAGIC:
            fail(f"Patched init_boot ({step_name}) has invalid magic: {magic!r}")
        out_size = os.path.getsize(out_path)
        if out_size <= 0 or out_size > max_size:
            fail(f"Patched init_boot ({step_name}) size out of bounds: {out_size} (max {max_size})")

        if magiskboot:
            unpack_dir = os.path.join(patch_dir, f"unpack_{out_name}")
            os.makedirs(unpack_dir, exist_ok=True)
            subprocess.run([magiskboot, "unpack", "-h", out_path], cwd=unpack_dir, check=True, capture_output=True)
            if os.path.exists(os.path.join(unpack_dir, "kernel")):
                fail(f"Patched init_boot ({step_name}) unexpectedly contains a kernel image")
            rd_path = os.path.join(unpack_dir, "ramdisk.cpio")
            if not os.path.isfile(rd_path) or os.path.getsize(rd_path) == 0:
                fail(f"Patched init_boot ({step_name}) missing ramdisk.cpio")
            for entry, should_exist in (
                ("kernelsu.ko", True),
                ("init.real", True),
                (".backup/.magisk", False),
            ):
                chk = subprocess.run([magiskboot, "cpio", rd_path, f"exists {entry}"], capture_output=True)
                exists = chk.returncode == 0
                if exists != should_exist:
                    fail(
                        f"Patched init_boot ({step_name}) ramdisk check failed for {entry!r}: "
                        f"exists={exists}, expected={should_exist}"
                    )

    print(
        f"OK: Host ksud boot-patch verified (stock + in-place re-patch, "
        f"magiskboot_checked={bool(magiskboot)})"
    )


def verify_zip(
    zip_path: str,
    device: str,
    expected_kver: str,
    magiskboot: str | None,
    dist_dir: str | None,
    expected_rel: str | None = None,
    ksu_ko: str | None = None,
    ksud: str | None = None,
    kmi: str = "android14-6.1",
) -> None:
    if not os.path.isfile(zip_path):
        fail(f"Missing ZIP archive: {zip_path}")

    zip_base = os.path.basename(zip_path)
    if zip_base != zip_base.lower():
        fail(f"ZIP filename must be lowercase: {zip_base}")

    expected_zip_sha = parse_single_sha256_file(zip_path + ".sha256", expected_name=zip_base)
    actual_zip_sha = sha256_file(zip_path)
    if actual_zip_sha != expected_zip_sha:
        fail(f"ZIP SHA256 mismatch: expected {expected_zip_sha}, got {actual_zip_sha}")
    print(f"OK: ZIP SHA256 verified ({actual_zip_sha})")

    expected_kmajor = ".".join(expected_kver.split(".")[:2])

    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(zip_path, "r") as zf:
            safe_extract_zip(zf, tmp)

        required_entries = [
            "anykernel.sh",
            "META-INF/com/google/android/update-binary",
            "tools/ak3-core.sh",
            "LICENSE",
            "IMAGES.sha256",
        ] + REQUIRED_ZIP_SHA_FILES + [f"tools/{t}" for t in REQUIRED_ARM64_TOOLS]

        missing = [rel for rel in required_entries if not os.path.isfile(os.path.join(tmp, rel))]
        if missing:
            fail(f"ZIP missing required entries: {missing}")

        # Verify IMAGES.sha256 against all 5 images + bundled kernelsu.ko
        img_sha_map = parse_sha256_map(os.path.join(tmp, "IMAGES.sha256"))
        if set(img_sha_map.keys()) != set(REQUIRED_ZIP_SHA_FILES):
            fail(
                f"IMAGES.sha256 must list exactly {sorted(REQUIRED_ZIP_SHA_FILES)}, "
                f"found {sorted(img_sha_map.keys())}"
            )
        for fname in REQUIRED_ZIP_SHA_FILES:
            actual_sha = sha256_file(os.path.join(tmp, fname))
            if actual_sha != img_sha_map[fname]:
                fail(f"IMAGES.sha256 mismatch for {fname}: expected {img_sha_map[fname]}, got {actual_sha}")

        # Verify bundled kernelsu.ko matches standalone artifact and kernel release
        zip_ksu_ko = os.path.join(tmp, "kernelsu.ko")
        verify_ksu_lkm_module(zip_ksu_ko, expected_rel, dist_dir)
        if ksu_ko and sha256_file(zip_ksu_ko) != sha256_file(ksu_ko):
            fail("Bundled ZIP kernelsu.ko SHA256 does not match standalone --ksu-ko artifact")

        # Verify ext4/EROFS magic and Stock-layout flat DLKM structure
        vdlkm_path = os.path.join(tmp, "vendor_dlkm.img")
        sdlkm_path = os.path.join(tmp, "system_dlkm.img")
        vdlkm_fs = verify_dlkm_fs_magic(vdlkm_path, "ZIP vendor_dlkm.img")
        sdlkm_fs = verify_dlkm_fs_magic(sdlkm_path, "ZIP system_dlkm.img")
        verify_flattened_dlkm_image(vdlkm_path, "vendor_dlkm", device)
        verify_flattened_dlkm_image(sdlkm_path, "system_dlkm", device)

        # Verify EVERY binary inside tools/ is ELF64 little-endian AArch64
        tools_dir = os.path.join(tmp, "tools")
        found_bins = sorted(
            name for name in os.listdir(tools_dir)
            if name != "ak3-core.sh" and os.path.isfile(os.path.join(tools_dir, name))
        )
        if found_bins != sorted(REQUIRED_ARM64_TOOLS):
            fail(f"Unexpected tools/ binaries: {found_bins} != {sorted(REQUIRED_ARM64_TOOLS)}")
        for name in found_bins:
            verify_elf64_aarch64(os.path.join(tools_dir, name), f"tools/{name}")

        # Validate anykernel.sh contents
        ak_sh = os.path.join(tmp, "anykernel.sh")
        subprocess.run(["bash", "-n", ak_sh], check=True)
        with open(ak_sh, "r", encoding="utf-8") as f:
            ak_txt = f.read()

        if re.search(r"@[A-Z0-9_]+@", ak_txt):
            fail("Unreplaced @PLACEHOLDER@ found in anykernel.sh")
        for codename in DEVICE_CODENAMES[device]:
            if codename not in ak_txt:
                fail(f"Expected codename '{codename}' missing from anykernel.sh for {device}")
        for required_snippet in [
            "NO_MAGISK_CHECK=1",
            "flash_boot;",
            "flash_generic vendor_kernel_boot;",
            "flash_generic dtbo;",
            "flash_generic vendor_dlkm;",
            "flash_generic system_dlkm;",
            "tools/ksud",
            "boot-patch",
            f'--kmi "{kmi}"',
            "init_boot-new.img",
            "/sdcard/Download/init_boot.img",
            "exists .backup/.magisk",
            "exists kernelsu.ko",
            "os_patch_level=",
            "Security patch mismatch:",
            "boot-stock.img",
            f'!= "{expected_kmajor}"',
            f'!= "{expected_kver}"',
        ]:
            if required_snippet not in ak_txt:
                fail(f"Missing required snippet in anykernel.sh: {required_snippet!r}")

        print(
            f"OK: arm64 AK3 ZIP verified (5 images + kernelsu.ko, vendor_dlkm={vdlkm_fs}, system_dlkm={sdlkm_fs}, "
            f"{len(found_bins)} ELF64 AArch64 tools, device={device})"
        )

        if magiskboot:
            if not os.path.isfile(magiskboot):
                fail(f"Host magiskboot not found: {magiskboot}")
            boot_source = os.path.join(dist_dir, "boot.img") if dist_dir else None
            verify_magiskboot_repack(os.path.join(tmp, "Image.lz4"), magiskboot, tmp, boot_source)

        if ksud:
            verify_ksud_init_boot_patch(zip_ksu_ko, ksud, magiskboot, tmp, kmi=kmi)


def verify_stock_rom_selinux_compat(kernel_tree: str) -> None:
    """Ensure GrapheneOS-only SELinux/proc tokens were reverted so Stock Android boots."""
    checks = [
        ("common/ack/security/selinux/selinuxfs.c", ["zygote_next", "resolve_context_types"]),
        ("common/ack/fs/proc/base.c", ["grapheneos_flags"]),
        ("common/ack/security/selinux/hooks.c", ["grapheneos_flags", "zygote_next"]),
    ]
    for rel_path, banned_tokens in checks:
        full_path = os.path.join(kernel_tree, rel_path)
        if not os.path.isfile(full_path):
            fail(f"Missing SELinux compatibility check target: {full_path}")
        with open(full_path, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()
        for token in banned_tokens:
            if token in content:
                fail(
                    f"Stock ROM SELinux incompatibility detected: banned GrapheneOS token "
                    f"'{token}' found in {rel_path}"
                )
    print(
        "OK: Stock ROM SELinux compatibility verified "
        "(no GrapheneOS policy type requirements or grapheneos_flags)"
    )


def _find_symvers_paths(kernel_tree: str, dist_dir: str | None) -> list[str]:
    candidates: list[str] = []
    if dist_dir:
        candidates.extend([
            os.path.join(dist_dir, "Module.symvers"),
            os.path.join(dist_dir, "vmlinux.symvers"),
        ])
    candidates.extend([
        os.path.join(kernel_tree, "bazel-bin/common/ack/kernel_aarch64/Module.symvers"),
        os.path.join(kernel_tree, "bazel-bin/common/ack/kernel_aarch64/vmlinux.symvers"),
        os.path.join(kernel_tree, "bazel-bin/common/kernel_aarch64/Module.symvers"),
        os.path.join(kernel_tree, "bazel-bin/common/kernel_aarch64/vmlinux.symvers"),
    ])
    found = [p for p in candidates if os.path.isfile(p)]
    if found:
        return found

    matches: list[str] = []
    for root in ("bazel-bin", "out"):
        base = os.path.join(kernel_tree, root)
        if os.path.isdir(base):
            for fname in ("Module.symvers", "vmlinux.symvers"):
                matches.extend(glob.glob(os.path.join(base, "**", fname), recursive=True))
    matches = [p for p in matches if os.path.isfile(p)]
    matches.sort(key=lambda p: (0 if "common" in p else 1, 0 if p.endswith("vmlinux.symvers") else 1, p))
    return matches


def verify_power_pack_and_kmi(kernel_tree: str, dist_dir: str | None) -> None:
    """Verify P1-P4 source markers and built TEO KMI exports required by vh_sched."""
    source_checks = [
        (
            "common/ack/mm/page-writeback.c",
            ["dirty_writeback_interval = 15 * 100;"],
            [],
        ),
        (
            "common/ack/mm/list_lru.c",
            ["!list_lru_memcg_aware(lru) || idx < 0"],
            [],
        ),
        (
            "common/ack/drivers/cpuidle/governors/teo.c",
            [
                "EXPORT_SYMBOL_GPL(teo_cpu_get_util_threshold)",
                "EXPORT_SYMBOL_GPL(teo_cpu_set_util_threshold)",
            ],
            ["recent_idx"],
        ),
        (
            "private/google-modules/radio/samsung/s5300/cpif_tp_monitor.c",
            ["case TPMON_TARGET_CPU_CL2_MAX:"],
            [],
        ),
        (
            "private/google-modules/radio/samsung/s5400/cpif_tp_monitor.c",
            ["case TPMON_TARGET_CPU_CL2_MAX:"],
            [],
        ),
        (
            "private/google-modules/soc/gs/drivers/soc/google/vh/kernel/sched/cpufreq_gov.c",
            ["CPUFREQ_RELATION_H", "mult_frac(100, raw_freq - h_freq,"],
            [],
        ),
    ]
    for rel_path, required_tokens, banned_tokens in source_checks:
        full_path = os.path.join(kernel_tree, rel_path)
        if not os.path.isfile(full_path):
            fail(f"Missing P1-P4 verification target: {full_path}")
        with open(full_path, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()
        for token in required_tokens:
            if token not in content:
                fail(f"P1-P4 regression: required token {token!r} missing from {rel_path}")
        for token in banned_tokens:
            if token in content:
                fail(f"P1-P4 regression: banned token {token!r} found in {rel_path}")

    symvers_paths = _find_symvers_paths(kernel_tree, dist_dir)
    if not symvers_paths:
        fail(f"Missing Module.symvers / vmlinux.symvers under {kernel_tree} (or dist dir)")

    required_exports = {
        "teo_cpu_get_util_threshold",
        "teo_cpu_set_util_threshold",
    }
    exported: set[str] = set()
    for sym_path in symvers_paths:
        with open(sym_path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                parts = line.split()
                if len(parts) >= 2:
                    exported.add(parts[1])
    missing_exports = sorted(required_exports - exported)
    if missing_exports:
        fail(
            f"TEO KMI regression: missing exported symbol(s) {missing_exports} "
            f"in symvers ({symvers_paths})"
        )
    print(
        f"OK: P1-P4 source markers and TEO KMI exports verified "
        f"({', '.join(sorted(required_exports))} via {symvers_paths[0]})"
    )


def verify_ksu_lkm_module(ksu_ko: str, expected_rel: str | None, dist_dir: str | None) -> None:
    """Ensure kernelsu.ko is ELF64 AArch64 ET_REL matching kernel.release and absent from DLKMs."""
    if not os.path.isfile(ksu_ko) or os.path.getsize(ksu_ko) == 0:
        fail(f"Standalone KernelSU-Next LKM missing or empty: {ksu_ko}")
    verify_elf64_aarch64(ksu_ko, os.path.basename(ksu_ko))
    with open(ksu_ko, "rb") as f:
        data = f.read()
    e_type = struct.unpack_from("<H", data, 16)[0]
    if e_type != 1:
        fail(f"{os.path.basename(ksu_ko)} must be ELF relocatable (ET_REL=1), got e_type={e_type}")
    vermagic_re = re.compile(rb"vermagic=([^\x00]+)")
    m = vermagic_re.search(data)
    if not m:
        fail(f"Missing vermagic string in {os.path.basename(ksu_ko)}")
    vermagic = m.group(1).decode("ascii", errors="replace")
    if expected_rel and not vermagic.startswith(expected_rel + " "):
        fail(
            f"{os.path.basename(ksu_ko)} vermagic mismatch: got {vermagic!r}, "
            f"expected prefix {expected_rel + ' '!r}"
        )
    if dist_dir:
        for img_name in (
            "system_dlkm.img",
            "vendor_dlkm.img",
            "system_dlkm.flatten.ext4.img",
            "vendor_dlkm.flatten.img",
        ):
            img_path = os.path.join(dist_dir, img_name)
            if os.path.isfile(img_path):
                with open(img_path, "rb") as img_f:
                    if b"kernelsu.ko" in img_f.read():
                        fail(f"kernelsu.ko must NOT be bundled inside {img_name}")
    print(f"OK: Standalone KernelSU-Next LKM verified ({os.path.basename(ksu_ko)}; vermagic={vermagic})")


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify ArisePixelKernel build and packaging artifacts")
    parser.add_argument("--device", required=True, choices=sorted(DEVICE_CODENAMES.keys()))
    parser.add_argument("--expected-kver", required=True, help="Expected kernel version e.g. 6.1.196")
    parser.add_argument("--kmi", default=None, help="Android KMI string (default: android14-<major.minor>)")
    parser.add_argument("--zip", required=True, help="Path to arm64 AnyKernel3 ZIP")
    parser.add_argument("--magiskboot", default=None, help="Host x86_64 magiskboot binary for repack test")
    parser.add_argument("--ksud", default=None, help="Host x86_64 ksud binary for init_boot patch test")
    parser.add_argument("--kernel-tree", default=None, help="Path to GrapheneOS kernel_pixel_6.1 workspace")
    parser.add_argument("--dist-dir", default=None, help="Path to out/<device>/dist directory")
    parser.add_argument("--ksu-ko", default=None, help="Path to standalone kernelsu.ko LKM artifact")
    parser.add_argument("--write-krel", default=None, help="Optional path to write verified kernel.release")
    args = parser.parse_args()

    kmajor = ".".join(args.expected_kver.split(".")[:2])
    kmi = args.kmi or f"android14-{kmajor}"

    expected_rel = None
    dist_abs = os.path.abspath(args.dist_dir) if args.dist_dir else None
    if args.kernel_tree:
        tree = os.path.abspath(args.kernel_tree)
        verify_stock_rom_selinux_compat(tree)
        verify_config(tree, args.device, dist_abs)
        verify_power_pack_and_kmi(tree, dist_abs)
        expected_rel = verify_release(tree, args.expected_kver, args.device)
        if args.write_krel and expected_rel:
            with open(os.path.abspath(args.write_krel), "w", encoding="utf-8") as kf:
                kf.write(expected_rel + "\n")

    if dist_abs:
        verify_dist_dir(
            dist_abs,
            expected_rel,
            device=args.device,
        )

    ksu_ko_abs = os.path.abspath(args.ksu_ko) if args.ksu_ko else None
    if ksu_ko_abs:
        verify_ksu_lkm_module(
            ksu_ko_abs,
            expected_rel,
            dist_abs,
        )

    verify_zip(
        os.path.abspath(args.zip),
        args.device,
        args.expected_kver,
        os.path.abspath(args.magiskboot) if args.magiskboot else None,
        dist_abs,
        expected_rel=expected_rel,
        ksu_ko=ksu_ko_abs,
        ksud=os.path.abspath(args.ksud) if args.ksud else None,
        kmi=kmi,
    )


if __name__ == "__main__":
    main()
