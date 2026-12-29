# 變更紀錄（Changelog）

[English](CHANGELOG.md) | 繁體中文

本檔案記錄 `ArisePixelKernel` 的技術架構、非顯性設計不變原則、完整修補檔清單、版本歷史與開發者驗證指令。一般使用者的安裝與日常說明請參閱 [README_ZHT.md](README_ZHT.md)。

---

## 維護規範

日後進行任何非瑣碎變更時，請於「**專案不變原則與非顯性設計決策**」下方以倒序新增日期區塊（`## [YYYY-MM-DD] <簡短標題>`），並包含：

- **摘要（Summary）** — 以 1–3 句話說明改動與目的。
- **變更內容（Changes）** — 依 `patches/`、`scripts/`、`packaging/`、`.github/workflows/` 與文件分組，列出精確檔名、符號／組態、上游 SHA 與校驗值。
- **設計理由與不採納方案（Rationale & Rejected Ideas）** — 記錄重要權衡與已證實應避開的陷阱。
- **驗證紀錄（Verification）** — 實際執行的本地檢查、CI run 連結與實機驗證結果。

請維持英文版 [CHANGELOG.md](CHANGELOG.md) 與本檔 [CHANGELOG_ZHT.md](CHANGELOG_ZHT.md) 內容同步。

---

## 專案不變原則與非顯性設計決策

修改修補檔、組態、打包腳本或 CI 工作流程前，請維持或有意識地重新評估下列原則：

1. **全核心 5 分區範圍與維持 `dm-verity` 開啟**
   - 將 5 個核心相關分區（`boot`、`dtbo`、`vendor_kernel_boot`、`vendor_dlkm`、`system_dlkm`）打包為單一純 64 位元 arm64 AnyKernel3 ZIP，並維持 `dm-verity` 開啟且免清除資料。
   - **寫入任何分區前**先確認 `init_boot` 狀態（使用使用者放置的映像或原地更新既有 KernelSU-Next LKM，並保留 Magisk 與未 Root 的原廠狀態）。

2. **`CONFIG_VMAP_STACK=y` 安全性**
   - `scripts/verify-full-kernel.py` 強制斷言 `CONFIG_VMAP_STACK=y`。禁止將核心堆疊緩衝區傳遞給 DMA、scatterlist 或 `virt_to_page()`（因此 `fs/f2fs/dir.c` 的 `fname_decrypt()` 刻意維持不動）。`patches/common/0011` 與 `patches/pixel/0011` 的小型堆疊緩衝區皆已核實為純 CPU 操作（`i2c-exynos5` 與 `i2c-acpm` 皆為純 PIO）。

3. **`lib/plist.c` 未匯出符號**
   - GKI `6.1` 的 `lib/plist.c` 未匯出任何符號。因此 `exynos_pm_qos.ko`（`patches/pixel/0012`）在移除全域 `exynos_pm_qos_lock` rwlock 並改用 per-class `spin_lock_irqsave(&c->lock, flags)` 後，仍必須保留 `static exynos_plist_{add,del}()`。

4. **OrangeFox R12 扁平化 DLKM 結構（`patches/pixel/0009`）**
   - OrangeFox R12 的 `ko-fetch`（`leegarchat/twrp_device_google_pixels`）限制搜尋深度 `<= 3`，無法讀取 Kleaf 預設的 `/lib/modules/<krel>/...` 巢狀目錄，導致解密畫面觸控失效。
   - `patches/pixel/0009` 啟用 `build_{system,vendor}_dlkm_flatten`，透過 `mktemp -d` 於 `${staging_dir}` 外組裝扁平 `*.ko`、重寫後的 `modules.dep`／`modules.load` 與 `/etc/init.insmod.{husky,komodo}.cfg`。`scripts/verify-full-kernel.py` 會透過 `debugfs` 強制檢查兩份扁平化 ext4 映像（0 子目錄、尾部 `AVBf`、12 個 Recovery 觸控／震動 `.ko`、且無已精簡的測試模組）。

5. **刻意排除的項目**
   - **SBalance 中斷平衡：** Kleaf 在不同 SoC（`zuma` vs `zumapro` 核心遮罩不同）共用同一顆 `common/ack` `vmlinux`，且上游版本缺少 `!irqd_affinity_is_managed()` 保護，因此永久跳過。
   - **`PM_QOS_REQ_AFFINE_IRQ`（`6021dfd671`）：** 自 Emerald Hill（`patches/pixel/0006`）排除以避免深度休眠退化。
   - **內建 `CONFIG_KSU` / `SUSFS` / `SCHED_BORE` / `NET_SCH_CAKE`：** 由 `scripts/verify-full-kernel.py` 強制禁止。`KernelSU-Next` 僅以獨立樹外 Kleaf `kernel_module`（`//private/arise-modules/kernelsu:kernelsu`）建置，且嚴禁混入任何 DLKM 映像。
   - **`CONFIG_TCP_CONG_BBR=y`：** 刻意保留供手動切換（預設 `bbr3` 與 `fq`）。
   - **獨立 `patches/pixel/0015`（阻擋 AoC `logging`/`debug` 喚醒服務）：** 單獨拆分方便未來若新版 Android `aocd` 出現重試時一鍵回退。

