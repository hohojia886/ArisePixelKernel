# ArisePixelKernel

[English](README.md) | [繁體中文](README_ZHT.md)

ArisePixelKernel 是專為執行原廠 Android 17 QPR2 的 Google Pixel 8 與 Pixel 9 系列打造的客製化全核心，主打更省電的待機表現、更低溫的日常使用體驗，以及更流暢的系統反應速度。所有必要內容都已整合成單一刷機檔，維持驗證開機開啟且不會清除資料。

完整的技術細節、修補檔清單、設計原因與開發者驗證指令，請參閱 [CHANGELOG_ZHT.md](CHANGELOG_ZHT.md)。

## 支援裝置

| 下載目標 | 支援機型 | 適用系統版本 |
|---|---|---|
| `shusky` | Pixel 8 / Pixel 8 Pro | Android 17 QPR2（`CP4A`） |
| `caimito` | Pixel 9 / Pixel 9 Pro / Pixel 9 Pro XL | Android 17 QPR2（`CP4A`） |

> [!WARNING]
> **刷入前請務必確認系統版本相符。** 請只將 `17-qpr2` 版本刷入已更新至 Android 17 QPR2（`CP4A`）的手機，並於操作前先備份重要資料。

## 主要特色

- **更省電、待機更涼爽** — 減少不必要的背景工作、除錯記錄與待機喚醒，讓手機在休眠時更加省電。
- **日常使用更滑順** — 最佳化記憶體壓縮、顯示、觸控、相機與無線網路處理流程，減少滑動與切換時的卡頓，同時保留 Google 原生 Android 17 的運作特性。
- **更快速穩定的網路** — 預設採用 Google **BBRv3**，在行動網路與 Wi-Fi 下兼顧傳輸速度與低延遲（仍保留其他常見選項供切換），並支援熱點分享所需的相關設定。
- **內建常用外接與網路儲存** — 直接支援 **NTFS** 檔案系統讀寫，以及連接 **SMB / Windows 網路芳鄰共用資料夾**。
- **單一壓縮檔安心刷入** — 一次同步更新所有對應內容，免清除資料、維持驗證開機開啟、寫入前自動備份原本的開機映像，並且完美相容 **OrangeFox Recovery** 解密畫面觸控。

## 安裝方式

1. 前往 [Releases](../../releases) 頁面**下載**對應機型的 ZIP 檔案：
   - Pixel 8 / Pixel 8 Pro → `arise-pixel-kernel-shusky-...zip`
   - Pixel 9 / Pixel 9 Pro / Pixel 9 Pro XL → `arise-pixel-kernel-caimito-...zip`
2. 使用 **Kernel Flasher**（需已 Root）或 **OrangeFox Recovery** 直接**刷入**這一個 ZIP 檔。
3. **重新開機**即可進入系統。

### Root 相容說明

- **已經安裝 KernelSU-Next（LKM 模式）：** 不需要額外動作，刷入時會自動原地更新成對應新核心的版本。
- **正在使用 Magisk：** 會自動偵測並保留原狀，不會覆蓋。
- **尚未 Root（僅限 OrangeFox Recovery 環境）：** 在未 Root 狀態下無法使用 Kernel Flasher，只能透過 **OrangeFox Recovery** 刷入本核心，且預設會維持未 Root。如果想在刷入核心的同時一併取得 KernelSU-Next Root，只要先將對應當月版本的原廠 `init_boot.img` 放到 `/sdcard/init_boot.img` 或 `/sdcard/Download/init_boot.img`，在 OrangeFox Recovery 刷入本核心時就會自動修補並刷入，且**不會刪除**你的原始檔案。若不小心遺留舊月份的 `init_boot.img`，刷入時會在修改任何分區前自動安全中止。
- **需要手動取得 `kernelsu.ko`？** 一般人基本完全用不到，因為刷機時已經自動處理好了；如果未來有需要手動修補 `init_boot.img`，直接解壓縮下載的刷機 ZIP 檔就能在裡面拿到對應的 `kernelsu.ko`。

## 每月系統更新與還原原廠

因為本核心會維持驗證開機開啟，每月安裝 Google 官方系統更新時，請使用 **Factory Image（移除 `-w` 參數以保留資料）** 或 **Full OTA**，完成後再重新刷入對應版本的 ArisePixelKernel ZIP。（若需一併補回 Root，先把當月原廠 `init_boot.img` 放到 `/sdcard/Download/` 再刷即可。）

如需完全恢復原廠核心，可套用同版本的 Full OTA / 移除 `-w` 的 Factory Image，或是從對應版本的 Google Factory Image（解開裡面的 `image-*.zip`）取出原廠映像檔，透過 `fastboot` 依序刷回所有修改過的分區（**請勿加上** `--disable-verity` 或 `--disable-verification`）：

