# scripts 模块与启动入口

只在 `scripts/` 内按功能分组；`web/`、`tests/`、`docs/`、`reports/`、模型、配置及素材保持原位置。根层 Python 文件是可直接运行的入口，子目录是实现模块，通常不单独运行。

| 路径 | 职责 |
| --- | --- |
| `server/hanzi_server.py` | 网页、卡片管理、手写同步、投屏和教学 HTTP 接口 |
| `lesson/` | 教学步骤、任务进度、答案判断、对话和口令处理 |
| `vision/` | 手写笔迹提取、汉字笔顺动画及 GIF 导入 |
| `voice/` | 中文语音转文字、朗读、课堂提醒录音准备 |
| `simulation/` | Isaac 运行、场景构建与验证、指向运动、碰撞代理、仿真小孩 |
| `paths.py` | 项目根目录定位，避免模块搬进子目录后找错资源 |

## 第一步：启动网页，运行哪个 Python

在项目根目录运行，保留原入口：

```bash
cd /home/vovl773/dsh工作区/containers/bajie-dev
env -u PYTHONPATH .venv/bin/python scripts/hanzi_server.py
```

浏览器打开 `http://127.0.0.1:8766/`。聊天、手写页和投屏页由同一个服务提供，不分别运行 Python。

## 第二步：启动仿真，运行哪个 Python

另开终端：

```bash
cd /home/vovl773/dsh工作区/containers/bajie-dev
./scripts/start_sim.sh
```

这个脚本隔离 ROS/Python 环境后，用 `.isaac-venv/bin/python` 执行 `scripts/run_isaac.py`。不要用网页的 `.venv` 启动 Isaac。

## 第三步：验证

```bash
# Python + JS 全部测试、语法检查、场景离线验证
env -u PYTHONPATH .venv/bin/python scripts/check_project.py

# 加上 Isaac 实际无窗口运行 60 帧
env -u PYTHONPATH .venv/bin/python scripts/check_project.py --isaac
```

最后返回码为 0、每项 PASS 表示对应检查通过。输出为 `reports/project-check.json` 和 `reports/project-check.log`；离线验证不能替代 GPU 运行验证，自动化测试也不能代表真人录音准确率。

也可分开运行：

```bash
env -u PYTHONPATH .venv/bin/python -m unittest discover -s tests -v
node --test tests/test_*.js
env -u PYTHONPATH .venv/bin/python scripts/validate_scene.py
./scripts/start_sim.sh --headless --frames 60
```

## 其他维护入口

| 入口 | 何时运行 |
| --- | --- |
| `scripts/build_scene.py` | 修改场景参数、换电脑后重建 USD 和生成的 URDF，会更新场景与构建记录 |
| `scripts/prepare_child_reminders.py` | 需要生成/替换课堂提醒录音时 |
| `scripts/validate_scene.py` | 只做 USD 结构、素材引用、教鞭位置检查 |

自由对话和手写识别另需 Ollama 的 `qwen3.5:4b`；语音输入使用本地 Whisper base。启动网页不会自动启动 Ollama，随机抽字本身不依赖模型。

本机如果尚未启动 Ollama，可另开终端运行（已有服务时不用重复启动）：

```bash
OLLAMA_MODELS=/home/vovl773/local_ai/models /home/vovl773/local_ai/ollama/bin/ollama serve
```

## 清理范围

按要求直接删除 `scripts/`、`tests/` 的 Python 字节码缓存，以及 `reports/` 中历史日志和旧预览截图，没有为清理创建备份。清单见 `reports/cleanup.json`。保留模型、卡片、手写样本、音频、笔顺缓存、运行状态和本次验证报告。
