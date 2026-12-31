# Changelog

English | [繁體中文](CHANGELOG_ZHT.md)

This file records `ArisePixelKernel`'s technical architecture, non-obvious design invariants, complete patch inventory, release history, and developer verification commands. Everyday installation instructions live in [README.md](README.md).

---

## Maintenance Convention

For every non-trivial change, prepend a new dated section (`## [YYYY-MM-DD] <Short Title>`) below **Project Invariants & Non-Obvious Design Decisions**, documenting:

- **Summary** — 1–3 sentences describing the change and intent.
- **Changes** — Grouped by `patches/`, `scripts/`, `packaging/`, `.github/workflows/`, and docs, listing exact filenames, symbols/configs, upstream SHAs, and checksums.
- **Rationale & Rejected Ideas** — Key trade-offs and avoided pitfalls.
- **Verification** — Exact local checks, CI run URLs, and physical device results.

Keep `CHANGELOG.md` and [CHANGELOG_ZHT.md](CHANGELOG_ZHT.md) synchronized.

---

## Project Invariants & Non-Obvious Design Decisions

Preserve or explicitly re-evaluate these invariants before modifying patches, configs, packaging, or CI workflows:

1. **Full-Kernel 5-Partition Scope & `dm-verity` Enforcing**
   - Packages the 5 matched kernel partitions (`boot`, `dtbo`, `vendor_kernel_boot`, `vendor_dlkm`, `system_dlkm`) into one strictly 64-bit arm64 AnyKernel3 ZIP while keeping `dm-verity` enforcing with zero data wipe.
   - Handles `init_boot` **before** modifying any partition (using a user-placed image or updating an existing KernelSU-Next LKM in place, while leaving Magisk and unrooted stock untouched).

2. **`CONFIG_VMAP_STACK=y` Safety**
   - `scripts/verify-full-kernel.py` enforces `CONFIG_VMAP_STACK=y`. Never pass kernel stack buffers to DMA, scatterlists, or `virt_to_page()` (e.g., `fs/f2fs/dir.c` `fname_decrypt()` is intentionally left untouched). Small stack buffers in `patches/common/0011` and `patches/pixel/0011` are strictly CPU-only (`i2c-exynos5` and `i2c-acpm` are pure PIO).

3. **Unexported `lib/plist.c` Symbols**
   - `lib/plist.c` exports zero symbols in GKI `6.1`. Therefore `exynos_pm_qos.ko` (`patches/pixel/0012`) must retain `static exynos_plist_{add,del}()` while dropping the global `exynos_pm_qos_lock` rwlock and using per-class `spin_lock_irqsave(&c->lock, flags)`.

4. **OrangeFox R12 Flattened DLKM Layout (`patches/pixel/0009`)**
   - OrangeFox R12's `ko-fetch` (`leegarchat/twrp_device_google_pixels`) enforces directory depth `<= 3`, rejecting Kleaf's nested `/lib/modules/<krel>/...` layout and causing decryption touch failure.
   - `patches/pixel/0009` enables `build_{system,vendor}_dlkm_flatten` and stages flat `*.ko` + rewritten `modules.dep`/`modules.load` + `/etc/init.insmod.{husky,komodo}.cfg` outside `${staging_dir}` via `mktemp -d`. `scripts/verify-full-kernel.py` checks both flattened ext4 images via `debugfs` (0 subdirs, trailing `AVBf`, 12 Recovery touch/haptics `.ko` files, trimmed test modules absent).

5. **Deliberately Omitted Changes**
   - **SBalance IRQ balancer:** skipped because Kleaf shares one `common/ack` `vmlinux` across SoCs with differing cluster masks (`zuma` vs `zumapro`) and the upstream implementation lacks `!irqd_affinity_is_managed()` guards.
   - **`PM_QOS_REQ_AFFINE_IRQ` (`6021dfd671`):** omitted from Emerald Hill (`patches/pixel/0006`) to avoid deep-sleep regressions.
   - **In-tree `CONFIG_KSU` / `SUSFS` / `SCHED_BORE` / `NET_SCH_CAKE`:** banned by `scripts/verify-full-kernel.py`. `KernelSU-Next` is built strictly as an isolated out-of-tree Kleaf `kernel_module` (`//private/arise-modules/kernelsu:kernelsu`), and never bundled inside any DLKM image.
   - **`CONFIG_TCP_CONG_BBR=y`:** intentionally kept alongside `bbr3` (default `bbr3`, `fq` default qdisc).
   - **Standalone `patches/pixel/0015` (AoC `logging`/`debug` wakeup block):** kept isolated in its own patch for single-file revertability if a future Android update's `aocd` retries missing nodes.