6. **工具鏈、儲存庫與 CI 規範**
   - **Git SHA-256 物件格式：** `actions/checkout` 必須鎖定 `v7` 以上（`3d3c42e5...`，`v7.0.1`）。
   - **Kleaf 參數：** 維持 `--config=stamp --config=fast --lto=thin --disable_slab_canary --nokmi_symbol_list_strict_mode --nokmi_symbol_list_violations_check`（`--lto=full` 會超出 16 GB runner 記憶體）。
   - **`scripts/apply-patches.sh`：** 必須保留 `--ignore-submodules=all`，因套用 `patches/common` 會推進 `kernel_pixel_6.1` 內嵌的 `common/ack` gitlink。
   - **單一工具鎖定清單：** 所有打包、刷寫與驗證工具的 URL 與 SHA-256 集中於 `packaging/tools.env`，由 `packaging/make-zip.sh`、`scripts/preflight-device-check.sh` 與 `.github/workflows/_build-pixel.yml` 共用。
   - **動態上游偵測：** `scripts/check-upstream.sh` 會尋找 `PIXEL_KERNEL_BRANCH` 上最新帶有 `YYYYMMDDNN` tag 的 commit（同 commit 有多個 OS tag 時取最早者避免重複建置），解析對應的 `common/ack` SHA 並從 `Makefile` 動態讀取核心版本號。
   - **發布政策：** 雙機全綠才合併發布 1 個 GitHub Release（`2` ZIP + `2` `.zip.sha256` = `4` 個檔案；獨立 `kernelsu-*.ko` 留在 Actions Artifact）。

---

## [2026-12-28] 正式初版（`v6.1.196-17-qpr2-20261226`）

### 摘要

於 `17-qpr2` 分支建立乾淨單一初始 commit 作為正式版起點（取代開發期 `main` 歷史），完整整合 Android 17 QPR2 全核心相容性、雙模式自動 `KernelSU-Next v3.4.2` LKM 修補、OrangeFox R12 扁平化 DLKM 映像、27 個已雙機實測的修補檔、集中化工具鎖定檔，以及每月 10 號／25 號自動監控與發布工作流程。

### 上游與工具鎖定版本

- **`kernel_pixel_6.1`：** `17-qpr2` tag `2026122600`（`dfa8e70a254bd49b2570413531243d4fbde07dc6`）
- **`kernel_common-6.1`：** `23ac7980cc59f8953593688735f2dee4df035509`（Linux `6.1.196`，KMI `android14-6.1`）
- **`KernelSU-Next`：** `v3.4.2`（`4c706b5938665866ebe16944a481a7b91e3396af`）
- **打包與驗證工具（`packaging/tools.env`）：** `AnyKernel3`（`41f04bdb4ee3`）、`Magisk v31.0`、`ksud v3.4.2`（`aarch64` + `x86_64`）、`httools_static v3.2.0`、`lptools_static v20220825`、`fec_static v12.0.0_r12`、`snapshotupdater_static v1.0.2`。

### 完整修補檔清單（共 27 個：`12` common + `15` pixel）

