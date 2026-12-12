# 会议与项目助手

将会议录音或文字整理为有原文依据的纪要，关联项目，人工确认任务建议，并追踪后续会议中的任务变化。支持会议与项目问答，以及Word、Excel、Markdown纪要导出。

## 运行环境

- Windows 10/11，Python 3.11或以上，Node.js 22.12或以上（推荐24，需包含npm）。
- Edge或Chrome浏览器；使用实时语音需要麦克风。
- 首次安装需要联网；模型调用需要自己的API Key及对应服务权限。

## 安装与一键启动

下载或克隆仓库，在本目录（包含backend、frontend、scripts）打开命令提示符。

```bat
scripts\setup.bat build
```

安装脚本会创建虚拟环境、安装依赖、构建前端，并在不存在时从示例创建`backend\.env`。使用文本编辑器打开该文件，填写自己的配置。不要只改`.env.example`，也不要将`.env`上传仓库。

```dotenv
LLM_API_KEY=YOUR_LLM_API_KEY
LLM_BASE_URL=https://api.deepseek.com
LLM_MODEL=deepseek-flash

ASR_API_KEY=YOUR_ASR_API_KEY
ASR_PROTOCOL=qwen
ASR_BASE_URL=https://dashscope.aliyuncs.com/api/v1
ASR_MODEL=qwen-audio-3.1-asr-flash

VOICE_REALTIME_API_KEY=YOUR_REALTIME_API_KEY
VOICE_REALTIME_URL=wss://dashscope.aliyuncs.com/api-ws/v1/realtime
VOICE_REALTIME_MODEL=qwen-audio-3.1-realtime-flash
```

以上模型与地址为项目配置示例，应以自己账户实际可用服务为准；密钥、地址、地域和模型权限需要匹配。仅使用文字会议时，可先配置文本模型；文件转写和实时语音按需配置。配置细节和同域密钥复用见[使用说明](../使用说明.md)。

保存配置后执行：

```bat
scripts\start.bat
```

看到`Ready`后打开 http://127.0.0.1:5178/ 。如端口被占用，先确认已有实例；需要使用其他端口时运行` scripts\start.bat 8020 5180`，访问 http://127.0.0.1:5180/ 。配置修改后需重启后端；启动器不会结束未知进程。避免多个实例同时写入同一数据库。

## 脱敏样例与使用流程

[测试步骤与预期](../脱敏测试样例/00_测试步骤与预期.md)和三份合成会议文字均已随提交材料提供，不包含真实业务录音、联系方式或密钥。

1. 在会议工作台新建会议，依次录入样例主题、时间和对话。
2. 生成纪要，核对原文引用，保存纪要。
3. 关联同一示例项目，核查任务建议，选择采用、不采用或稍后处理；明确确认后才更新任务。
4. 导入下一场会议，查看任务变化、当前看板及历史；核对样例预期。

需要验证录音转写时，可自行朗读样例录为MP3/WAV，不能直接改TXT后缀。已保存资料可供文字或语音问答，语音需另具权限及麦克风。模型调用可能计费。

## 技术与目录

- 前端：Vue 3、TypeScript、Element Plus、Vite，入口`frontend/src/Workbench.vue`。
- 后端：FastAPI、Pydantic、SQLAlchemy、SQLite；模型服务适配在`backend/app/services`。
- `backend/tests`、`frontend/tests`：自动化测试；`docs`：使用说明、合成样例及测试辅助资料；`scripts`：安装和启动脚本。
- 默认本地数据库、录音及导出文件属于运行数据，不随源码提交。

## 开发验证

```bat
cd backend
.venv\Scripts\python.exe -m pytest -q
cd ..\frontend
npm test
npm run build
```

默认测试不等同于真实模型或麦克风验收。测试目录中的人工模型验证脚本可能产生费用，应阅读后再单独执行。

## 当前边界

AI生成内容需人工核查；原文逐字匹配不能保证语义判断正确。多主题会议需人工选择项目和任务。项目任务中相对日期的标准化及逾期提醒仍需完善。本版本面向本机受控使用，尚未提供企业级多用户权限和线上部署验收。

### 本机有多个Python版本

安装脚本要求Python 3.11或以上。自动检测失败时，在命令提示符中指定已安装的解释器路径后再运行安装：

```bat
set "PYTHON_EXE=C:\Python311\python.exe"
scripts\setup.bat build
```

将示例路径换成实际Python路径。已有虚拟环境若来自旧版本，需先备份并移出`backend\.venv`，再重新安装。