6. **Tooling, Repo & CI Invariants**
   - **Git SHA-256 object format:** `actions/checkout` must remain pinned to `v7`+ (`3d3c42e5...`, `v7.0.1`).
   - **Kleaf flags:** `--config=stamp --config=fast --lto=thin --disable_slab_canary --nokmi_symbol_list_strict_mode --nokmi_symbol_list_violations_check` (`--lto=full` exceeds 16 GB GitHub runners).
   - **`scripts/apply-patches.sh`:** must retain `--ignore-submodules=all` in the dirty check because applying `patches/common` advances the nested `common/ack` gitlink inside `kernel_pixel_6.1`.
   - **Single tool manifest:** all pinned packaging/flashing/verification tool URLs and SHA-256 digests live exclusively in `packaging/tools.env`, sourced by `packaging/make-zip.sh`, `scripts/preflight-device-check.sh`, and `.github/workflows/_build-pixel.yml`.
   - **Dynamic upstream resolution:** `scripts/check-upstream.sh` resolves the newest tagged `YYYYMMDDNN` commit on `PIXEL_KERNEL_BRANCH` (selecting the earliest tag if multiple OS-only tags point to the same commit), its exact `common/ack` submodule SHA, and Linux `VERSION.PATCHLEVEL.SUBLEVEL` from `Makefile`.
   - **Release policy:** dual-device atomic GitHub Release (`2` ZIPs + `2` `.zip.sha256` = `4` assets; standalone `kernelsu-*.ko` stays in workflow artifacts).

---

## [2026-12-31] KernelSU-Next v3.5.0, Magisk v31.1 & CI/Packaging Hardening

### Summary

Upgrades the isolated out-of-tree **KernelSU-Next LKM and `ksud` from `v3.4.2` to `v3.5.0`** (including `preinit/blob.S` support in Kleaf `BUILD.bazel`), updates Magisk packaging tools from pre-release `v31.0` to stable **`v31.1`**, and hardens upstream tracking, `init_boot` patching safety, Release notes generation, CI linting, failure alerting, and P1–P4 / TEO KMI regression verification.

### Changes

#### `upstream.env` & `packaging/tools.env`
- **KernelSU-Next `v3.4.2` → `v3.5.0`:**
  - `KSUN_SHA`: `11c5ff88ed5da6dde1ffef055335352a37c36ae6`
  - `KSUD_ARM64_SHA256`: `05a4ba16c81a52253bbcfcfb6787aa1a225d6f1fb58450dc57447893557ac647`
  - `KSUD_X64_SHA256`: `63a46303c90a39b7588eecd3dbb53c48232d3015d08650c7b2072e6b82981247`
- **Magisk `v31.0` → `v31.1` (stable):**
  - `MAGISK_SHA256`: `89cefac0a318afa39fb3880c45c87b036c05bc1ebf02a7a715b7f8d7c26ac6e7` (extracts `magiskboot`, `busybox`, `magiskpolicy`).
- Removed unused dead variables `COMMON_KERNEL_BRANCH`, `EXPECTED_KVER`, and `KMAJOR` from `upstream.env` (kernel versions are resolved dynamically by `scripts/check-upstream.sh`).

#### `packaging/anykernel.sh.in`
- Inspects active `init_boot` first and parses `os_version=` / `os_patch_level=` from `magiskboot unpack -h` `header`.
- When Priority 1 finds a user-placed `init_boot.img` on `/sdcard` or `/sdcard/Download`, verifies its OS version and security patch level match the active `init_boot` partition; aborts safely before modifying any partition if mismatched (prevents accidentally flashing a stale previous-month `init_boot.img`).
- Preserves first-time `boot-stock.img` and untouched-stock `init_boot-stock.img` backups once alongside per-flash `*-before.img` backups.

