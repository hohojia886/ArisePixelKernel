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

## [2026-12-31] 升級 KernelSU-Next v3.5.0、Magisk v31.1 與打包／CI 強化

### 摘要

將獨立樹外建置的 **KernelSU-Next LKM 與 `ksud` 由 `v3.4.2` 升級至 `v3.5.0`**（於 Kleaf `BUILD.bazel` 補上 `preinit/blob.S` 所需的 `**/*.S`），將 Magisk 打包工具由預覽版 `v31.0` 升級至穩定版 **`v31.1`**，並強化上游標籤分頁、`init_boot` 安全修補層級防呆、Release Notes 自動摘錄、CI 靜態檢查、排程失敗通知與 P1–P4 / TEO KMI 防回歸驗證。

### 變更內容

#### `upstream.env` 與 `packaging/tools.env`
- **KernelSU-Next `v3.4.2` → `v3.5.0`：**
  - `KSUN_SHA`：`11c5ff88ed5da6dde1ffef055335352a37c36ae6`
  - `KSUD_ARM64_SHA256`：`05a4ba16c81a52253bbcfcfb6787aa1a225d6f1fb58450dc57447893557ac647`
  - `KSUD_X64_SHA256`：`63a46303c90a39b7588eecd3dbb53c48232d3015d08650c7b2072e6b82981247`
- **Magisk `v31.0` → `v31.1`（穩定版）：**
  - `MAGISK_SHA256`：`89cefac0a318afa39fb3880c45c87b036c05bc1ebf02a7a715b7f8d7c26ac6e7`（擷取 `magiskboot`、`busybox`、`magiskpolicy`）。
- 移除 `upstream.env` 中未使用的 `COMMON_KERNEL_BRANCH`、`EXPECTED_KVER` 與 `KMAJOR`（核心版本改由 `scripts/check-upstream.sh` 動態解析）。

#### `packaging/anykernel.sh.in`
- 優先檢查目前系統的 `init_boot`，並從 `magiskboot unpack -h` 的 `header` 解析 `os_version=` 與 `os_patch_level=`。
- Priority 1 偵測到使用者放在 `/sdcard` 或 `/sdcard/Download` 的 `init_boot.img` 時，會比對其 Android 版本與安全性修補層級是否與手機現行分區相符；若不一致，於寫入任何分區前直接安全中止，避免誤刷舊月份的 `init_boot.img`。
- 除每次刷入前備份 `*-before.img` 外，首次刷機另行保留 `boot-stock.img` 與（若原本為未修改原廠）`init_boot-stock.img`。

#### `scripts/`
- **`scripts/check-upstream.sh`：** 新增 `fetch_all_tags()` 追蹤 GitLab `X-Next-Page` 分頁（避免未來標籤超過 100 個時遺漏）。
- **`scripts/apply-patches.sh`：** 於 `git am --3way` 失敗或套用後工作樹髒污時輸出 GitHub Actions `::error::` 標註（維持 `--ignore-submodules=all`）。
- **`scripts/preflight-device-check.sh`：** 唯讀分區大小查詢新增 `init_boot`。
- **`scripts/verify-full-kernel.py`：** `GITHUB_ACTIONS=true` 時由 `fail()` 輸出 `::error::` 標註；新增 `--write-krel` 將已驗證的 `kernel.release` 傳回 CI；新增 `verify_power_pack_and_kmi()` 檢查 P1–P4 原始碼特徵與 `Module.symvers`/`vmlinux.symvers` 內的 `teo_cpu_get_util_threshold`、`teo_cpu_set_util_threshold` 匯出；並於 `anykernel.sh` 斷言 `os_patch_level=`、`Security patch mismatch:` 與 `boot-stock.img`。