#### `patches/common/`
1. `0001-stock-rom-align-grapheneos-hardening-and-module-sig.patch` — 對齊 GrapheneOS 強化與模組簽章設定以相容原廠系統。
2. `0002-net-tcp-add-native-BBRv3-with-enlarged-ICSK_CA_PRIV_SIZE.patch` — 內建原生 Google BBRv3 與加大的 `ICSK_CA_PRIV_SIZE`。
3. `0003-arm64-gki_defconfig-enable-bbr3-fq-ntfs3-cifs-and-power-defaults.patch` — 預設 `bbr3`（保留 `bbr`/`westwood`/`cubic`/`reno`）、預設 `fq` qdisc、TTL/HL、內建 `NTFS3`（LZX/XPRESS）與 `CIFS`、`WQ_POWER_EFFICIENT_DEFAULT=y`、`KFENCE_DEFERRABLE=y`。
4. `0004-kernel-optimize-tcp-idle-and-vmstat-defaults.patch` — `tcp_slow_start_after_idle=0`、`vm.stat_interval=5`。
5. `0005-selinux-revert-grapheneos-flags-for-stock-rom-compat.patch` — 還原 GrapheneOS `grapheneos_flags`／`zygote_next` SELinux 需求以確保原廠 Android 正常開機。
6. `0006-stock-rom-restore-remaining-aosp-gki-defconfig.patch` — 還原其餘 AOSP `gki_defconfig` 預設值（關閉 `ARM64_BTI_KERNEL`、啟用 `UNWIND_PATCH_PAC_INTO_SCS`、`HIBERNATION`、`BINFMT_MISC`）。
7. `0007-arm64-gki_defconfig-enable-rcu-lazy-default-and-disable-schedstats.patch` — 預設啟用 `RCU_LAZY` 並關閉 `SCHEDSTATS`（保留 `FTRACE` 與 `BPF_SYSCALL`）。
8. `0008-arm64-makefile-tune-o2-for-armv8-5-tensor-g3-g4.patch` — ARMv8.5-A（`cortex-a715`，Tensor G3/G4）`-O2` 編譯最佳化。
9. `0009-mm-sched-disable-watermark-boost-and-export-idle-completion.patch` — `watermark_boost_factor=0`、匯出 `wait_for_completion_idle_timeout()` 與 5 個 `android/abi_gki_aarch64_pixel` KMI 符號（保留 `fs/f2fs/dir.c` 不動以維護 `VMAP_STACK=y`）。
10. `0010-android-hotpath-uid-sys-stats-rt-mutex-and-binder-debug.patch` — `uid_sys_stats` 改用 `rt_mutex`，並於非 `DEBUG` 模式將 `binder_debug`/`binder_user_error` 轉為 stub。
11. `0011-mm-fs-selinux-eliminate-hotpath-micro-allocations.patch` — 於 `kernfs`、SELinux（`services.c`/`hooks.c`）、`prctl_set_vma` 與 `drm_bridge` 改用純 CPU、`VMAP_STACK` 安全的堆疊緩衝區。
12. `0012-sched-rcu-media-mainline-pelt-misfit-idle-and-vb2-fixes.patch` — 回補 `asym_cap_list` RCU 匯出、`max_allowed_capacity`、`migrate_misfit` 間隔修正、PELT `task_runnable()`、`se_weight()`、移除 `do_idle()` 多餘 `rmb()`、`WQ_UNBOUND` RCU GP workqueue 與 `vb2_buffer_done()` `wake_up_sync()`。

#### `patches/pixel/`
1. `0001-wlan-bcmdhd-use-sched-normal-dhd-dpc-kthread-off-prime-core.patch` — `bcm4398`/`bcm4390` `dhd_dpc` 改為 `SCHED_NORMAL` kthread 並避開超大核。
2. `0002-soc-google-bts-fix-bw-vote-locking-and-use-rt-mutex.patch` — 修正 `exynos-bts` 頻寬競態並改用 `rt_mutex`。
3. `0003-pixel-drivers-trim-leaf-test-modules-and-noisy-loggers.patch` — 靜音熱路徑日誌並精簡 4 個零匯出葉節點測試模組。
4. `0004-display-gpu-disable-debug-irqs-busywait-gator-and-improve-dvfs.patch` — 關閉顯示除錯中斷／忙等與 Mali Gator 追蹤，改善 GPU DVFS 取樣。
5. `0005-wlan-bcmdhd-disable-lb-txp-reduce-wakelocks-and-fix-leaks.patch` — 關閉平行 TX tasklet（`lb_txp`）、縮短 Wi-Fi 喚醒鎖並修復洩漏。
6. `0006-soc-google-eh-zcomp-irq-driven-unlimited-fifo-and-rt-comp-thread.patch` — 中斷驅動 Emerald Hill 硬體 ZRAM（`zuma`/`zumapro.dtsi` 10 組 IRQ、4096 頁硬體 FIFO、零配置軟體 FIFO、`SCHED_FIFO` prio 1 `eh_comp_thread`，不含 `PM_QOS_REQ_AFFINE_IRQ`）。
7. `0007-scsi-ufs-disable-exynos-dbg-and-hotpath-cmd-logging.patch` — 關閉 `exynos-dbg` 與 UFS 熱路徑指令記錄。
8. `0008-soc-google-acpm-dvfs-async-dsu-bci-and-sugov-amend-freq.patch` — 非同步 DSU/BCI 更新、移除 `sched_clock`，以及 `sugov` amend-freq 最佳化。
9. `0009-build-kleaf-enable-flattened-vendor-and-system-dlkm-images.patch` — 產出扁平化原廠結構的 `vendor_dlkm.flatten.img` 與 `system_dlkm.flatten.ext4.img`，修復 OrangeFox R12 觸控相容。
10. `0010-touch-trusty-gpu-disable-hotpath-debug-and-sscd-bloat.patch` — `goog_touch_interface` 關閉除錯 kfifo 並以動態 `trace_0_enabled()` 平衡 `ATRACE_BEGIN`/`ATRACE_END`；移除 `trusty` `nop_work_func()` 的 `preempt_disable/enable`；關閉 `CONFIG_MALI_PIXEL_GPU_SSCD`。
11. `0011-lwis-i2c-avoid-dynamic-alloc-for-small-writes.patch` — `lwis_i2c.c` `i2c_write()` 8 B 純 CPU PIO 堆疊緩衝區。
12. `0012-soc-google-vh-sched-pm-qos-acme-and-cpif-optimizations.patch` — `vh_sched` 補上 `task_runnable()`；`exynos_pm_qos` 改 per-class `spin_lock_irqsave`（保留 `static exynos_plist_*`）；`exynos-acme` 修正 thermal pressure race 與 EM 註冊時序；`cpif` `s5300`/`s5400` 解除 CPU 2 綁定並降噪（保留 `tpmon`）。
13. `0013-pixel-drivers-fix-mfc-haptics-lwis-bms-usb-reg-bugs.patch` — 12 項經核實未修復的驅動缺陷（`mfc`、`cs40l26`、`cs35l41`、`lwis_device_top`、`gvotable`、`google_charger`、`max77779_charger`、`google_ttf`、`eusb_repeater`、`slg51002-regulator`）。
14. `0014-soc-google-cpupm-pcie-atomic-sicd-and-l1ss-optimizations.patch` — `exynos-cpupm` 改 `ATOMIC_NOTIFIER_HEAD`（保留 `cpuidle_metrics`）；`pcie-exynos-rc` 快取 `ep_l1ss_cap_off`、移除鎖內 `clk_prepare()` 並降級 PERST 日誌。
15. `0015-aoc-block-logging-and-debug-wakeup-services.patch` — 獨立可回退修補檔，略過可喚醒 AP 的 AoC `logging` 與 `debug` 診斷服務。