#### `scripts/`
- **`scripts/check-upstream.sh`:** follows GitLab `X-Next-Page` pagination in `fetch_all_tags()` (handles >100 tags across multiple QPR branches).
- **`scripts/apply-patches.sh`:** emits escaped GitHub Actions `::error::` annotations on `git am --3way` or post-patch dirty failures (`--ignore-submodules=all` retained).
- **`scripts/preflight-device-check.sh`:** adds `init_boot` to the read-only partition size query.
- **`scripts/verify-full-kernel.py`:** emits `::error::` annotations in `fail()` when `GITHUB_ACTIONS=true`; adds `--write-krel` to hand the verified `kernel.release` back to CI without hardcoded paths; adds `verify_power_pack_and_kmi()` checking P1–P4 source markers and built `Module.symvers`/`vmlinux.symvers` exports (`teo_cpu_get_util_threshold`, `teo_cpu_set_util_threshold`); asserts new `anykernel.sh` safety snippets (`os_patch_level=`, `Security patch mismatch:`, `boot-stock.img`).

#### `.github/workflows/`
- **`_build-pixel.yml`:** includes `"**/*.S"` in generated KernelSU-Next `BUILD.bazel` `srcs` for `v3.5.0` `preinit/blob.S`; uses `--write-krel`; gives `-bN` force-build Releases distinct titles (`· bN`); auto-extracts the latest `CHANGELOG.md` heading + `### Summary` (plus optional `release_notes` input) into Release Notes; notes `KernelSU-Next v3.5.0 (LKM)` in Root note and Build Metadata; adds `notify_failure` job to open/comment a tracking issue if a scheduled run fails.
- **`release.yml`:** adds `issues: write` permission and optional `release_notes` dispatch input.
- **`ci-lint.yml` (new):** fast push/PR checks for `bash -n`, `shellcheck -S warning -x`, dummy-rendered `anykernel.sh` syntax, `py_compile`, manifest completeness (`KSUN_TAG == KSUD_VERSION`), patch numbering/headers/whitespace, and UTC-only docs hygiene.

### Verification

- Verified `KernelSU-Next v3.5.0` `ksud` + `Magisk v31.1` `magiskboot` against `verify_ksud_init_boot_patch()` (stock + in-place re-patch) and header preservation (`os_version=17.0.0`, `os_patch_level=2026-12`).
- Local checks: `shellcheck`, `bash -n`, `py_compile`, `check-upstream.sh` (`latest_tag` + `pinned`), release-notes extraction test, `anykernel.sh` mismatch guard test, `verify_power_pack_and_kmi()` mock test, and `git diff --check`.

---

## [2026-12-30] Power Efficiency Pack (P1–P4)

### Summary

Adds 4 independently revertible power-efficiency patches (`2` common + `2` pixel; **31 total**: `14` common + `17` pixel) targeting lower active power, deeper idle efficiency, fewer background wakeups, and reduced hot-path overhead on Stock Android 17 QPR2 while preserving full `vh_sched` KMI compatibility and `CONFIG_VMAP_STACK=y`.

### Changes

#### `patches/common/` (`14` total)
- **`0013-cpuidle-optimize-teo-governor-and-idle-entry-resched-check.patch` (Pack P3 — Common):**
  - `include/linux/cpuidle.h`: removes the early `return idx;` inside `__CPU_PM_CPU_IDLE_ENTER()` and aborts deep idle entry immediately when `unlikely(need_resched())` (without adding `<linux/sched.h>`).
  - `drivers/cpuidle/governors/teo.c`: backports mainline Linux 6.3–6.6 TEO optimizations (no upfront `tick_nohz_get_sleep_length()`, avoid stopping tick unnecessarily on bailout, `tick_hits` statistics, removal of `recent` intercepts metric, and non-existent intercept fix) and drops the `cpu_data->utilized` WFI-forcing heuristic that trapped 2-state Pixel CPUs in WFI whenever PELT util exceeded `1.56%`. **Preserves `teo_cpu_get_util_threshold()`, `teo_cpu_set_util_threshold()`, and `util_threshold` for `vh_sched` KMI compatibility.**
