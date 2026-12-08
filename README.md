# PhoneShell

把安卓手机投屏装进 iQOO Neo 10 Pro+ 的手机壳里。基于 **scrcpy + PySide6-Essentials**，Windows 为主，Ubuntu 可用（X11 / XWayland）。

## 效果与原理

- **悬浮机壳**：机壳窗口无边框、半透明、真圆角、带矢量绘制的金属边框和投影。
- **平滑屏幕穿透**：Windows 下基于分层窗口（`WA_TranslucentBackground`）与 `CompositionMode_Clear` 将屏幕圆角洞口清空为 `alpha = 0`，实现**抗锯齿平滑圆角**与系统级点击穿透；Linux X11 下回退到 `setMask` 环形遮罩。
- **打孔保留**：在清空洞口之后由机壳叠加绘制抗锯齿前置摄像头圆孔。
- **始终在上**：机壳通过 Win32 `SetWindowPos` 压在 scrcpy 之上，并建立 owner / transient 关系；当 scrcpy 按 `F11` / `Ctrl+F` 进入全屏时自动隐藏机壳并暂停纠偏，退出全屏后自动恢复。
- **多屏精准对齐**：Windows 下直接读取机壳自身的物理窗口坐标（`GetWindowRect`）换算屏幕位置，适配多显示器异构 DPI；拖动时按所在显示器相对坐标截取静态帧，只移动机壳，松手后再对齐恢复实时画面。
- **可交互实体机壳**：右侧音量键、电源键及底部边框的返回/主页/多任务微图标均支持悬停高亮与点击控制，且支持手机端横竖屏切换时自动旋转机壳（退出时自动还原系统自动旋转开关）。
- **不使用** `SetParent` / `XReparentWindow` 做窗口嵌入；嵌入模式只作为 `app/embed/` 里的可选兜底保留。

```
┌──────────────────────────┐
│ 标题栏：设备名 / 状态 / 按钮 │
├──────────────────────────┤
│   ╭──────────────────╮   │
│   │   scrcpy 实时画面  │   │  ← 圆角洞口，点击穿透
│   │        ●          │   │  ← 打孔由机壳绘制
│   ╰──────────────────╯   │
│      机壳边框 + 投影       │
└──────────────────────────┘
```

## 功能

- USB 连接、无线调试配对/连接
- 多设备：每个设备一个独立机壳窗口
- 键鼠控制（由 scrcpy 提供，点击屏幕洞口即可）
- 标题栏拖动、缩放（保持 19.8:9）、有线画质档位（最高 1920 / 16M）、双向横竖屏自动联动
- 可点击的实体侧键（电源、音量+ / 音量-）与底部边框导航热区（返回 / 主页 / 多任务）
- 截图、录屏（`Pictures/PhoneShell`）
- 始终置顶、关闭
- 三种配色：疾影黑 / 驰光白 / 超级像素
- Mock 模式：没有真机也能预览外壳

## 环境

- Windows 10/11，或 Ubuntu 22.04+（X11；Wayland 见下方限制）
- Python 3.10+
- Windows：首次运行前用 `scripts\fetch_vendor.ps1` 下载 adb + scrcpy 5.0.1 到 `vendor/win`
- Ubuntu：`adb`、`scrcpy`、`xdotool`（scrcpy 建议 2.x 以上）

## 快速开始（Windows）

```powershell
cd PhoneShell

# 免安装版：从 Releases 下载 PhoneShell-win64.zip，解压后双击 PhoneShell.exe
# https://github.com/KKKK16689/PhoneShell/releases/latest

# 或者从源码运行
uv venv
uv pip install -e .[dev]
powershell -ExecutionPolicy Bypass -File scripts\fetch_vendor.ps1
.\.venv\Scripts\python.exe -m app.main
```

没有真机时预览外壳：

```powershell
.\.venv\Scripts\python.exe -m app.main --mock
# 渲染一张截图后退出
.\.venv\Scripts\python.exe -m app.main --mock --snapshot preview.png
```

## Ubuntu

```bash
sudo apt install android-tools-adb scrcpy xdotool
cd PhoneShell
bash scripts/install.sh
. .venv/bin/activate

# Wayland 会话：让 Qt 走 XWayland，窗口层级才能生效
QT_QPA_PLATFORM=xcb python -m app.main
```

## 手机设置

1. 设置 → 关于手机 → 连续点击“版本号”开启开发者选项。
2. 开发者选项 → 打开 **USB 调试**。
3. 数据线连接电脑，在手机上点“允许 USB 调试”。
4. iQOO / OriginOS 还需要打开 **“USB 调试（安全设置）”**，否则只能看画面、不能点击控制。
5. 无线连接：
   - Android 11+：开发者选项 → 无线调试 → 使用配对码配对，填 IP、配对端口、6 位配对码。
   - Android 10 及以下：先 USB 连接，执行 `adb tcpip 5555`，再在应用里填 IP 和 5555 端口连接。

