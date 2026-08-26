# Avatar Studio V3

一套面向 Windows 本地运行的 AI 数字人工作室：使用一张半身人物图和一段音频，生成带口型、表情与上半身动作的数字人视频。项目提供桌面启动器、便携运行环境、AI 组件安装器和安全自动更新。

> 当前版本：`3.1.0`。本项目追求本地可控、素材不离开电脑和 RTX 3060 可运行，并不宣称在模型能力、云端算力或商业服务上等同于 HeyGen Avatar IV/V。

## 主要能力

- **AI 半身动作**：EchoMimicV3 Flash 根据声音驱动头部、肩部和上半身动作。
- **口型精修**：MuseTalk 1.5 对说话区域进行二次同步。
- **声音克隆**：F5-TTS 可根据参考音频生成中文语音。
- **双生成模式**：AI 动作模式与更节省显存的稳定口型模式。
- **可描述的运动方式**：可用中文描述起始姿势、点头、抬臂、停顿、强调和复位方式，常见动作会自动转换为模型控制词。
- **动作稳定保护**：自动挑选清晰参考帧、固定原始身份特征、分块重叠融合，并提供手部与构图安全模式。
- **自然语速保护**：自然时长模式会检测过快英文/中文配音并自动放缓，减少口型和肢体动作过急。
- **可控参数**：动作幅度、动作风格、手部安全、参考帧、清晰度、随机种子和动作运动方式描述。
- **本地处理**：模型、参考素材、任务与成片都保存在本机。
- **桌面软件**：Windows 启动器自动启动本地后端并打开工作室页面。
- **安全更新**：从 GitHub Releases 检查新版本，只覆盖程序文件。

## 系统要求

- Windows 10/11 64 位
- NVIDIA 显卡；AI 半身动作推荐 RTX 3060 12GB 或更高
- NVIDIA 驱动支持 CUDA 12.1 运行时
- 建议至少 16GB 系统内存，32GB 更稳妥
- 建议预留 **45GB 以上**磁盘空间
- 首次安装模型需要稳定网络

模型与运行环境不会放进 Git 仓库或 Release ZIP。首次安装会下载 Node.js、FFmpeg、Python 环境、F5-TTS、MuseTalk、EchoMimicV3 及其权重；AI 组件合计约 30–35GB，实际占用会随缓存和生成结果增加。

## Windows 安装

### 普通用户

1. 打开本仓库的 **Releases** 页面。
2. 下载并运行 `AvatarStudioSetup.exe`。
3. 安装器会把软件安装到 `%LOCALAPPDATA%\AvatarStudioV3`，创建桌面快捷方式，并安装便携 Node.js 与 FFmpeg。
4. 如果电脑上已有旧版 `文档\音效翻译软件` 的完整模型，安装器会自动建立只读位置关联并直接复用，不复制、不移动也不删除原数据。
5. 启动软件后，点击页面中的 AI 组件安装按钮；也可双击安装目录里的 `安装数字人AI组件.cmd`。
6. 安装完成后重新打开 Avatar Studio V3。

Windows SmartScreen 可能在首次运行未签名的开源安装器时显示提醒。请核对 Release 中的 `SHA256SUMS.txt` 后再运行。

### 便携使用

1. 下载 `Avatar-Studio-V3-win-x64.zip` 并解压到一个可写目录。
2. 运行 `AvatarStudio.exe`。
3. 首次启动按提示安装便携运行环境和 AI 组件。

默认访问地址为：<http://127.0.0.1:8003/digital-human.html>

如需手动复用其他位置的模型与历史任务，可在软件安装目录创建 `data-location.txt`，第一行填写包含 `voice-studio` 文件夹的绝对路径。启动器只在该目录存在时使用它；更新器不会覆盖这个配置文件。

## RTX 3060 推荐设置

- 首次测试使用 3–8 秒音频与清晰的单人半身正面图。
- AI 动作模式使用 EchoMimicV3 Flash；显存紧张时改用稳定口型模式。
- 动作幅度先用默认值，出现大幅漂移时适当调低。
- 保持前景人物完整，避免手臂或下巴被图片边缘截断。
- 生成过程中不要同时运行其他高显存程序。

当前 EchoMimicV3 推理实现包含 BF16 建模、顺序 CPU offload、49 帧分块、8 帧重叠融合和原始身份锚定，针对 12GB 显存进行了优化。生成速度取决于视频长度、分辨率、显卡与是否启用口型精修。

## 自动更新与用户数据保护

启动器会读取 GitHub 最新 Release。发现新版本时，用户可选择下载更新包。更新器只把新版程序文件写入安装目录，**不会执行目录清空或旧文件批量删除**，并明确跳过以下持久目录：

- `voice-studio/models`：AI 模型
- `voice-studio/jobs`：任务记录
- `voice-studio/output`：生成成片
- `voice-studio/cache`：缓存
- `voice-studio/backups`：备份
- `voice-studio/downloads`：下载数据
- `voice-studio/.venv*`：Python 环境
- `voice-studio/engines` 与 `voice-studio/runtime`：本地引擎和运行时

发布包同样不包含这些目录。更新前仍建议对不可替代的参考素材和成片做独立备份。

## 从源码运行

```powershell
node avatar-server.js --port 8003
```

然后访问 <http://127.0.0.1:8003/digital-human.html>。后端需要 Node.js，视频处理需要 FFmpeg，AI 生成需要已安装的 Python 环境和模型。

构建 Windows 发布包：

```powershell
.\scripts\build-release.ps1
```

构建产物位于 `dist`：

- `AvatarStudioSetup.exe`
- `Avatar-Studio-V3-win-x64.zip`
- `SHA256SUMS.txt`

推送 `v*` 标签后，GitHub Actions 会验证 JavaScript/Python 语法、构建 Windows 程序并发布 Release 资产。

## 数据与隐私

所有输入素材和生成文件默认只在本机处理。不要把 `voice-studio` 下的模型、任务、输出、缓存或个人参考素材提交到 Git。项目的 `.gitignore` 已默认排除这些目录。

## 开源组件

本项目源代码采用 [MIT License](LICENSE)。EchoMimicV3、MuseTalk、F5-TTS、FFmpeg、Node.js、Wan2.1-Fun 及模型权重分别受各自许可证与使用条款约束，商业使用前请逐项核查。详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