- **`0014-mm-optimize-list-lru-count-and-extend-dirty-writeback-interval.patch` (Pack P4 — Common):**
  - `mm/list_lru.c`: skips `rcu_read_lock()`/`rcu_read_unlock()` and `xa_load()` in `list_lru_count_one()` when `!list_lru_memcg_aware(lru) || idx < 0` (effective even with `CONFIG_MEMCG=y`).
  - `mm/page-writeback.c`: extends default `dirty_writeback_interval` from `5 * 100` (`5s`) to `15 * 100` (`15s`; runtime-tunable via `/proc/sys/vm/dirty_writeback_centisecs`).

#### `patches/pixel/` (`17` total)
- **`0016-radio-cpif-block-tpmon-cpu-int-mif-frequency-boosts.patch` (Pack P1 — Pixel):**
  - `private/google-modules/radio/samsung/{s5300,s5400}/cpif_tp_monitor.c`: skips registering `TPMON_TARGET_{MIF,INT_FREQ,CPU_CL0,CPU_CL1,CPU_CL2}{,_MAX}` boosts inside `tpmon_parse_dt()` (after Sultan `f7d268ed14` / `6cfc88406c`), requiring no DTBO changes while keeping RPS, GRO, PCIe low-power, IRQ affinity, and BTS intact.
- **`0017-soc-google-sched-pixel-prefer-lower-opp-and-fix-mct-double-stop.patch` (Pack P2 + P3 — Pixel):**
  - `private/google-modules/soc/gs/drivers/soc/google/vh/kernel/sched/cpufreq_gov.c`: in `get_next_freq()`, prefers the next lower OPP when the clamped raw target frequency exceeds it by less than `15%` of the step to the upper OPP (guarded for `policy->freq_table`, `idx >= 0`, underflow, and division by zero; zero new KMI exports).
  - `private/google-modules/soc/gs/drivers/clocksource/exynos_mct.c`: removes the redundant conditional `exynos4_mct_tick_stop(mevt, 0)` immediately before the unconditional stop in `exynos4_mct_tick_isr()` (Sultan `446b141e0a`).

### Rationale & Deferred Items

- **`BUILD_BUG_ON(MAX_TPMON_TARGET != ...)` omitted:** avoids fragile enum-count coupling while still filtering all 10 CPU/INT/MIF targets explicitly in `tpmon_parse_dt()`.
- **Prime-core frequency cap (P5) left to userspace:** intentionally not hardcoded in kernel so rooted users can toggle limits dynamically via Tasker/MacroDroid (`scaling_max_freq` on `policy8` for `shusky` / `policy7` for `caimito`).
- **`README.md` / `README_ZHT.md` unchanged:** kept focused on everyday user guidance.

### Developer On-Device Verification Additions (Toybox / MSYS2)

```sh
MSYS_NO_PATHCONV=1 ./adb shell -T "su -c sh" <<'EOF'
cat /proc/sys/vm/dirty_writeback_centisecs
dmesg | grep -iE 'tpmon|cpif_tpmon' | tail -n 30 || echo "(none)"
EOF
```

Expected: `dirty_writeback_centisecs` prints `1500`, and no CPU/INT/MIF `tpmon` boost registrations appear in `dmesg`.

### Verification

- All `14` `patches/common/*.patch` and `17` `patches/pixel/*.patch` applied cleanly via `git am --3way` against pinned GrapheneOS `23ac7980cc59f8953593688735f2dee4df035509` and `dfa8e70a254bd49b2570413531243d4fbde07dc6` with clean `git diff --check`.
- Verified `teo.c` preserves `EXPORT_SYMBOL_GPL(teo_cpu_get_util_threshold)` / `EXPORT_SYMBOL_GPL(teo_cpu_set_util_threshold)` and removes all `recent_idx` / `utilized` leftovers.
- CI run `52749365224` green (`26m52s`), published Release `v6.1.196-17-qpr2-20261226-b2` (`shusky` ZIP `sha256:d7159dfd302300f4e1231517e9a71d990409f9c1bc5c15104787d1f9c7f78b96`, `caimito` ZIP `sha256:eaa826b361ff1444f619ef8febab37660d8e049e46dff5be48732ce75bf22bd7`).
- Physical verification PASS on Pixel 9 Pro XL (`komodo`, `6.1.196-android14-11-g42a2b53b7d2f`): flat `syna_touch.ko` (`567080` B), `eh_comp_thread` `SCH=1/RTPRIO=1/PSR=0`, `dhd_dpc` `SCH=0/PSR=1`, `eh_compress` IRQ `189` (`15472`), `eh_error` `0`, `bbr3`/`bbr`, `watermark_boost_factor=0`, `dirty_writeback_centisecs=1500`, `veritymode=enforcing`, `tpmon` limited to RPS/GRO/PCIE_LP=1/IRQ_0 (no CPU/INT/MIF boosts), 53 `/dev/acd-*` nodes with `acd-logging`/`acd-debug` absent, normal `AHal::AocDspModeAdapter` logs only, OrangeFox R12 touch OK. Pixel 8 Pro (`husky`) verification pending.

