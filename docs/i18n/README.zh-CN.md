<p align="center">
  <img src="../images/amadeus-l-banner.png" alt="Amadeus-L v3.7.1：开源桌面 AI 伴侣与智能助手，搭载模块化 Live2D 与换装系统" width="100%" />
</p>

<p align="center">
  <a href="../../README.md">English</a> &middot;
  <a href="README.ja.md">日本語</a> &middot;
  <strong>简体中文</strong> &middot;
  <a href="README.ko.md">한국어</a> &middot;
  <a href="README.ms.md">Bahasa Melayu</a> &middot;
  <a href="README.es.md">Español</a> &middot;
  <a href="README.pt-BR.md">Português (BR)</a> &middot;
  <a href="README.ru.md">Русский</a>
</p>

<p align="center">
  <a href="https://cmh95209.github.io/Amadeus-L/zh/"><img src="https://img.shields.io/badge/Website-Amadeus--L-e89624?style=flat-square" alt="Website" /></a>
  <a href="https://github.com/cmh95209/Amadeus-L/releases/latest"><img src="https://img.shields.io/badge/Release-v3.7.1-2ea043?style=flat-square" alt="Latest Release v3.7.1" /></a>
  <a href="https://discord.gg/qSYmSYkpuA"><img src="https://img.shields.io/badge/Discord-Join%20Server-5865F2?style=flat-square&logo=discord&logoColor=white" alt="Discord" /></a>
  <a href="https://www.reddit.com/r/AmadeusProject/"><img src="https://img.shields.io/badge/Reddit-r%2FAmadeusProject-FF4500?style=flat-square&logo=reddit&logoColor=white" alt="Reddit" /></a>
  <a href="../../LICENSE"><img src="https://img.shields.io/badge/License-AGPL--3.0-blue?style=flat-square" alt="License AGPL-3.0" /></a>
</p>

# Amadeus-L: 开源 AI 伴侣与桌面助手（《命运石之门 0》）

> **适用于 Windows、macOS 与 Linux 的免费开源 AI 伴侣与桌面助手。** 随时聊天、碰撞想法、阅读 PDF 文档、联网搜索、一起看 YouTube 视频，或只是在忙碌后与一位真正记得你的生动 Live2D AI 放松交流。

市面上大多数伴侣应用只是贴张静态立绘、套层浅薄记忆再按月收费的简陋角色扮演外壳。**Amadeus-L** 在工程上为超越现有伴侣应用与聊天应用而生，兼具真实日常能力与陪伴深度，同时保持免费、私密、完全由你掌控。

她的性格与语言习惯忠实取材自《*命运石之门 0*》（独立于牧濑红莉栖的独特角色），无论你是否看过动画，都能在桌面上拥有一位聪慧、敏锐、真正派得上用场的 AI 伙伴。我自己每天都在开发并使用它。

<p align="center">
  <img src="../images/live2d-outfits-showcase.png" alt="Amadeus-L 模块化 Live2D 换装系统：Holly in Merlot 圣诞装、系扣白大褂、敞开白大褂与棕色外套" width="100%" />
</p>

<table>
  <tr>
    <td align="center" width="33%">
      <img src="../images/screenshot-holly-outfit.png" alt="身穿 v3.7.1 圣诞装 Holly in Merlot 的 Live2D 与双语对话、她的内心想法" /><br />
      <sub><strong>Live2D 与她的内心想法</strong></sub>
    </td>
    <td align="center" width="33%">
      <img src="../images/screenshot-touch-menu.png" alt="敞开白大褂搭配轻触/长按触摸菜单与自然互动反应" /><br />
      <sub><strong>轻触/长按触摸菜单与自然反应</strong></sub>
    </td>
    <td align="center" width="33%">
      <img src="../images/screenshot-youtube-docs.png" alt="棕色外套结合 YouTube Watch Memory、PDF 读解与引用来源" /><br />
      <sub><strong>YouTube 观影记忆与文档桌面</strong></sub>
    </td>
  </tr>
</table>

<details>
<summary><h2>快速安装 (Windows &middot; macOS &middot; Linux)</h2></summary>

单个安装器即可在一个独立文件夹内自动配置好 Live2D 界面、GPT-SoVITS 语音、自研本地记忆引擎、YouTube 观影所需的 `yt-dlp` 以及可选的离线本地 AI（`llama.cpp`）。

### Windows (10 / 11)

下载并双击 [**Install Amadeus.bat**](https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/Install%20Amadeus.bat)，或在 PowerShell 中粘贴运行：

```powershell
Set-ExecutionPolicy -Scope Process Bypass; irm "https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/scripts/install_windows.ps1" -OutFile "$HOME\Downloads\install_windows.ps1"; & "$HOME\Downloads\install_windows.ps1"
```