### 自動化與工具

- **`.github/workflows/release.yml` + `_build-pixel.yml`：** 每月 10 號與 25 號 `04:27 UTC` 排程執行，透過 `scripts/check-upstream.sh` 以 canonical tag 與 `pixel_sha` 去重，雙機 Kleaf 建置並經 `scripts/verify-full-kernel.py` 全項驗證（含 `CONFIG_VMAP_STACK=y`、`debugfs` 扁平化 DLKM、以及防 `kernelsu.ko` 外洩檢查）後，原子發布含 4 個檔案（`2` ZIP + `2` `.zip.sha256`）的 GitHub Release。
- **命名規則：** Tag `v<KVER>-<BRANCH>-<YYYYMMDD>`（`force_build` 時加 `-b<run_number>`），檔案名稱 `arise-pixel-kernel-{shusky,caimito}-<BRANCH>-<KVER>-<YYYYMMDD>.zip`。
- **單一鎖定清單：** `packaging/tools.env` + `upstream.env`（CI 強制檢查 `KSUN_TAG == KSUD_VERSION`）。

### 開發者實機驗證指令（Toybox / MSYS2）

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
logcat -d | grep -iE "acd-logging|acd-debug|aocd" | tail -n 30 || echo "(無相關 log)"
EOF
```

### 驗證基準

- 已於雙機實測通過：Pixel 8 Pro（`husky`，`CP4A`：`6.1.196-android14-11-g65e13a804097`、扁平 `ftm5.ko`、`eh_comp_thread` `SCH=1/RTPRIO=1`、`dhd_dpc` `SCH=0/NI=0/PSR=6`、`eh_compress` IRQ `177`、`bbr3`/`bbr`、`watermark_boost_factor=0`、`veritymode=enforcing`、無 `acd-logging`/`acd-debug` 且 0 筆 `aocd` 重試、OrangeFox R12 觸控正常）與 Pixel 9 Pro XL（`komodo`，`CP4A`：`6.1.196-android14-11-g870683b17b7e`、扁平 `syna_touch.ko`、`eh_comp_thread` `SCH=1/RTPRIO=1`、`dhd_dpc` `SCH=0/NI=0/PSR=4`、`eh_compress` IRQ `189`、`bbr3`/`bbr`、`watermark_boost_factor=0`、`veritymode=enforcing`、無 `acd-logging`/`acd-debug` 且 0 筆 `aocd` 重試、OrangeFox R12 觸控正常）。
- 重新命名 `common/{0003,0007,0009}` 後，27 個修補檔的 diff 主體已全部通過 SHA-256 位元組一致性驗證。