---

## [2026-12-28] Initial Official Release (`v6.1.196-17-qpr2-20261226`)

### Summary

First official release baseline on branch `17-qpr2` (single clean initial commit, replacing the development `main` history). Combines full-kernel Stock Android 17 QPR2 compatibility, dual-mode automatic `KernelSU-Next v3.4.2` LKM patching, OrangeFox R12 flattened DLKM layout, verified hot-path/scheduler/driver/idle optimizations across 27 patches, consolidated tool manifests, and automated twice-monthly upstream monitoring and Release publishing.

### Upstream & Tool Pins

- **`kernel_pixel_6.1`:** `17-qpr2` tag `2026122600` (`dfa8e70a254bd49b2570413531243d4fbde07dc6`)
- **`kernel_common-6.1`:** `23ac7980cc59f8953593688735f2dee4df035509` (Linux `6.1.196`, KMI `android14-6.1`)
- **`KernelSU-Next`:** `v3.4.2` (`4c706b5938665866ebe16944a481a7b91e3396af`)
- **Packaging tools (`packaging/tools.env`):** `AnyKernel3` (`41f04bdb4ee3`), `Magisk v31.0`, `ksud v3.4.2` (`aarch64` + `x86_64`), `httools_static v3.2.0`, `lptools_static v20220825`, `fec_static v12.0.0_r12`, `snapshotupdater_static v1.0.2`.

### Patch Inventory (27 Total: `12` common + `15` pixel)

#### `patches/common/`
1. `0001-stock-rom-align-grapheneos-hardening-and-module-sig.patch` — Align GrapheneOS hardening/module signing flags with Stock ROM.
2. `0002-net-tcp-add-native-BBRv3-with-enlarged-ICSK_CA_PRIV_SIZE.patch` — Native Google BBRv3 with enlarged `ICSK_CA_PRIV_SIZE`.
3. `0003-arm64-gki_defconfig-enable-bbr3-fq-ntfs3-cifs-and-power-defaults.patch` — `bbr3` default (`bbr`/`westwood`/`cubic`/`reno` retained), `fq` default qdisc, TTL/HL mangle, built-in `NTFS3` (LZX/XPRESS) & `CIFS`, `WQ_POWER_EFFICIENT_DEFAULT=y`, `KFENCE_DEFERRABLE=y`.
4. `0004-kernel-optimize-tcp-idle-and-vmstat-defaults.patch` — `tcp_slow_start_after_idle=0`, `vm.stat_interval=5`.
5. `0005-selinux-revert-grapheneos-flags-for-stock-rom-compat.patch` — Revert GrapheneOS `grapheneos_flags` / `zygote_next` SELinux requirements for Stock Android boot.
6. `0006-stock-rom-restore-remaining-aosp-gki-defconfig.patch` — Restore remaining AOSP `gki_defconfig` defaults (`ARM64_BTI_KERNEL` off, `UNWIND_PATCH_PAC_INTO_SCS`, `HIBERNATION`, `BINFMT_MISC`).
7. `0007-arm64-gki_defconfig-enable-rcu-lazy-default-and-disable-schedstats.patch` — Enable `RCU_LAZY` by default and disable `SCHEDSTATS` (preserving `FTRACE` and `BPF_SYSCALL`).
8. `0008-arm64-makefile-tune-o2-for-armv8-5-tensor-g3-g4.patch` — `-O2` tuning for ARMv8.5-A (`cortex-a715`, Tensor G3/G4).
9. `0009-mm-sched-disable-watermark-boost-and-export-idle-completion.patch` — `watermark_boost_factor=0`, `wait_for_completion_idle_timeout()`, and 5 KMI symbols in `android/abi_gki_aarch64_pixel` (`fs/f2fs/dir.c` untouched for `VMAP_STACK=y`).
10. `0010-android-hotpath-uid-sys-stats-rt-mutex-and-binder-debug.patch` — `uid_sys_stats` `rt_mutex` and `#ifdef DEBUG` stubs for `binder_debug`/`binder_user_error`.
11. `0011-mm-fs-selinux-eliminate-hotpath-micro-allocations.patch` — CPU-only `VMAP_STACK`-safe stack buffers in `kernfs`, SELinux (`services.c`/`hooks.c`), `prctl_set_vma`, and `drm_bridge`.
12. `0012-sched-rcu-media-mainline-pelt-misfit-idle-and-vb2-fixes.patch` — Backported `asym_cap_list` RCU export, `max_allowed_capacity`, `migrate_misfit` interval fix, PELT `task_runnable()`, `se_weight()`, `do_idle()` `rmb()` removal, `WQ_UNBOUND` RCU GP workqueues, and `vb2_buffer_done()` `wake_up_sync()`.

