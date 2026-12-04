# Stream-Mascot (直播桌宠)

![Version](https://img.shields.io/badge/version-1.5.1-blue)
![Python](https://img.shields.io/badge/python-3.9%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

一个可以悬浮在桌面、实时响应键鼠与**麦克风语音**、支持**直播弹幕互动**、**猫咪视角键盘联动**、**视线追踪**与**环境特效**的二次元桌宠/直播虚拟挂件。

纯 Python + Pygame 实现，**无需任何外部图片素材（开箱即用）**。内置 Bongo Cat 风格渲染、多套角色方案管理、全局键鼠监听、麦克风语音联动、离线语音识别、**系统托盘**、**极客级插件架构**以及**自适应音频流处理**。

## ✨ 核心特性

- **🎹 猫咪视角键盘联动**：独特的俯视倒置/旋转键盘 UI，完美模拟猫咪低头看桌面的视觉效果。按键右对齐紧凑布局，按下真实键盘时桌宠爪子会同步响应。
- **👀 视线追踪与生动待机**：猫猫的眼珠会实时跟随你的鼠标移动；在无操作时，它会自动进入“打瞌睡”或“东张西望”的随机待机状态。
- **🌧️ 环境氛围特效**：支持在桌宠周围显示“下雨”、“下雪”、“房间气泡”等粒子特效，让直播氛围感直接拉满。
- **📺 B站直播弹幕互动**：内置独立插件，自动监听指定直播间弹幕。支持通过弹幕触发特定表情（如比心、生气等）。**新增断网自动重连机制，网络恢复后自动连上，彻底告别断网假死。**
- **🎙️ 专业级音频流共享架构**：彻底解决多个模块同时抢占麦克风的冲突问题（如 WDM-KS 独占错误）。音频模块自适应重采样（支持 44.1kHz/48kHz 等），完美兼容 Vosk 的 16kHz 识别需求。
- **🖥️ 系统托盘管理**：支持右下角托盘图标，随时呼出设置、切换鼠标穿透或彻底退出。
- **🧩 无限扩展的插件系统**：支持外部 Python 脚本热加载。**新增插件安全卸载接口 (`on_unload`)，右键重新加载时不会残留僵尸线程。**
- **🚀 软硬双重热重载**：彻底释放音频流与内存；支持音频设备热插拔自动重连，B站弹幕重载即刻恢复。
- **多套方案管理 (Profile)**：可为不同的角色/直播场景创建不同方案，支持方案重命名，每个方案拥有独立图片、表情和词库。
- **⚡ 性能模式**：适合低配电脑或游戏直播时使用，极大降低 CPU 占用。

## 🚀 快速开始

### 环境要求
- Windows 10/11
- Python 3.9+ (推荐 3.10 - 3.12，本项目在 3.13 下也能运行，但需注意下方的 B 站依赖坑)
- 依赖库：`pygame`, `pynput`, `pywin32`, `sounddevice`, `numpy`, `vosk`, `Pillow`, `librosa`, `noisereduce`, `pystray`

### 安装运行

**1. 克隆本项目到本地：**
```bash
git clone https://github.com/ITKouSyou/Stream-Mascot.git
cd Stream-Mascot
```

**2. 创建并激活虚拟环境（推荐）：**

*Windows (PowerShell)：*
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**3. 安装基础依赖：**
```bash
pip install -r requirements.txt
```

**4. ⚠️ B站弹幕插件依赖安装（极其重要，必看）：**

由于 `blivedm` 官方在 PyPI 上的包已废弃，且其源码中强制锁死了老版本的 `aiohttp~=3.9.0`。如果你使用的是 **Python 3.13**，直接 `pip install` 会因为找不到预编译包而尝试本地编译，最终导致缺少 `Microsoft Visual C++ 14.0` 报错。

**请务必按以下步骤“曲线救国”安装：**

① 先手动安装 `blivedm`，并跳过它的依赖检查：
```bash
pip install --no-deps git+https://github.com/xfgryujk/blivedm.git
```

② 补齐 `blivedm` 实际运行需要的底层依赖：
```bash
pip install aiohttp yarl multidict frozenlist aiosignal attrs pure-protobuf Brotli
```
*(如果 Python 3.13 下依然提示 `aiohttp` 编译报错，请去 [PyPI 页面](https://pypi.org/project/aiohttp/#files) 下载 `cp313-win_amd64.whl` 结尾的预编译包，用 `pip install 下载的包路径` 本地安装。)*

**5. 下载离线语音模型（必需）：**
- 点击下载轻量级中文模型（约 40MB）：[vosk-model-small-cn-0.22.zip](https://alphacephei.com/vosk/models/vosk-model-small-cn-0.22.zip)
- 解压后，将文件夹**重命名为 `model`**，并放在项目根目录下。
- 正确结构：`Stream-Mascot/model/am/...` 

**6. 运行程序：**
```bash
python main.py
```

## 🎮 使用指南

### 📺 如何获取并配置 B 站直播间房间号（重要）
很多人会把个人 UID 和直播间房间号搞混，导致弹幕插件连接失败，请按以下步骤获取：
1. 打开浏览器，进入你的 B 站直播间主页（例如：`https://live.bilibili.com/21423607`）。
2. 浏览器地址栏**最后面的那串纯数字**（即 `21423607`）就是你的真实房间号。
3. 在桌宠身上点击**右键** -> `设置与互动` -> `全局设置`。
4. 找到 **“B站直播间房间号”**，填入那串数字，点击底部 **“保存并重启程序”** 即可生效。
5. **如何测试？** 对着直播间发送弹幕：“谢谢”，你的桌宠如果做出比心动作，说明连接成功！

### 🎵 唱歌判定灵敏度怎么调？（重要）
在设置面板中，数值**越大越容易触发唱歌摇摆**。
- 如果你唱歌时桌宠**一直不摇摆**：请调高数值（如 `70-90`）。
- 如果你**普通说话经常误触**变成唱歌：请调低数值（如 `10-30`），提高判定门槛。

### 其他操作
- **呼出设置**：点击鼠标右键 -> “设置与互动”。设置界面支持鼠标滚轮上下滑动。
- **系统托盘**：可在右下角托盘右键，随时切换穿透或退出。
- **音频设备锁定**：在“全局设置”里下拉选择麦克风。如果遇到音频独占报错，程序已内置智能回退机制，会自动避开 WDM-KS 独占设备。

## 🧩 插件开发指南

你只需在根目录的 `plugins/` 文件夹下创建一个 `.py` 文件，程序启动时会自动加载。**新增了 `on_unload` 生命周期，每次热重载都会先调用旧插件的卸载函数，再重新加载。**

```python
# plugins/my_custom_plugin.py

def on_load(context):
    print("[我的插件] 加载成功！")
    # 可以在这里启动后台线程

def on_unload(context):
    # 【新增】非常重要！当用户右键“重新加载”或退出时触发
    # 请在这里停止你的线程，释放网络连接，防止僵尸线程堆积
    print("[我的插件] 正在安全退出...")

def on_event(event_type, data, context):
    # event_type: "key_press", "voice_trigger", "sing_start", "sing_stop"
    if event_type == "voice_trigger":
        context["trigger_expression"]("heart")
        context["emit_text"]("自定义插件触发！")
```
**插件 API 上下文：**
- `context["trigger_expression"](emotion)`：触发指定表情（如 `"heart"`, `"angry"`）。
- `context["emit_particle"](x, y, count, color, type)`：发射粒子特效。
- `context["emit_text"](text)`：在屏幕上弹出一个飘浮文字。

## 📦 打包为独立可执行文件 (.exe)

由于项目涉及 `Vosk` (C++ DLL)、`librosa` (科学计算)、`blivedm` (异步网络) 等复杂依赖，请**务必使用项目根目录定制的 `main.spec` 文件**进行打包。

```bash
pip install pyinstaller
pyinstaller main.spec
```

**⚠️ `main.spec` 已为你处理了以下极其棘手的问题：**
1. 强制收集了 `librosa` 缺失的 `.pyi` 类型存根文件。
2. 针对 B 站插件通过 `importlib` 动态加载导致的“PyInstaller 扫不到模块”问题，强制收集了 `blivedm`、`aiohttp`、`brotli` 等全家桶隐藏包。
3. 考虑到 C 扩展 DLL 的完整性，**关闭了 UPX 压缩**（防止打包后的 exe 运行时提示 DLL 损坏）。
4. **自动打包了 `plugins` 文件夹和 `config.json`**。

**打包后整理：**
打包完成后，`plugins` 和 `config.json` 已经自动复制到了 `dist/Stream-Mascot/` 目录下。你只需要手动把 `model` 文件夹（语音模型）复制进去即可运行。以后修改 `config.json` 或写新插件，直接改 `dist` 里的文件，重启 exe 即可生效，**无需重新打包**。

## 📁 项目结构

```text
Stream-Mascot/
├── main.py             # 主程序入口（含托盘挂载、待机状态机、视线追踪）
├── config.py           # 配置加载模块（防损毁合并逻辑）
├── window_utils.py     # 窗口操作模块（置顶、透明、穿透）
├── input_utils.py      # 键盘鼠标全局监听
├── audio_utils.py      # 共享音频流中心（音量、重采样、唱歌检测、环境底噪过滤）
├── stt_utils.py        # Vosk 离线语音识别（基于共享音频流）
├── renderer.py         # 核心绘制逻辑 (猫咪视角倒置键盘)
├── expression_manager.py # 独立表情管理器（支持动态增加新表情）
├── plugin_manager.py   # 插件加载与事件调度中心（支持安全卸载）
├── effects.py          # 粒子特效（爱心、雨雪、气泡）、菜单、飘浮文字UI
├── settings_ui.py      # 深色设置界面（Tkinter，支持滚动与自适应）
├── tray_manager.py     # 系统托盘管理器
├── plugins/            # 【插件目录】
│   ├── bilibili_danmaku.py # B站弹幕连接插件（断网无限重连版）
│   └── demo_chat.py        # 示例插件
├── main.spec           # PyInstaller 深度定制打包配置
├── custom_assets/      # 【自动生成】自定义图片/GIF
├── config.json         # 运行时配置文件
├── requirements.txt    # Python 依赖清单
└── model/              # Vosk 离线语音模型文件夹
```

## 👨‍💻 作者信息

- **作者**：ITKouSyou
- **B站主页**：[https://space.bilibili.com/7243785](https://space.bilibili.com/7243785)
- **GitHub 仓库**：[https://github.com/ITKouSyou/Stream-Mascot](https://github.com/ITKouSyou/Stream-Mascot)

如果这个项目给你带来了便利或欢乐，欢迎去 GitHub 点个 Star，或者在 B 站关注支持一下！

## 🙏 致谢

- 创意灵感来源于原版 [bongocat-osu](https://github.com/kuroni/bongocat-osu)。
- 离线语音识别基于 [Vosk](https://alphacephei.com/vosk/)。
- 实时降噪基于 [NoiseReduce](https://github.com/timsainb/noisereduce)。
- B站弹幕连接基于 [blivedm](https://github.com/xfgryujk/blivedm)。

## 📝 License

MIT