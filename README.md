# ArisePixelKernel

[English](README.md) | [繁體中文](README_ZHT.md)

ArisePixelKernel is a custom full kernel for Google Pixel 8 and Pixel 9 series phones running Stock Android 17 QPR2. It is designed to deliver cooler standby, longer battery life, and smoother everyday responsiveness — packaged into one simple ZIP that keeps verified boot enabled and does not wipe your data.

For full technical details, patch lists, design notes, and developer verification commands, see [CHANGELOG.md](CHANGELOG.md).

## Supported Devices

| Download Target | Models | Required System |
|---|---|---|
| `shusky` | Pixel 8 / Pixel 8 Pro | Android 17 QPR2 (`CP4A`) |
| `caimito` | Pixel 9 / Pixel 9 Pro / Pixel 9 Pro XL | Android 17 QPR2 (`CP4A`) |

> [!WARNING]
> **Match your Android version before flashing.** Only install a `17-qpr2` build on a Pixel already running Android 17 QPR2 (`CP4A`). Always back up important data before modifying your phone.

## Highlights

- **Cooler Standby & Better Battery Life** — Cuts down unnecessary background work, debug logging, and wakeups during idle so your phone rests more efficiently.
- **Smoother Everyday Responsiveness** — Streamlines memory compression, display, touch, camera, and wireless handling to reduce stutters in daily apps while keeping Google's native Android 17 behavior intact.
- **Faster, Steadier Networking** — Uses Google **BBRv3** by default for better throughput and lower latency over mobile data and Wi-Fi (other standard options remain available). Also includes hotspot tethering flexibility.
- **Extra Drive & Network Storage Support** — Built-in support for reading and writing **NTFS** drives and connecting to **SMB / Windows shared folders**.
- **Simple One-ZIP Install & Full Recovery Compatibility** — Updates everything together as a matched set without wiping data, keeps verified boot active, backs up your previous boot image automatically, and works smoothly with **OrangeFox Recovery** touch on the decryption screen.

## How to Install

1. **Download** the matching ZIP from the [Releases](../../releases) page:
   - Pixel 8 / Pixel 8 Pro → `arise-pixel-kernel-shusky-...zip`
   - Pixel 9 / Pixel 9 Pro / Pixel 9 Pro XL → `arise-pixel-kernel-caimito-...zip`
2. **Flash** that single ZIP in **Kernel Flasher** (requires root) or **OrangeFox Recovery**.
3. **Reboot** into Android.

### Root Compatibility

- **Already using KernelSU-Next (LKM)?** Nothing extra to do — flashing automatically updates it in place to match the new kernel.
- **Using Magisk?** Detected automatically and left untouched.
- **Not rooted (OrangeFox Recovery only):** Without root you cannot use Kernel Flasher — you must flash via **OrangeFox Recovery**, and your phone stays unrooted by default. If you want to gain KernelSU-Next root at the same time, place a clean stock `init_boot.img` matching your current monthly build at `/sdcard/init_boot.img` or `/sdcard/Download/init_boot.img` before flashing in OrangeFox Recovery; it will be patched and flashed automatically without deleting your original file. If an outdated `init_boot.img` from an earlier month is accidentally left behind, flashing automatically stops before changing any partition.
- **Need `kernelsu.ko` manually?** Most users never need this, since flashing handles everything automatically. If you ever want to patch `init_boot.img` by hand, simply open the downloaded flashable ZIP and extract `kernelsu.ko` from inside it.

## Monthly System Updates & Returning to Stock