#### `patches/pixel/`
1. `0001-wlan-bcmdhd-use-sched-normal-dhd-dpc-kthread-off-prime-core.patch` — `bcm4398`/`bcm4390` `dhd_dpc` kthread (`SCHED_NORMAL`, off prime core).
2. `0002-soc-google-bts-fix-bw-vote-locking-and-use-rt-mutex.patch` — `exynos-bts` BW vote locking race fix + `rt_mutex`.
3. `0003-pixel-drivers-trim-leaf-test-modules-and-noisy-loggers.patch` — Silence hot-path loggers and trim 4 zero-export leaf test modules.
4. `0004-display-gpu-disable-debug-irqs-busywait-gator-and-improve-dvfs.patch` — Disable display debug IRQs/busy-wait and Mali Gator tracing; improve GPU DVFS sampling.
5. `0005-wlan-bcmdhd-disable-lb-txp-reduce-wakelocks-and-fix-leaks.patch` — Disable parallel TX tasklet (`lb_txp`), shorten Wi-Fi wakelocks, and fix leaks.
6. `0006-soc-google-eh-zcomp-irq-driven-unlimited-fifo-and-rt-comp-thread.patch` — IRQ-driven Emerald Hill HW ZRAM (10 DTS IRQs in `zuma`/`zumapro.dtsi`, 4096-page HW FIFO, zero-alloc SW FIFO, `SCHED_FIFO` prio 1 `eh_comp_thread`, no `PM_QOS_REQ_AFFINE_IRQ`).
7. `0007-scsi-ufs-disable-exynos-dbg-and-hotpath-cmd-logging.patch` — Disable `exynos-dbg` and hot-path UFS command logging.
8. `0008-soc-google-acpm-dvfs-async-dsu-bci-and-sugov-amend-freq.patch` — Async DSU/BCI updates, drop `sched_clock`, and `sugov` amend-freq optimization.
9. `0009-build-kleaf-enable-flattened-vendor-and-system-dlkm-images.patch` — Flattened Stock-layout `vendor_dlkm.flatten.img` and `system_dlkm.flatten.ext4.img` for OrangeFox R12 touch compatibility.
10. `0010-touch-trusty-gpu-disable-hotpath-debug-and-sscd-bloat.patch` — `goog_touch_interface` disable debug kfifos + runtime `trace_0_enabled()` guarding balanced `ATRACE_BEGIN`/`ATRACE_END`; remove `preempt_disable/enable` in `trusty` `nop_work_func()`; disable `CONFIG_MALI_PIXEL_GPU_SSCD`.
11. `0011-lwis-i2c-avoid-dynamic-alloc-for-small-writes.patch` — 8 B CPU-only PIO stack buffer in `lwis_i2c.c` `i2c_write()`.
12. `0012-soc-google-vh-sched-pm-qos-acme-and-cpif-optimizations.patch` — `vh_sched` `task_runnable()` guard; `exynos_pm_qos` per-class `spin_lock_irqsave` (retaining `static exynos_plist_*`); `exynos-acme` thermal pressure race & post-CPUFreq EM registration; `cpif` `s5300`/`s5400` unpin CPU 2 workers & silence doorbell logspam (`tpmon` untouched).
13. `0013-pixel-drivers-fix-mfc-haptics-lwis-bms-usb-reg-bugs.patch` — 12 verified upstream bugfixes (`mfc`, `cs40l26`, `cs35l41`, `lwis_device_top`, `gvotable`, `google_charger`, `max77779_charger`, `google_ttf`, `eusb_repeater`, `slg51002-regulator`).
14. `0014-soc-google-cpupm-pcie-atomic-sicd-and-l1ss-optimizations.patch` — `exynos-cpupm` `ATOMIC_NOTIFIER_HEAD` (`cpuidle_metrics` intact); `pcie-exynos-rc` memoize `ep_l1ss_cap_off`, drop sleeping `clk_prepare()` under `spin_lock_irqsave`, downgrade PERST logs.
15. `0015-aoc-block-logging-and-debug-wakeup-services.patch` — Standalone reversible patch skipping wake-capable AoC `logging` and `debug` services.