#### `.github/workflows/`
- **`_build-pixel.yml`：** 產生的 KernelSU-Next `BUILD.bazel` `srcs` 加入 `"**/*.S"` 以支援 `v3.5.0` 的 `preinit/blob.S`；改用 `--write-krel`；`-bN` 強制建置版標題補上 `· bN` 後綴區分；自動擷取最新 `CHANGELOG.md` 標題與 `### Summary`（另支援選填 `release_notes` 輸入）放進 Release 內文；於 Root 說明與 Build Metadata 明確註記 `KernelSU-Next v3.5.0 (LKM)`；新增 `notify_failure` job 於排程失敗時自動開啟或回覆追蹤 Issue。
- **`release.yml`：** 新增 `issues: write` 權限與選填 `release_notes` 手動觸發輸入。
- **`ci-lint.yml`（新增）：** 於 `push`／`pull_request` 快速檢查 `bash -n`、`shellcheck -S warning -x`、虛擬渲染 `anykernel.sh` 語法、`py_compile`、工具清單完整性（`KSUN_TAG == KSUD_VERSION`）、修補檔編號／標頭／尾端空白，以及文件僅使用 UTC 的規範。

### 驗證紀錄

- 已實測 `KernelSU-Next v3.5.0` `ksud` 搭配 `Magisk v31.1` `magiskboot` 通過 `verify_ksud_init_boot_patch()`（含原廠修補與原地重修補），並確認完整保留 `os_version=17.0.0`、`os_patch_level=2026-12` 標頭。
- 本地驗證項目：`shellcheck`、`bash -n`、`py_compile`、`check-upstream.sh`（`latest_tag` 與 `pinned`）、Release Notes 摘錄測試、`anykernel.sh` 版本不符防呆測試、`verify_power_pack_and_kmi()` 模擬測試與 `git diff --check`。

---

## [2026-12-30] 極致省電最佳化組合（P1–P4）

### 摘要

新增 4 個可獨立回退的省電最佳化修補檔（`2` common + `2` pixel；**總計 31 個**：`14` common + `17` pixel），涵蓋降低主動耗電、提升深度休眠效率、減少背景喚醒與消除熱路徑額外開銷，同時完整保留 `vh_sched` KMI 相容性與 `CONFIG_VMAP_STACK=y`。

### 變更內容

#### `patches/common/`（共 `14` 個）
- **`0013-cpuidle-optimize-teo-governor-and-idle-entry-resched-check.patch`（P3 — Common）：**
  - `include/linux/cpuidle.h`：移除 `__CPU_PM_CPU_IDLE_ENTER()` 巨集內的提早 `return idx;`，並在 `unlikely(need_resched())` 時直接中止進入深層休眠（未新增 `<linux/sched.h>`）。
  - `drivers/cpuidle/governors/teo.c`：回補 Linux 6.3–6.6 主線 TEO 最佳化（移除預先呼叫 `tick_nohz_get_sleep_length()`、提早返回時不誤停 tick、新增 `tick_hits` 統計、移除 `recent` 攔截指標、修正不存在的攔截計數），並移除會讓 2 狀態 Pixel CPU 在 PELT util > `1.56%` 時卡在 WFI 的 `cpu_data->utilized` 啟發式。**嚴格保留 `teo_cpu_get_util_threshold()`、`teo_cpu_set_util_threshold()` 與 `util_threshold` 以維護 `vh_sched` KMI 相容性。**
- **`0014-mm-optimize-list-lru-count-and-extend-dirty-writeback-interval.patch`（P4 — Common）：**
  - `mm/list_lru.c`：於 `list_lru_count_one()` 在 `!list_lru_memcg_aware(lru) || idx < 0` 時跳過 `rcu_read_lock()`／`rcu_read_unlock()` 與 `xa_load()`（在 `CONFIG_MEMCG=y` 下同樣有效）。
  - `mm/page-writeback.c`：將預設 `dirty_writeback_interval` 由 `5 * 100`（`5` 秒）延長為 `15 * 100`（`15` 秒；仍可透過 `/proc/sys/vm/dirty_writeback_centisecs` 動態調整）。

#### `patches/pixel/`（共 `17` 個）
- **`0016-radio-cpif-block-tpmon-cpu-int-mif-frequency-boosts.patch`（P1 — Pixel）：**
  - `private/google-modules/radio/samsung/{s5300,s5400}/cpif_tp_monitor.c`：參考 Sultan `f7d268ed14`／`6cfc88406c`，於 `tpmon_parse_dt()` 略過註冊 `TPMON_TARGET_{MIF,INT_FREQ,CPU_CL0,CPU_CL1,CPU_CL2}{,_MAX}` 頻率提升項目，免改 DTBO 且保留 RPS、GRO、PCIe 省電、IRQ affinity 與 BTS 目標。
