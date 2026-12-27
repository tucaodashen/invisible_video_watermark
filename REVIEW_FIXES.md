# 代码审查修复与验收

基线为 `511afeb8b7e56b5512d736fa0a0be933d2857c12`。下表按原报告编号列出 38 项修复。多个问题共用一条处理流程，所以同一个端到端用例可以覆盖多个编号。

回归测试分布在 [更新与数据格式](tests/test_release_metadata.py)、[视频处理](tests/test_media_pipeline.py)、[图片与算法](tests/test_image_pipeline.py)、[队列与界面](tests/test_queue_gui.py)。表内省略函数名前缀 `test_`。在仓库根目录运行 `uv lock --check`、`uv sync --locked`、`uv run --locked python -m pytest -q`。测试使用 PyAV 提供的编解码器及 Qt 系统库，无需安装 ffmpeg、ffprobe 命令。

## P0 · 文件和数据安全

| 编号 | 修复 | 回归用例 |
|---|---|---|
| P0-01 | 下载失败立即终止。对同一文件流校验发布包 SHA-256，检查路径、主程序和资源，解压到隔离目录后再改名。保留原程序、配置、预设和用户文件。 | stage_preserves_files、failed_download_never_installs |
| P0-02 | 主程序仅接收版本化 JSON，限制文件大小、字段、枚举、帧号、维度和算法容量。单独的历史格式转换器只解析已知数据指令，不实例化文件指定的对象。 | metadata、legacy_conversion、guofei_image_and_capacity |

## P1 · 核心功能

| 编号 | 修复 | 回归用例 |
|---|---|---|
| P1-01 | 按显示顺序解码，按提交顺序取回处理结果，直接编码，去除磁盘枚举依赖。 | roundtrip、vfr_and_seek |
| P1-02 | 分片覆盖最后一帧，队列排空后再结束编码，自动分片大小至少为 1。 | exact_ranges、last_frame_301、gui_smoke |
| P1-03 | 显式映射一条处理后的视频流和原有音轨，验证零、一、两条音轨。 | roundtrip |
| P1-04 | 检查子进程退出码、实际帧数、流数和可用时长。临时目录内完成编码与打包，发布失败撤回本任务新建文件。 | encoder_failure、failure_and_conflicts、zip |
| P1-05 | 保留多点文件名，同批同名视频目录追加序号，输出排他创建。拒绝覆盖原件或旧结果。 | gui_smoke、failure_and_conflicts、publish_without_links、json_and_batch_errors |
| P1-06 | 检查容量、算法返回值、像素变化和写盘结果，逐张记录失败。 | tiny_frequency_fails、json_and_batch_errors |
| P1-07 | 统一以 JSON 写入 EXIF 子目录的 UserComment 37510，外部 JSON 模式不嵌入参数，已读数据直接交给解码器。 | exif_roundtrip、json_and_batch_errors、missing_comment |
| P1-08 | 每次生成图片处理配置都重新读取文字或图片，运行期间拒绝重复启动。 | gui_smoke |
| P1-09 | 校验手工采样，排序去重并计算延续范围，实际打标帧与计划一致才允许发布。 | sampling、invalid_manual_is_terminal、vfr_and_seek |
| P1-10 | 用解码显示序号选帧，保留请求顺序及重复位置。 | vfr_and_seek、last_frame_301 |
| P1-11 | RivaGAN 逐候选处理非法 UTF-8 和不可打印内容，无有效结果时不显示成功。 | invalid_candidate_and_short_text、frequency_and_model_decode |
| P1-12 | 关闭时通知本应用任务取消，只回收本应用工作进程。测试同时运行独立 Python 进程。 | gui_smoke、state_machine_and_queued_cancel |
| P1-13 | 移除启动对外部日志进程和固定端口的依赖，延迟平台专用导入，使用 PyAV 进行媒体探测和编码。 | gui_smoke、instance_delivery |

## P2 · 编码、调度、恢复和发布