### Automation & Tooling

- **`.github/workflows/release.yml` + `_build-pixel.yml`:** Scheduled on the 10th and 25th of each month at `04:27 UTC`, calling `scripts/check-upstream.sh` to deduplicate by canonical tag and `pixel_sha`, building both `shusky` and `caimito` with Kleaf, verifying via `scripts/verify-full-kernel.py` (unified full checks including `CONFIG_VMAP_STACK=y`, `debugfs` flattened DLKMs, and leaked `kernelsu.ko` checks), and publishing one atomic Release with 4 assets (`2` ZIPs + `2` `.zip.sha256`).
- **Release naming:** Tag `v<KVER>-<BRANCH>-<YYYYMMDD>` (appending `-b<run_number>` on `force_build`), archives `arise-pixel-kernel-{shusky,caimito}-<BRANCH>-<KVER>-<YYYYMMDD>.zip`.
- **Single-source manifests:** `packaging/tools.env` + `upstream.env` (CI checks `KSUN_TAG == KSUD_VERSION`).

### Developer On-Device Verification (Toybox / MSYS2)

```sh
MSYS_NO_PATHCONV=1 ./adb shell -T "su -c sh" <<'EOF'
uname -r
ls -la /vendor_dlkm/lib/modules/ftm5.ko /vendor_dlkm/lib/modules/syna_touch.ko 2>/dev/null
ps -AT -o PID,SCH,RTPRIO,NI,PSR,NAME | grep -E "dhd_dpc|eh_comp_thread"
grep eh /proc/interrupts
sysctl net.ipv4.tcp_congestion_control net.ipv4.tcp_available_congestion_control
cat /proc/sys/vm/watermark_boost_factor
getprop ro.boot.veritymode
ls /dev/acd-*
logcat -d | grep -iE "acd-logging|acd-debug|aocd" | tail -n 30 || echo "(none)"
EOF
```

### Verification Baseline

- Double-device verified on Pixel 8 Pro (`husky`, `CP4A`: `6.1.196-android14-11-g65e13a804097`, flat `ftm5.ko`, `eh_comp_thread` `SCH=1/RTPRIO=1`, `dhd_dpc` `SCH=0/NI=0/PSR=6`, `eh_compress` IRQ `177`, `bbr3`/`bbr`, `watermark_boost_factor=0`, `veritymode=enforcing`, `acd-logging`/`acd-debug` absent with 0 `aocd` retries, OrangeFox R12 touch OK) and Pixel 9 Pro XL (`komodo`, `CP4A`: `6.1.196-android14-11-g870683b17b7e`, flat `syna_touch.ko`, `eh_comp_thread` `SCH=1/RTPRIO=1`, `dhd_dpc` `SCH=0/NI=0/PSR=4`, `eh_compress` IRQ `189`, `bbr3`/`bbr`, `watermark_boost_factor=0`, `veritymode=enforcing`, `acd-logging`/`acd-debug` absent with 0 `aocd` retries, OrangeFox R12 touch OK).
- All 27 patch diff bodies verified byte-identical after renaming `common/{0003,0007,0009}` for release hygiene.