Because this kernel keeps verified boot enabled, install monthly Google updates using either a **Factory Image (with `-w` removed so your data is kept)** or a **Full OTA**. Afterward, re-flash the matching ArisePixelKernel ZIP (and place that month's stock `init_boot.img` in `/sdcard/Download/` if you want root patched at the same time).

To return completely to stock, apply a matching Full OTA or Factory Image (without `-w`), or extract the stock partition images from the matching Google Factory Image (`image-*.zip`) and flash back every modified partition via `fastboot` (do **not** pass `--disable-verity` or `--disable-verification`):

```sh
# 1. Bootloader mode — flash standard partitions
adb reboot bootloader
fastboot flash boot boot.img
fastboot flash vendor_kernel_boot vendor_kernel_boot.img
fastboot flash dtbo dtbo.img
fastboot flash vbmeta vbmeta.img
fastboot flash vbmeta_system vbmeta_system.img
# Optional: restore stock init_boot if KernelSU-Next was patched
fastboot flash init_boot init_boot.img

# 2. Switch to fastbootd (required for dynamic logical partitions vendor_dlkm & system_dlkm)
fastboot reboot fastboot
fastboot flash vendor_dlkm vendor_dlkm.img
fastboot flash system_dlkm system_dlkm.img
fastboot reboot
```

## Branches & Automatic Releases

- **Branch naming:** Each branch tracks one Android QPR release — currently `17-qpr2` for Android 17 QPR2. When upstream moves to a new QPR (for example `17-qpr3`), a dedicated branch will be created for it.
- **Release schedule:** GitHub Actions automatically checks for new upstream GrapheneOS kernel tags on the **10th and 25th of every month (`04:27 UTC`)**. When a new kernel commit appears, both `shusky` and `caimito` are built, verified, and automatically published as a new Release.
- **Building manually:** Trigger the **ArisePixelKernel Release** workflow from the Actions tab at any time. See [CHANGELOG.md](CHANGELOG.md) for source pinning and workflow details.

## Credits & Acknowledgements

ArisePixelKernel is built on the work of many open-source developers and communities:

- **[GrapheneOS](https://gitlab.com/grapheneos/kernel_pixel_6.1)** (`kernel_pixel_6.1` and [kernel_common-6.1](https://github.com/GrapheneOS/kernel_common-6.1)) — Upstream Pixel kernel base, driver updates, and security maintenance.
- **Sultan Alsawaf ([kerneltoast](https://github.com/kerneltoast/android_kernel_google_tensynos))** — Inspiration and Tensor platform optimizations across memory compression, Wi-Fi, display/GPU, storage, power management, and driver bug fixes.
- **[DespairFactor](https://github.com/DespairFactor/gs/tree/p9)** — Tensor reference tuning ideas.
- **Google / AOSP & Linux Kernel Contributors** — [Android Common Kernel](https://android.googlesource.com/kernel/common), Kleaf build system, **[Google BBR / BBRv3](https://github.com/google/bbr)**, Paragon **NTFS3**, and **SMB/CIFS** drivers.
- **[KernelSU-Next](https://github.com/KernelSU-Next/KernelSU-Next)** & **tiann ([KernelSU](https://github.com/tiann/KernelSU))** — LKM root support and `ksud` image patching tooling.
- **osm0sis ([AnyKernel3](https://github.com/osm0sis/AnyKernel3))** — Flashable ZIP installer framework.
- **capntrips ([KernelFlasher](https://github.com/capntrips/KernelFlasher))** — Android kernel flashing app and static utilities that make verified-boot-friendly flashing possible.
- **topjohnwu ([Magisk](https://github.com/topjohnwu/Magisk))** — `magiskboot`, `busybox`, and boot image tools.
- **[OrangeFox Recovery Project](https://orangefox.download/)** — Open-source custom recovery project.
- **[leegarchat/twrp_device_google_pixels](https://github.com/leegarchat/twrp_device_google_pixels)** — Tensor Pixel universal OrangeFox R12 recovery and its `vendor_dlkm` touch-module loading layout that guided our recovery compatibility fix.
- **Google Antigravity** — AI coding assistant supporting kernel patching, verification tooling, CI automation, and documentation.

## Disclaimer

This is an unofficial community kernel project and is not affiliated with or endorsed by Google. Modifying device firmware carries inherent risk — always keep backups of your data and stock firmware images.

## License

This repository and its kernel patches are licensed under the GNU General Public License v2.0 (`GPL-2.0`). See [LICENSE](LICENSE). All referenced upstream projects and tools retain their respective licenses.