| 编号 | 修复 | 回归用例 |
|---|---|---|
| P2-01 | 按编码器生成 tune、预设、前瞻与多遍参数。x264 实际运行，硬件编码检查生成参数。 | x264_options、gpu_options |
| P2-02 | 统一码率单位，VBR 校验上限并计算缓冲区，配置错误直接失败。 | x264_options、encoder_failure |
| P2-03 | 读取工作进程返回值，任务入口捕获异常，发错误信号并进入失败状态。 | encoder_failure、invalid_manual_is_terminal |
| P2-04 | 停止时标记队列任务，启动及帧处理前检查取消，已取消任务不执行。 | state_machine_and_queued_cancel |
| P2-05 | 统一互斥状态，在条件变量下暂停与继续，限定选中任务，正常完成不调用停止。 | state_machine_and_queued_cancel、gui_smoke、roundtrip |
| P2-06 | 任务编号单调递增，按编号匹配行。 | gui_smoke |
| P2-07 | 主线程提交任务并接收 Qt 信号，工作线程不直接更新队列控件。 | gui_smoke |
| P2-08 | 改用 Qt 进度信号，去掉每任务的 UDP 监听。连续任务检查线程和可用的文件描述符计数。 | progress_resources_released |
| P2-09 | 任务使用独立临时目录，只清理自己创建的工作区。 | parallel_job_isolation、gui_smoke |
| P2-10 | 默认分析实际采样点，可选全片搜索。单次顺序解码，附件预去重，限制并发队列和图片候选数。 | full_scan_and_sparse_decode、last_frame_301 |
| P2-11 | 短文本精确分组，单次命中也保留为候选。 | invalid_candidate_and_short_text、roundtrip |
| P2-12 | FireKeeper 写入与读取均对零种子执行置乱和逆操作。 | firekeeper_seed |
| P2-13 | 去除正文、密码、全配置和逐帧日志。诊断包仅取结构化信息，导出前确认选项。 | private_diagnostics |
| P2-14 | 按原始时间戳编码，解码时统一处理 90° 整数倍旋转。 | vfr_and_seek、rotation |
| P2-15 | 分开处理超时、旧版本、无更新和缺失发布物，失败也恢复检查按钮。 | update_check、gui_smoke |
| P2-16 | 下载使用独立临时目录，校验范围、长度、ETag 和完整摘要，成功后原子替换缓存。 | download |
| P2-17 | 处理冷启动图片和多文件参数，热启动使用本地套接字回执，支持大写扩展名和参数去重。 | instance_delivery、gui_smoke |
| P2-18 | 切换到文本算法时清除隐藏的图片选项，按当前算法校验。 | gui_smoke |
| P2-19 | 重建锁文件，ONNX Runtime 默认 CPU，CUDA 和 DirectML 分组互斥。发布流程执行锁定安装及后端检查。 | cpu_provider、frequency_and_model_decode、uv lock --check |
| P2-20 | 新增直接调用生产代码的回归测试，包含真实媒体、双进程、离屏 Qt 和文件冲突。 | 上述四个测试模块 |

## P3 · 边界和辅助入口

| 编号 | 修复 | 回归用例 |
|---|---|---|
| P3-01 | 按输入类型选择预设信号，单元素列表走批量入口。 | gui_smoke |
| P3-02 | 图片解码进度统一为 0 到 1，界面只换算一次。 | exif_roundtrip、gui_smoke |
| P3-03 | 修复默认 ZIP 时间戳与 NCC 示例函数名。 | zip、ncc_entry |

## 本地验收结果

| 验收项目 | 结果 |
|---|---|
| Python 3.10.22 | 锁定安装成功，153 项通过，1 条第三方警告 |
| Python 3.12.14 | 锁定安装成功，153 项通过，1 条第三方警告 |
| 增量覆盖 | 原有 85 项，新增 68 项，未跳过任何用例 |
| 首次修复验收，640×480、10 fps、两进程、全量采样 | 输入和输出均为一条视频流和一条音轨。输出 H.264 共 10 帧、1.000 秒，AAC 1.002 秒。10 帧均恢复出 `TEST` |
| 编码工作区 | encoder_workspace 覆盖媒体浏览、预设筛选与保存、修改输出目录、队列菜单、预览、带音轨 MOV 导出与任务移除 |
| PyAV 媒体处理 | embedded_backend 在空 PATH 下拦截子进程创建，验证 MP4、MOV、MKV 多音轨和水印恢复。queue_counts_decoded_frames_in_worker 覆盖 AVI、MKV 实际帧数，dxv_mov 覆盖 DXV 输出，add_audio 覆盖独立音轨合并 |
| 桌面入口 | 在项目外从隔离的应用目录传入大写扩展名图片，验证首次启动、二次调用回执与日志创建 |
| 静态检查 | 两个 Python 版本的锁文件检查通过。Ruff 的 E9、F821、F823 规则通过 |

第三方警告来自 qfluentwidgets 导入已弃用的 SciPy 路径。

## 使用变化与验证边界

- [使用说明](README.md) 包含旧数据转换命令。旧文件中不支持的对象、缺字段或越界帧号会被拒绝。EXIF、预设与恢复文件可能含明文恢复参数，请妥善保管。
- Windows 更新安装到新目录，由用户手动切换。下载摘要来自同一 GitHub Release，不能独立验证发布者身份。失败重试会重新下载。
- 视频改为流式编码，分片长度限制在途帧数。失败需重新运行任务，没有可续接的磁盘分片。停止与暂停在处理检查点生效，已经启动的计算可能需要时间退出。
- 恢复默认只对采样帧执行水印算法，视频仍需顺序解码到最后一个目标帧。图片候选去重后最多保留 256 个。候选只代表算法输出，尤其在噪声、转码或有损压缩后，内容可能无法恢复。
- 本轮验收使用 Linux、Qt 离屏、CPU 和 PyAV 16.0.1。Python 3.12 全量测试的 PATH 仅包含虚拟环境命令目录，未提供 ffmpeg 或 ffprobe。更新和下载使用本地 ZIP 与模拟响应。未执行 Windows 或 macOS 原生桌面测试、Nuitka 发布、真实在线升级或 GPU 硬件编码。
