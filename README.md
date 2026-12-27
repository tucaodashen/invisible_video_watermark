# InvisibleVideoWatermarkNEXT
![Alt](https://repobeats.axiom.co/api/embed/f8d15e63860b5c0c200c0a4e531d4ad9218ac1c6.svg "Repobeats analytics image")
<br>
**简体中文** | [繁體中文](readme/README_TW.md) | [English](README.en.md) | [日本語](README.ja.md)

 ![Alt](https://count.getloli.com/get/@:tucaodashen?theme=rule34 "Repobeats analytics image")
<div align="center">


![Logo](readme/Splash_Nano.png)

**先进的视频隐形水印解决方案**

[![Python Version](https://img.shields.io/badge/python-3.10+-blue.svg)](https://python.org)
[![PySide6](https://img.shields.io/badge/PySide6-6.9.1-green.svg)](https://doc.qt.io/qtforpython/)
[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)


</div>

## 📖 项目简介

InvisibleVideoWatermarkNEXT 是一个功能强大的视频隐形水印处理工具，专注于为视频内容提供不可见的版权保护和内容认证解决方案。该项目集成了多种先进的水印算法，提供了直观的图形界面和高效的批处理能力。

### 水印特点

- **隐形性**：水印在肉眼下基本不可察觉
- **鲁棒性**：可以抵抗一般程度的视频压缩处理
- **安全性**：密码学保护确保水印安全

## ✨ 功能特性

### 🔐 多样化水印算法
- **文本水印**：支持多种文本嵌入算法
  - Guofei 算法 (`TEXT_GOUFEI`)
  - RivaGAN 算法 (`TEXT_RIVAGAN`) 
  - 频域算法 (`TEXT_FREQM`)
- **图像水印**：支持将图片嵌入视频
  - FireKeeper 算法 (`IMAGE_FIREKEEPER`)
  - Guofei 图像算法 (`IMAGE_GUOFEI`)

### 🎥 全格式视频支持
- **输入格式**：MP4, AVI, MOV, MKV 等主流视频格式
- **输出格式**：MP4, AVI 等格式，支持自定义编码参数
- **编码器支持**：
  - NVIDIA 硬件加速 (H.264, HEVC, AV1)
  - AMD 硬件加速 (H.264, HEVC)
  - 软件编码器 (x264)
  - Resolume DXV 编码器

### ⚡ 高性能处理
- **多线程处理**：充分利用多核 CPU 性能
- **GPU 加速**：支持 CUDA 和 DirectML 加速
- **批处理**：支持多文件并行处理
- **内存优化**：智能内存管理，支持大文件处理

### 🎨 现代化界面
- **Fluent Design**：基于 Microsoft Fluent Design 的现代化界面
- **实时预览**：水印嵌入效果实时预览
- **进度监控**：详细的处理进度和状态显示
- **多语言支持**：国际化界面支持

### 🔧 高级配置
- **采样策略**：随机、全量、平均、手动等多种采样方式
- **码率控制**：CBR、VBR 等多种码率控制模式
- **质量预设**：从超快到最佳质量的多档预设
- **自定义参数**：丰富的参数调节选项

## 🚀 快速开始

### 环境要求

- **Python** 建议使用 3.10 或 3.12。
- **操作系统** 当前发布包仅面向 Windows x64。Linux x64 可从源码运行。macOS 源码安装建议 Intel 使用 13 以上、Apple Silicon 使用 14 以上，仍需原生验证。
- **ARM64** 默认依赖中的 ONNX Runtime 1.22.1 缺少 Windows ARM64 原生包。Linux ARM64 的 PySide6 6.9.1 要求 glibc 2.39 或更高，部分依赖还需本地编译。
- **运行环境**　使用 [uv](https://docs.astral.sh/uv/) 安装锁定依赖。Linux 桌面还需要 Qt 所用的系统图形库。

### 安装步骤

1. **克隆项目**
```bash
git clone https://github.com/tucaodashen/invisible_video_watermark.git
cd invisible_video_watermark
```

2. **锁定安装并启动**

```bash
uv lock --check
uv sync --locked
uv run --locked python MainEntrance.py
```

可在命令末尾传入一个或多个图片路径。首次启动会打开图片，已有实例则接收这些路径。请保留程序旁的 `assets/` 目录。可写的便携目录沿用程序旁的设置、预设和日志。安装目录只读或程序位于 macOS 应用包内时，改用 Qt 的 AppLocalDataLocation 用户目录，首次使用会创建默认设置。

在设置中打开日志查看器即可查看当前会话。主进程直接写入 logs/ 下的 UTF-8 文件，无需监听端口或启动日志服务。视频并行计算仍可使用子进程，二次启动传递文件使用 Qt 本机 IPC。

默认使用 CPU。若要使用 CUDA，在 `uv sync --locked` 和 `uv run --locked` 的后面都加上 `--no-default-groups --group cuda`。Windows DirectML 使用 `--no-default-groups --group directml`。三个 ONNX Runtime 后端互斥，GPU 还需要匹配的驱动及运行库。

3. **验证安装**

```bash
uv run --locked python -m pytest -q
```

### 恢复文件和更新

- 视频恢复时一并拖入视频和对应的 `*.recover.json`。手工采样从第 0 帧开始。恢复时默认只分析记录的采样帧，也可勾选搜索全部视频帧。输出文件已存在时请选择新目录。
- 图片可将参数写入 EXIF，或单独保存为同名 JSON。EXIF、恢复文件和预设可能包含恢复密码，请妥善保管。分享图片时若需保密，请使用外部 JSON，并单独保管 JSON。
- 主程序不再加载 Pickle。仅对自己确认可信的历史文件使用下列离线命令。转换器只支持已知枚举与基础数据结构，遇到不支持的对象会拒绝转换。请保留原文件。
- Windows 更新仅接受 GitHub Release 附带 SHA-256 的 `Windows_amd64.zip`。校验后解压到新目录，保留当前安装，按提示从新目录启动。摘要用于检查下载完整性，未提供独立发布者签名。

```bash
uv run --locked python -m modules.migrate_legacy preset/114.pickle preset/114.json
uv run --locked python -m modules.migrate_legacy recover.pkl embedded.recover.json --video embedded.mp4
```

## 编译并发布

使用 `.github/workflows/auto_release.yml` 手动触发 Windows 构建。工作流先检查锁文件和 CPU 后端，运行测试，再用 Nuitka 打包主程序及资源。发布包根目录需包含 `IVW_Omicron.exe` 与 `assets/`。源码运行和新版更新均不依赖单独的日志服务器或更新程序。

## 📖 使用指南

### 编码工作区

1. 在左上角的媒体浏览器中选择素材，双击或拖入右上角的队列。也可以按 Ctrl+O 选择文件。
2. 要使用预设，先选中素材，再双击左下角的预设。内置预设提供 MP4、MOV 和 MKV 三种 H.264 输出组合。自定义预设会保存算法参数，应用时再填写水印内容和输出目录。
3. 在设置窗口确认水印、采样、编码及输出参数，点击「添加到队列」。双击等待中任务的输出路径可更改目录。
4. 点击队列右上角的绿色三角形或按 Ctrl+Enter 启动。右下角显示当前处理帧和任务进度。导出完成后可打开输出目录，按 Ctrl+R 提取水印。
5. 拖动面板之间的分隔条可调整大小。「窗口」菜单可以重置布局。

### 媒体依赖

媒体探测、解码、编码、音轨封装和输出校验均在进程内通过 PyAV 完成。应用不再调用、下载或安装 ffmpeg 和 ffprobe 命令。PyAV 的预编译包仍使用 FFmpeg 动态库，源码构建 PyAV 时需按其文档配置开发库。

CPU 默认使用 libx264，采用 YUV 4:4:4 保留水印细节。部分硬件播放器对该像素格式支持有限。MP4 和 MOV 复制 AAC 音轨，其他音轨转为 AAC。MKV 尝试直接复制音轨。可用的编码器取决于 PyAV 构建，硬件加速还需要兼容的显卡和驱动。

#### 采样器相关
##### 采样方式
- **随机采样**：随机选择视频帧进行水印嵌入
- **全量采样**：对所有视频帧进行水印嵌入
- **平均采样**：平均选择视频帧进行水印嵌入
- **手动采样**：根据手动输入的采样表进行采样

##### 采样数
- 总共执行的采样次数
#### 采样延续
- 即在采样器原始结果上向后延续的帧数

### 高级功能

#### 批处理模式
- 支持多文件同时处理
- 可为每个文件设置不同参数
- 支持处理队列管理

#### 预设管理
- 保存常用参数组合为预设
- 快速应用预设到新文件
- 自定义预设保存为 preset/ 下的 JSON 文件

## 🏗️ 技术架构

### 项目结构

```
InvisibleVideoWatermarkNEXT/
├── GUI/                    # 图形界面模块
│   ├── main.py            # 主界面逻辑
│   ├── MainWindows.py     # 主窗口界面
│   └── Setting.py         # 设置界面
├── modules/               # 核心处理模块
│   ├── watermarkstamper.py    # 水印嵌入
│   ├── watermarkdecoder.py    # 水印提取
│   ├── VideoProcessor.py      # 视频处理
│   └── ProcessUnit.py         # 处理单元
├── BasicSystem/           # 基础系统模块
│   ├── const.py          # 常量定义
│   └── log_client.py     # 日志系统
├── assets/               # 资源文件
├── preset/               # 预设配置
├── updater/              # 校验与解压更新包
└── MainEntrance.py       # 程序入口
```

### 核心技术

#### 水印算法
- **DCT 域水印**：基于离散余弦变换的频域嵌入
- **DWT 域水印**：基于小波变换的多尺度嵌入
- **深度学习**：基于神经网络的鲁棒水印

#### 视频处理
- **PyAV** 在进程内完成视频编解码和音轨封装
- **PyAV**：Python 视频处理库
- **OpenCV**：计算机视觉算法支持

#### 界面框架
- **PySide6**：Qt6 的 Python 绑定
- **qfluentwidgets**：Fluent Design 组件库

## 🔧 配置说明

### 系统要求

#### 最低配置
- **CPU**：四核 3.0GHz
- **内存**：8GB RAM
- **存储**：10GB 可用空间
- **显卡**：支持 OpenGL 3.3

#### 推荐配置
- **CPU**：四核 3.0GHz 或更高
- **内存**：16GB RAM 或更高
- **存储**：SSD，15GB 可用空间
- **显卡**：NVIDIA GTX 1660 或更高

### 参数配置

#### 输出参数
- **视频编码器**：选择合适的编码器
- **质量设置**：码率、预设、调优选项
- **格式选择**：输出容器格式

## 注意事项

- **多进程**：最好设置为自己CPU的物理核心数，超出物理核心数的进程不会带来显著提升。在使用RivaGan算法时，不建议使用过多进程，容易造成卡死。
- **水印内容**：建议水印内容为文本或图片，避免使用复杂字符或特殊字体，而且不要太长或太大。
- **输出**：不要设置太低的码率，如果你不知道自己在调节什么，就不要动默认参数。
- **不要多开**：不要同时运行多个实例，否则会导致资源冲突。


## 📄 许可证

本项目采用 MIT 许可证 - 查看 [LICENSE](LICENSE) 文件了解详情。

## 🙏 致谢

感谢以下开源项目的支持：
- [PySide6](https://doc.qt.io/qtforpython/) - Qt6 Python 绑定
- [OpenCV](https://opencv.org/) - 计算机视觉库
- [FFmpeg](https://ffmpeg.org/) - 多媒体处理框架
- [qfluentwidgets](https://github.com/zhiyiYo/PyQt-Fluent-Widgets) - Fluent Design 组件
- [blind_watermark](https://github.com/guofei9987/blind_watermark) -Guofei算法
- [BlindWatermark](https://github.com/fire-keeper/BlindWatermark) - Firekeeper算法
- [invisible-watermark](https://github.com/ShieldMnt/invisible-watermark) - ShieldMnt算法

### 特别鸣谢
- **“雨泽.”(VJ行业从业者)** 提供了对项目的一部分资金支持和前期测试(byx33448687)
- **"Tifeng_City"** 提供了项目的一部分测试以及CI/CD的支持

## 📞 联系我们

- **项目主页**：[GitHub Repository](https://github.com/tucaodashen/invisible_video_watermark)
- **问题反馈**：[Issues](https://github.com/tucaodashen/invisible_video_watermark/issues)
- **联系作者**：[Email](mailto:tucaodashenofficial@gmail.com)
- **项目捐赠**：[爱发电](https://afdian.com/a/AnkhTheOtherSphere)
- **Discord**：[Join our server](https://discord.gg/5fwFVYSV)

## Todo:
- [ ] 完善文档
- [ ] 添加多语言
- [ ] 优化高切片长度下的处理性能
- [ ] 完善日志系统
- [ ] 优化解码功能的内存占用
- [ ] 开发心理视觉采样器

---

<div align="center">

**[⬆ 回到顶部](#invisiblevideowatermarknext)**

Made with ❤️ by PraySoftware
<br>
![Logo](readme/slogan.png)
</div>