### macOS (Apple Silicon 与 Intel，无需 `sudo`)

```bash
curl -fsSL https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/scripts/install_macos.sh -o install_macos.sh && bash install_macos.sh
```

### Linux (Ubuntu 22.04 / 24.04 与 Debian 12，无需 `sudo`)

```bash
wget -O install_linux.sh https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/scripts/install_linux.sh && bash install_linux.sh
```

**安装提示：**
- **Windows SmartScreen / 杀毒提醒：** 运行 `Install Amadeus.bat` 时点击 **更多信息 → 仍要运行**，或直接使用上面的 PowerShell 命令。
- **自定义安装目录：** 在 PowerShell 命令后添加 `-InstallDir "D:\Amadeus"`。
- **启动与更新：** 运行 `start_windows.bat`（macOS 为 `start_macos.command`，Linux 为 `start_linux.sh`）。后续可在 **设置 → 系统** 或通过 `Update Amadeus.bat` 一键更新（你的本地修改会自动备份在 `my-edits` 文件夹中）。
- **云端或自建服务器：** 打开 **设置 → 连接**，选择服务商或本地服务器，点击 **测试** 后保存即可。
- **固定版本与手动安装：** 每个 [GitHub Release](https://github.com/cmh95209/Amadeus-L/releases) 均提供版本锁定安装器，完整手动步骤见 [docs/manual-installation.md](../manual-installation.md)。

</details>

## Amadeus-L 核心参数一览

| 项目 | 详情 |
|---|---|
| **定位** | 开源桌面 AI 伴侣与智能助手（《命运石之门 0》Amadeus，没看过动画也能直接上手） |
| **支持平台** | Windows 10/11、macOS（Apple Silicon 与 Intel）、Linux（Ubuntu 22.04/24.04、Debian 12） |
| **离线内置 AI** | 内置 `llama.cpp` 运行 Gemma 4（6 GB+ 显存或 16 GB+ Apple Silicon），并支持 Ollama、LM Studio、vLLM、Basalt、Strata |
| **云端与账号** | Google Gemini / Vertex AI（原生 API）、OpenRouter、OpenAI、ChatGPT Plus/Pro 登录、DeepSeek、Groq |
| **记忆引擎** | 自研 12 层本地记忆 + 定制混合语义召回 + 可选本地文件核验（[了解更多](https://cmh95209.github.io/Amadeus-L/memory/)） |
| **形象与语音** | 模块化 Live2D（4 套服装、34+ 语音同步动画）+ 本地 GPT-SoVITS 5 种语音、17 种界面语言 |
| **日常工具** | YouTube 观影记忆、PDF/Word/图片/视频桌面、月度画廊、跨语言语义搜索、带来源联网搜索与天气 |
| **隐私与协议** | 100% 本地 SQLite 存储（支持 Tailscale 手机私密访问），GNU AGPL-3.0 免费开源 |

## 为什么 Amadeus-L 超越普通伴侣与聊天应用

- **自研 12 层本地记忆与嵌入引擎：** 专为长期日常相处打造，绝不是套壳现成 RAG 库。深度定制的本地嵌入流水线同时驱动跨标签页词义混合召回、跨语言全局搜索、文件检索与回复情绪线索。后台滚动摘要、自然衰减的短期情绪与感受、她持续记挂你的开放事项，以及在进入提示词前核实历史照片或 PDF 的可选本地判定模型，全部运行在缓存友好的提示词布局中。
- **模块化 Live2D 虚拟形象与换装系统：** 支持可切换 Live2D 模型与四套服装，包括 v3.7.1 全新 **Holly in Merlot** 圣诞装（轻点帽檐绒球还有俏皮互动！）、敞开白大褂、系扣白大褂和棕色外套。在设置中为她换装后，她会注意到自己的穿着并自然评价。搭配两种光照风格、脸红调节、可选 8K 贴图、34+ 组语音同步动画、直接触摸与轻触/长按触摸菜单；备选与经典 Live2D 模型也可在设置中随时切换。
- **媲美全能对话应用的桌面能力：** 贴入 YouTube 链接即可让她观看并把要点存入 Watch Memory，整场对话无需重看即可讨论。把图片、PDF、Word 或视频放到她的桌面上，按月浏览媒体画廊，按关键词或跨语言语义搜索全部历史对话，用分组和归档整理聊天，还能按需进行联网搜索（展示搜索理由与读过的网页）和实时天气查询。
- **她的内心想法与可见模型推理：** 每条回复后，她脑海中都会闪过一句只属于自己的小想法。要不要让你看到完全由她决定（就算追问被锁住的想法，她也可能拒绝）。你还可以按需开启 AI 模型推理摘要，并支持 ChatGPT 登录的推理等级。
- **5 种真实神经语音，17 种界面语言：** 她先用自然的原生日语思考并写出口语台词，再在同一轮内翻译为你选定的界面语言。GPT-SoVITS 在本地提供日语（默认）、英语、普通话、粤语与韩语配音。
- **一键离线内置 AI 或任意前沿模型：** 一键离线运行内置 Gemma 4（`llama.cpp`，6 GB+ 显卡或 16 GB+ 内存 Apple Silicon，并可在设置中自定上下文长度），也可接入 Ollama、LM Studio、Basalt、Strata、vLLM、Google Gemini、Vertex AI、OpenRouter、OpenAI、DeepSeek、Groq 或 ChatGPT Plus/Pro 账号。每个连接独立记住自己的模型与上下文上限。
- **私密且完全由你掌控：** 所有对话、记忆和文件都只保存在你自己的电脑上。内置 Tailscale 手机私密远程访问、按会话加载/卸载语音、记忆与本地模型的开关，以及更稳健的一键更新。

## 对话与语音工作原理

Amadeus 将“她说的话”与“你读的文字”解耦。即使你使用中文、英语或马来语聊天，她依然会先写出地道自然的日语台词，确保语音与记忆高度一致，随后再同步翻译成你的显示语言。

```text
你的消息 --> LLM --> 原生日语 --> GPT-SoVITS --> 语音 (JA / EN / ZH / YUE / KO)
                 \-> 你的语言 --> WebUI (17 种语言)
```

## 接下来做什么

每个版本都会在 6 GB 显存本地显卡与云端大模型上完成双端实测。完整记录见 [docs/latest-features.md](../latest-features.md) 与 [docs/changelog.md](../changelog.md)。

- **对话之外的内心生活：** 私密日记与周期性心跳关怀，让她在关闭页面后依然拥有连贯的生活感。
- **更鲜活的虚拟形象：** 更丰富的 Live2D 动态表现与自然动作导演系统。
- **共享桌面与屏幕感知：** 更聪明的多聊天联动，以及可置顶的桌面伴侣模式。
- **手机端与 AR 眼镜：** 配套手机应用及 Rokid AR 眼镜支持（原型开发中）。
- **更强的网页与智能体工具：** 在不破坏人设的前提下强化网页阅读与实用工作流。

## 文档与许可证

| 文档 | 内容说明 |
|---|---|
| [docs/latest-features.md](../latest-features.md) | 截至 v3.7.1 的完整功能清单 |
| [docs/using-amadeus.md](../using-amadeus.md) | 日常操作、换装、触摸菜单与桌面媒体技巧 |
| [docs/manual-installation.md](../manual-installation.md) | 详细手动安装与排错指南 |
| [docs/remote-access.md](../remote-access.md) | 通过 Tailscale 从手机安全远程访问 |
| [docs/long-term-memory.md](../long-term-memory.md) | 本地长期记忆与召回机制详解 |
| [docs/architecture.md](../architecture.md) | 代码结构、服务架构与端口说明 |
| [docs/common-issues.md](../common-issues.md) | 显卡、语音与本地服务常见问题 |
| [docs/changelog.md](../changelog.md) | 各版本更新日志 |
| [《命运石之门 0》Amadeus 详解](https://cmh95209.github.io/Amadeus-L/steins-gate-amadeus/) | 《命运石之门 0》中的 Amadeus 设定、与牧濑红莉栖的区别以及 Amadeus-L 的实现方式 |
| [同类项目对比](https://cmh95209.github.io/Amadeus-L/compare/) | 与其他《命运石之门》Amadeus GitHub 项目、Open-LLM-VTuber、SillyTavern、Jan 的客观对比 |
| [本地长期记忆](https://cmh95209.github.io/Amadeus-L/memory/) | 为什么 Amadeus-L 能在你自己的电脑上私密记住数月对话、共享文档、YouTube 视频与亲密关系 |
| [硬件要求与安装指南](https://cmh95209.github.io/Amadeus-L/guide/) | 显卡/内存要求、离线与云端配置说明 |

**许可证：** Amadeus-L 是自由开源软件，采用 [GNU AGPL-3.0-or-later](../../LICENSE) 许可证并附带针对 Live2D Cubism SDK 的第 7 条例外条款（详见 [NOTICE](../../NOTICE) 与 [docs/license.md](../license.md)）。本项目作为 reflectors02 原版 Amadeus 项目的独立延续分支持续开发。《*命运石之门*》与《*命运石之门 0*》角色版权归 MAGES Inc. 及相关权利人所有，仅限个人非商业同人用途。