- **`0017-soc-google-sched-pixel-prefer-lower-opp-and-fix-mct-double-stop.patch`（P2 + P3 — Pixel）：**
  - `private/google-modules/soc/gs/drivers/soc/google/vh/kernel/sched/cpufreq_gov.c`：於 `get_next_freq()` 夾限後的原始目標頻率僅高於下一階 OPP 不到升頻間距 `15%` 時優先停留在較低 OPP（含 `policy->freq_table`、`idx >= 0`、無號數下溢與除零防護，無新增 KMI 匯出）。
  - `private/google-modules/soc/gs/drivers/clocksource/exynos_mct.c`：移除 `exynos4_mct_tick_isr()` 中在無條件呼叫前重複的條件式 `exynos4_mct_tick_stop(mevt, 0)`（Sultan `446b141e0a`）。

### 設計理由與保留項目

- **未使用 `BUILD_BUG_ON(MAX_TPMON_TARGET != ...)`：** 避免與上游 enum 總數強耦合，直接以 `switch` 明確過濾 10 項 CPU/INT/MIF 目標。
- **超大核上限（P5）交由使用者空間控管：** 不寫死於核心內，已 Root 使用者可透過 Tasker／MacroDroid 依場景動態調整 `scaling_max_freq`（`shusky` 為 `policy8`、`caimito` 為 `policy7`）。
- **`README.md` / `README_ZHT.md` 維持不變：** 持續以一般使用者容易閱讀的說明為主。

### 開發者實機驗證補充指令（Toybox / MSYS2）

```sh
MSYS_NO_PATHCONV=1 ./adb shell -T "su -c sh" <<'EOF'
cat /proc/sys/vm/dirty_writeback_centisecs
dmesg | grep -iE 'tpmon|cpif_tpmon' | tail -n 30 || echo "(無相關 log)"
EOF
```

預期結果：`dirty_writeback_centisecs` 顯示 `1500`，且 `dmesg` 不再出現 CPU/INT/MIF `tpmon` 升頻項目。

### 驗證紀錄

- 全部 `14` 個 `patches/common/*.patch` 與 `17` 個 `patches/pixel/*.patch` 皆已透過 `git am --3way` 乾淨套用至鎖定的 GrapheneOS 上游 `23ac7980cc59f8953593688735f2dee4df035509` 與 `dfa8e70a254bd49b2570413531243d4fbde07dc6`，並通過 `git diff --check`。
- 已確認 `teo.c` 保留 `EXPORT_SYMBOL_GPL(teo_cpu_get_util_threshold)`／`EXPORT_SYMBOL_GPL(teo_cpu_set_util_threshold)` 且無 `recent_idx`／`utilized` 殘留。
- CI run `52749365224` 建置成功（`26m52s`），已發布 Release `v6.1.196-17-qpr2-20261226-b2`（`shusky` ZIP `sha256:d7159dfd302300f4e1231517e9a71d990409f9c1bc5c15104787d1f9c7f78b96`、`caimito` ZIP `sha256:eaa826b361ff1444f619ef8febab37660d8e049e46dff5be48732ce75bf22bd7`）。
- 已於 Pixel 9 Pro XL（`komodo`，`6.1.196-android14-11-g42a2b53b7d2f`）實測通過：扁平 `syna_touch.ko`（`567080` B）、`eh_comp_thread` `SCH=1/RTPRIO=1/PSR=0`、`dhd_dpc` `SCH=0/PSR=1`、`eh_compress` IRQ `189`（`15472`）、`eh_error` `0`、`bbr3`/`bbr`、`watermark_boost_factor=0`、`dirty_writeback_centisecs=1500`、`veritymode=enforcing`、`tpmon` 僅保留 RPS/GRO/PCIE_LP=1/IRQ_0（無 CPU/INT/MIF 升頻）、53 個 `/dev/acd-*` 節點且無 `acd-logging`/`acd-debug`、僅正常 `AHal::AocDspModeAdapter` 日誌、OrangeFox R12 觸控正常。Pixel 8 Pro（`husky`）待實測。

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