```sh
# 1. 進入 bootloader 模式，刷回一般分區
adb reboot bootloader
fastboot flash boot boot.img
fastboot flash vendor_kernel_boot vendor_kernel_boot.img
fastboot flash dtbo dtbo.img
fastboot flash vbmeta vbmeta.img
fastboot flash vbmeta_system vbmeta_system.img
# 選用：若有使用或想清除 KernelSU-Next，一併刷回原廠 init_boot
fastboot flash init_boot init_boot.img

# 2. 切換至 fastbootd（vendor_dlkm 與 system_dlkm 為動態邏輯分區，必須在 fastbootd 刷入）
fastboot reboot fastboot
fastboot flash vendor_dlkm vendor_dlkm.img
fastboot flash system_dlkm system_dlkm.img
fastboot reboot
```

## 分支規劃與自動發布

- **分支對應系統版本：** 每個分支對應一個 Android QPR 版本，目前 `17-qpr2` 對應 Android 17 QPR2。未來上游推出新版本（例如 `17-qpr3`）時，會另外建立專屬分支。
- **自動檢查與發布：** GitHub Actions 會於**每月 10 號與 25 號 `04:27 UTC`** 自動檢查上游 GrapheneOS 是否有新的正式核心標籤；若有更新，會在雙機皆編譯並驗證通過後自動發布新版本。
- **手動建置：** 隨時可至 GitHub Actions 分頁手動觸發 **ArisePixelKernel Release** 工作流程；詳細來源鎖定與流程說明請見 [CHANGELOG_ZHT.md](CHANGELOG_ZHT.md)。

## 引用與致謝

ArisePixelKernel 建構於許多優秀開源專案與開發者的成果之上，特此致謝：

- **[GrapheneOS](https://gitlab.com/grapheneos/kernel_pixel_6.1)**（`kernel_pixel_6.1` 與 [kernel_common-6.1](https://github.com/GrapheneOS/kernel_common-6.1)）— 提供上游 Pixel 核心原始碼、驅動更新與安全性維護基礎。
- **Sultan Alsawaf（[kerneltoast](https://github.com/kerneltoast/android_kernel_google_tensynos)）** — 提供 Tensor 平台多項最佳化靈感與驅動修正，涵蓋記憶體壓縮、Wi-Fi、顯示 / GPU、儲存、電源管理與多項錯誤修復。
- **[DespairFactor](https://github.com/DespairFactor/gs/tree/p9)** — 提供 Tensor 調校參考方向。
- **Google / AOSP 與 Linux 核心貢獻者** — 提供 [Android Common Kernel](https://android.googlesource.com/kernel/common)、Kleaf 建置系統、**[Google BBR / BBRv3](https://github.com/google/bbr)**、Paragon **NTFS3** 與 **SMB / CIFS** 驅動程式。
- **[KernelSU-Next](https://github.com/KernelSU-Next/KernelSU-Next)** 與 **tiann（[KernelSU](https://github.com/tiann/KernelSU)）** — 提供 LKM Root 支援與 `ksud` 映像修補工具。
- **osm0sis（[AnyKernel3](https://github.com/osm0sis/AnyKernel3)）** — 提供靈活可靠的刷機 ZIP 安裝框架。
- **capntrips（[KernelFlasher](https://github.com/capntrips/KernelFlasher)）** — 提供 Android 核心刷寫工具與支援維持驗證開機刷入的靜態公用程式。
- **topjohnwu（[Magisk](https://github.com/topjohnwu/Magisk)）** — 提供 `magiskboot`、`busybox` 與開機映像處理工具。
- **[OrangeFox Recovery Project](https://orangefox.download/)** — 開源客製化 Recovery 專案。
- **[leegarchat/twrp_device_google_pixels](https://github.com/leegarchat/twrp_device_google_pixels)** — Tensor Pixel 通用 OrangeFox R12 Recovery 與其 `vendor_dlkm` 觸控模組載入架構，協助本專案完成 Recovery 觸控相容修正。
- **Google Antigravity** — 協助核心修補、驗證腳本、CI 自動化與文件整理的 AI 程式開發助理。

## 免責聲明

本專案為非官方社群客製核心，與 Google 無關且未受其背書。修改裝置韌體具有一定風險，操作前請務必備份重要資料與原廠映像檔。

## 授權條款

本儲存庫與核心修補檔採用 GNU General Public License v2.0（`GPL-2.0`）授權，詳見 [LICENSE](LICENSE)。所有引用之開源專案與工具皆保留其原始授權條款。
