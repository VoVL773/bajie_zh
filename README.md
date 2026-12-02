# 八界汉字教学仿真

面向 5–10 岁小朋友：网页汉字卡片、手写黑板、八界指向讲解，以及回答判断。场景包含房间、机器人、教鞭和黑板，没有独立显示器。

## 运行方式

当前直接运行在本机 Ubuntu 24.04，使用 Isaac Sim 6.2，**没有通过 Docker 启动**。上级路径中的 `containers` 只是目录名称。本项目没有 Dockerfile 或 Compose 配置。

- `.venv/`：网页服务、场景构建、测试的 Python 虚拟环境。
- `.isaac-venv`：指向 `/home/vovl773/.local/share/bajie-sim/isaac62` 的符号链接，供仿真启动使用。
- Ollama：默认连接本机 `http://127.0.0.1:11434`，模型为 `qwen3.5:4b`。

在项目根目录分别运行：

```bash
env -u PYTHONPATH .venv/bin/python scripts/hanzi_server.py
```

```bash
./scripts/start_sim.sh
```

网页地址：http://127.0.0.1:8766/ 。两个程序通过黑板状态、贴图和讲解指令文件联动。启动脚本会隔离 ROS/Python 环境变量，不修改显卡驱动。

## 目录

| 路径 | 用途 |
| --- | --- |
| `web/` | 卡片、手写、笔顺播放、模拟对话网页 |
| `scripts/` | 网页服务、仿真启动、场景构建、识别、语音、运动学与答题判断 |
| `config/` | 场景参数、自定义卡片；上传录音后还会生成录音关联表 |
| `scenes/learning_corner.usda` | 当前 Isaac Sim 场景 |
| `assets/robot/` | 构建与运行所需机器人 URDF、网格和校准源配置 |
| `assets/hanzi-strokes/` | 内置字笔顺数据及来源、许可 |
| `assets/hanzi-gifs/` | 每个汉字一个 GIF，如 `水.gif`；内置字与上传素材统一在这里查看 |
| `assets/textures/` | 黑板底图与当前投影；笔顺解码帧按字放在 `水/`、`山/` 等子目录 |
| `reports/` | 当前运行状态、日志、笔顺缓存、语音缓存、手写测试记录 |
| `tests/` | 卡片上传、拼音、答题判断、笔顺素材测试 |
| `requirements-scene.txt` | 网页、构建与离线验证依赖 |
| `requirements-voice.txt` | 语音依赖 |

`reports/scene-build.json` 保存机器人初始关节姿态，`reports/stroke-animations/` 保存网页使用的 GIF 和动画索引；它们也是运行输入，不能把整个 reports 当作无用日志删除。网页直接播放 GIF；当前仿真黑板使用 PNG 解码帧更新纹理。解码帧已按汉字分目录，自动生成，不需要逐张手工管理。

## 当前功能

- 内置 12 张卡片，另有已保存的自定义“天”卡片。
- 新建卡片时提供汉字、笔画 GIF、笔画数、组词、解释、场景问题、开放参考答案；拼音自动带声调，多音字可点选或手动修改。
- GIF 最大 3 MB，必须为多帧 GIF。程序验证格式，不自动核实上传内容的笔顺正确性。
- 每张卡片固定一道笔画题、一道场景题，答案点击后显示；参考答案接受合理的不同表达。
- 开讲播放一次笔顺，结束停留末帧；需要时点击重播。切换拼音、词语和问题不重复播放。
- 孩子回复后才继续：笔画数确定性判分，场景题交给本地千问判断；答错纠正后等待重答，判断失败也不会冒充答对。
- 卡片和手写笔迹可同步到仿真黑板。手写先提取笔迹、裁剪和缩放，再发给千问；目标字只用于识别后核对。
- 讲解支持暂停、重听、步骤切换和上传本句录音；当前问题须答对才能向后进行。

语音优先使用上传录音，否则使用 Edge 自然语音服务，会向该服务发送本句文字；不可用时提示重试或上传录音。拼音当前朗读完整音节，逐音拼读可上传标准录音。

机器人动作是运动学指向演示，使用简化碰撞代理检查；没有实现 PhysX 动力学或实机控制。手写识别输入来自网页画布，不能代表真实摄像头黑板识别率。

## 验证与重建

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest discover -s tests -v
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/validate_scene.py
```

修改布局或搬迁目录后重建场景（会更新场景文件和姿态记录）：

```bash
env -u PYTHONPATH .venv/bin/python scripts/build_scene.py
```

无窗口渲染验证（会启动一个新的 Isaac 进程）：

```bash
./scripts/start_sim.sh --headless --frames 60 --capture
```

## 历史文件

2026-12-02 目录整理：旧截图、备份、旧导出包、旧笔顺缓存和未引用网格已移出项目，保存在：

`/home/vovl773/.local/share/bajie-sim/archive/20261202-202156-directory-cleanup`

归档内 `manifest.json` 列出每项原相对路径；需要恢复时按原路径复制回来。虚拟环境、当前服务与仿真、卡片数据、手写样本和上传录音均保留。