## 蓝牙辅助自动重连

蓝牙不传输投屏画面（scrcpy 只支持 USB / TCP/IP），它只用来判断手机是否在电脑旁边：

1. 先用上面的无线连接方式成功连接一次，应用会记住这台手机的无线地址。
2. 在 Windows「设置 → 蓝牙和设备」里把手机 **连接** 到电脑（只配对不连接不行）。
3. Hub 里勾选「蓝牙在线时自动重连 Wi-Fi」。手机蓝牙连上后，应用会自动执行
   `adb connect` 上次的地址，并在需要时打开投屏窗口。

如果蓝牙状态提示「蓝牙已关闭」，点旁边的「蓝牙设置」打开系统蓝牙即可。蓝牙关闭、
未连接或匹配不到手机时，应用会给出对应提示；投屏画质和延迟不受蓝牙影响。

## 使用

- 双击标题栏：适配屏幕高度 / 还原。
- 标题栏拖动：只动机壳，松手后自动对齐画面。
- `pin`：始终置顶。
- 相机：截图到 `Pictures/PhoneShell`。
- 红点：开始 / 停止录屏（第二个 scrcpy 进程，不影响主画面控制）。
- 旋转：横竖屏切换。
- 斜箭头：缩放比例菜单（25%–60%）与有线画质档位（1080–1920）。
- 侧边实体键 & 底部边框：直接点击电源键、音量键，或点击底部微图标触发返回 / 主页 / 多任务。
- 调色板：外壳配色。
- 画面里按 `F11` 或 `Ctrl+F`：scrcpy 全屏。
- 关闭：结束当前设备的 scrcpy 进程。
- 无线连接会自动使用低延迟档（长边 1024、60fps、4M、关闭音频）；要接近本地手感，建议插 USB。

## 打包

Windows 免安装目录：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_win.ps1
# 产物：dist\PhoneShell\PhoneShell.exe
```

仓库不提交 `dist/` 和 `vendor/`：`dist/` 是本地构建产物，`vendor/` 由 `fetch_vendor.ps1` 下载。Windows 免安装包见 [Releases](https://github.com/KKKK16689/PhoneShell/releases/latest)。

Linux：

```bash
bash scripts/build_linux.sh
# 产物：dist/PhoneShell/PhoneShell
```

## 已知限制

- Linux X11 下仍使用 1-bit `setMask` 遮罩，圆角/打孔边缘在高倍缩放下可能有轻微锯齿；Windows 下已改为分层 Alpha 平滑穿透，无锯齿问题。
- Wayland 原生会话无法用 `xdotool` / Win32 控制窗口层级；请使用 `QT_QPA_PLATFORM=xcb`（XWayland）。
- 录屏依赖设备支持第二个 scrcpy 会话；部分机型/编码器可能启动失败，界面会提示具体错误并自动取消按钮。
- scrcpy 版本差异：Windows 包内固定 5.0.1；Linux 使用系统 scrcpy。

## 常见问题

**设备显示“未授权”**
在手机上点“允许”，或撤销 USB 调试授权后重新插线。

**能看到画面但点不动**
打开 OriginOS 的“USB 调试（安全设置）”；部分机型还需要在开发者选项里关闭“仅充电时禁止调试”。

**提示“未找到投屏窗口”**
scrcpy 启动失败或窗口标题被修改。先在命令行执行 `scrcpy --window-title PhoneShell-TEST` 检查；确认 `vendor/win/scrcpy-server` 存在。

**画面黑屏 / 没有穿透**
确认机壳窗口在 scrcpy 窗口上方；如果手动切换过窗口层级，点一下机壳标题栏或重新打开设备。

**QtCore DLL 加载失败**
虚拟环境里残留了完整版 PySide6 的组件：

```powershell
uv pip uninstall pyside6 pyside6-addons pyside6-essentials shiboken6
uv pip install --force-reinstall PySide6-Essentials
```

## 目录

```
PhoneShell/
├─ app/
│  ├─ main.py              入口（--mock / --snapshot / --device）
│  ├─ config.py            路径与随包工具
│  ├─ core/                adb、scrcpy、设置、录屏
│  ├─ ui/                  机壳、标题栏、悬浮窗口、Hub、对话框
│  ├─ platform/            win32 / x11 窗口控制
│  ├─ embed/               可选嵌入兜底（默认不启用）
│  └─ mock/                Mock 设备
├─ assets/skins/           iQOO Neo 10 Pro+ 外壳参数
├─ vendor/win/             adb + scrcpy（构建前下载，不提交）
├─ scripts/                下载依赖、安装、打包
└─ tests/                  几何、adb 解析、scrcpy 参数、遮罩测试
```
