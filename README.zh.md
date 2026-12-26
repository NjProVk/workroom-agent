<div align="center">

<img src="sim_gui/frontend/brand/logo-animated.svg" width="96" alt="Workroom Agent logo">

# Workroom Agent

**在你自己的 GPU 上运行 AI 智能体的桌面应用。**

面向本地模型和云端 API 的编程智能体，从单个聊天到多智能体流程图。<br>
读取你的代码，经你批准后修改，并执行命令。<br>
它让提示词缓存保持可用，长对话在你的 GPU 上依然快速，在云端依然省钱。

**即用预设：** llama.cpp · Strata · Ollama · LM Studio · vLLM · Jan · OpenRouter · Claude · OpenAI · DeepSeek · Groq ·
Mistral · Together AI · Fireworks · xAI — 或任意 OpenAI-compatible 地址。

[![Tests](https://github.com/NjProVk/workroom-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/NjProVk/workroom-agent/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/release/NjProVk/workroom-agent?include_prereleases&sort=semver)](https://github.com/NjProVk/workroom-agent/releases)
[![License](https://img.shields.io/badge/license-Apache%202.0-0b7f74)](LICENSE)
![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-2b6cb0)
![macOS](https://img.shields.io/badge/macOS-11%2B-2b6cb0)
![Linux](https://img.shields.io/badge/Linux-supported-2b6cb0)
![Download](https://img.shields.io/badge/download-ready%20to%20run-2f855a)
![Models](https://img.shields.io/badge/models-llama.cpp%20%C2%B7%20any%20OpenAI--compatible-0b7f74)
![Languages](https://img.shields.io/badge/interface-15%20languages-6b46c1)

[English](README.md) · [العربية](README.ar.md) · [বাংলা](README.bn.md) · [Deutsch](README.de.md) · [Español](README.es.md) · [Français](README.fr.md) · [हिन्दी](README.hi.md) · [한국어](README.ko.md) · [Polski](README.pl.md) · [Português](README.pt.md) · [Русский](README.ru.md) · [Українська](README.uk.md) · [اردو](README.ur.md) · [Tiếng Việt](README.vi.md) · **中文**

[下载](#download) · [功能概览](#what-it-does) · [功能演示](#see-it-work) · [全部功能](#all-features) · [常见问题](#faq)

</div>

<br>

![一条消息：智能体制订计划，经批准后编辑，运行测试并报告结果](docs/media/hero.webp)

<sub>一条消息就能看到基于实际代码制订的计划和任务清单、在本次会话获批的编辑、运行前展示的每条命令、通过的测试，以及各自在单独标签页中的每项更改。视频录自应用本身，只有模型回复是预先编排的，以控制视频长度（[scripts/demo](scripts/demo)）。</sub>

<a name="what-it-does"></a>
## 功能概览

- **本地运行。** 聊天、设置和 API 密钥都保存在你的磁盘上。应用只连接你选择的模型服务器（llama.cpp、Ollama、Strata 或任何兼容 OpenAI 的 API），以及你自己开启的服务，例如通知。如果你要求使用自己的模型，应用还会从 GitHub 下载引擎、从 Hugging Face 下载模型，而且只在你点击标有其大小的按钮之后才会开始。
- **单张 GPU 也够快。** 智能体常常让模型服务器重新读取整段对话。Workroom Agent 让每次请求的提示词开头保持一致：规划步骤共用这个开头，工具列表也不变，历史记录则按服务器读到的样子保存每条消息。llama.cpp 和 Strata 都能复用缓存，每条回答都会显示有多少 token 来自缓存。
- **99% 来自缓存，在 OpenRouter 上实测。** 2026 年 12 月 16 日检查：一天内发送的 6.17 亿输入 token 中，6.11 亿来自缓存，只有 613 万是重新读取的。原因与本地模型相同：历史记录按服务商读到的样子保存每条消息，系统提示词也保持不变。此外，每个聊天都会向 OpenRouter 发送自己的 `session_id`，让聊天留在持有其缓存的服务商那里。Claude 以及由 Alibaba 提供的 Qwen 只有在请求要求时才会缓存；应用会自动提出这一要求。
- **在 Anthropic 自己的 API 上也有 99.4% 来自缓存。** 2026 年 12 月 15 日使用 Claude Fable 5.2 工作一小时的实测：3264 万输入 token 中，3244 万（99.4%）从缓存读取，20 万（0.6%）是新内容并写入缓存供下一次请求使用，只有 118 个 token（0.0004%）未经缓存读取。应用会在每个请求的末尾为 Claude 的缓存加上标记，因此下一个请求能在缓存中找到之前的全部内容。
- **审批与撤销。** 编辑和命令可以先等你批准。你可以逐块查看改动，撤销整轮操作（包括其命令所做的更改），并为每个工具设置规则：允许、询问或拒绝。
- **关了就是关了。** 文件、文件夹乃至整个项目都可以对 AI 模型关闭。密码或令牌有自己的名称，模型只看到名称，永远看不到真实值（[docs/LOCKS.en.md](docs/LOCKS.en.md)）。
- **你的其他电脑也行，包括屏幕。** 通过 SSH 的服务器、核对六位数字后的笔记本、手机：智能体在其中一台或整组上运行命令，并传输文件。把一台电脑的屏幕向它开放，它就能看到那块屏幕，并使用那里的鼠标和键盘；期间那块屏幕上一直显示带停止按钮的提示牌。
- **可自定义。** 主题、图标、带独立标签页和面板的扩展，以及工具调用前后的钩子。界面已翻译成 15 种语言。
- **通知。** Telegram、ntfy、Matrix、Zulip、Slack、Discord、Gotify、Pushover、电子邮件、Lark、飞书、Mattermost 或 Webhook。审批和问题可以在 ntfy、Matrix、Zulip、Telegram 或你自己的服务器上直接回复。新增一个服务只需一个 Python 文件。
- **自动化。** Webhook 可以从 CI、cron 或任何脚本启动智能体。流程图把多个智能体连成一个流程，例如一个开发者和一个使用其他模型的审阅者。Webhook 可以运行整个流程图，把服务器的错误报告变成修复，并在你睡觉时完成审查、验证、推送和部署。页面、文件夹或服务器有变化时，监控会告诉你；你在浏览器里演示过一次的事，之后不用模型也能重做。`--server` 可在无窗口模式下运行全部功能。

<a name="see-it-work"></a>
## 功能演示

### 半分钟即可开始

首次运行只问三件事：语言和外观、模型，以及工作文件夹。模型方面，应用会推荐一个适合这台电脑的，点一下按钮就能下载并启动；也可以使用在本机找到的、正在运行的 llama.cpp、Strata、Ollama、LM Studio、vLLM 或 Jan；还可以用你的密钥连接云服务（OpenRouter、Claude、OpenAI、DeepSeek、Groq、Mistral 等），应用会先验证密钥再保存。

![首次运行：语言、界面大小、为这台电脑挑选的模型、在本机找到的服务器、第一个任务](docs/media/setup.webp)

### 由应用启动你的模型服务器

选择引擎和一个预设：单个对话用完整上下文、多个对话和子智能体、显存较少，或仅用处理器。应用会找到程序，列出你电脑上已有的模型（Strata 自己的模型、Ollama 的模型，以及来自 LM Studio、Hugging Face 和你的文件夹的 GGUF 文件，每个都带上它的视觉文件），并写出将要运行的命令。然后启动服务器，等到它应答，并在应用关闭时停止它。

![模型服务器：预设、本机上的模型、它在 Strata 中的名称、启动](docs/media/servers.webp)

### 自己的模型和云端，点一下就切换

给每个连接起个名称保存下来：你电脑上的模型、OpenRouter、Claude。点一下，应用就切换到另一个连接。也可以只让某一个聊天使用其他连接的模型：菜单会说明它要先读取这个聊天的多少内容，其他聊天仍用原来的模型。每个连接都有自己的模型、上下文大小和生成设置，密钥只会发送到它自己的服务器。

![三个已保存的连接，点一下就切换；然后只为一个聊天换用云端模型，其他聊天保持不变](docs/media/connections.webp)

### 与智能体共用控制台

每个聊天都有自己的 shell（Windows 上是 PowerShell，Linux 上是 bash），新聊天在发出第一条消息前也一样。你运行命令后，智能体会在收到下一条消息时看到它。智能体在同一个 shell 中运行命令，你也能实时看到。

![你执行一条命令，智能体在同一个控制台中接着工作](docs/media/console.webp)

### 屏幕上的任何内容都可以问

在任何程序中按 `Ctrl+Alt+S`。屏幕会稍微变暗：点击一个窗口，或框选屏幕的一部分，然后提问，回答会写在旁边的小卡片上。点击 **在聊天中继续**，它就会变成一个聊天。应用只在这时查看屏幕；图片第一次发往某台服务器之前，卡片会先询问你。

![在变暗的屏幕上点选一条错误消息，在旁边的卡片上输入问题，回答就写在那里，同一段对话再作为聊天打开](docs/media/screen.webp)

### 在你的其他电脑上也能工作，包括屏幕

通过 SSH 添加服务器，或者添加隔壁房间的笔记本：在它上面运行一条命令，再核对六位数字。智能体就能在那里运行命令，一台电脑或整组电脑都行，还能双向传输文件。把设备的屏幕向它开放，它就能看到那块屏幕，并像在这台电脑上一样使用那里的鼠标和键盘：读出程序的提示，按下任何命令都按不了的按钮。通过 SSH 也可以：那台电脑上只需要有 Python。在 Windows 和使用 X11 的 Linux 上功能完整。Wayland（只能查看，需要装有 `grim`）和 Mac 的部分已经写好，但还没有在真实的电脑上试过。

- **你不打开，它就关着**，每台设备单独设置：只能查看，或者也能控制。在你允许更多之前，询问的卡片会在截图上标出鼠标要点击的位置。
- **坐在那块屏幕前的人优先。** 智能体查看期间，那块屏幕上会显示一个提示牌，按上面的按钮会立即停止一切；有人在用鼠标或键盘时，智能体会等待。
- **它看到的，你也看到。** 截图就在回答里。截图会发送给聊天所用的模型，并留在你电脑上的聊天里，不会留在那台设备上。

![笔记本上的发票程序打不开：智能体查看它的屏幕，用命令启动已停止的数据库，再在那里按下 Retry](docs/media/devices.webp)

### 画出无法用文字表达的内容

请智能体提供几个选项，它就会使用你的主题配色直接在回复中画出来。它可以绘制设计稿、示意图或小图表，也可以并排展示多个方案。点击图中的按钮，所选内容就会填入消息输入框，由你发送。图示在沙箱中运行，无法访问应用或互联网，点击一下就能查看代码。

![回复中画出了同一张表的两种布局，点击其中一种就会把所选方案填入消息输入框](docs/media/visuals.webp)

### 哪里要改，就指哪里

在智能体的浏览器中打开你的网站，点击 **指出**，再点击你想改的地方：一个按钮、一个标题、一处间距。在每一处写明要改什么，一个页面或多个页面都可以，然后合成一条消息一起发送。智能体知道每一处是哪个元素，以及它的样式写在哪里。在它的回答下方，你会看到每一处修改前后的样子，还有一个按钮可以全部恢复原样。

![在页面上指出两处，各写几个字；智能体修改代码，每一处都显示修改前后的样子](docs/media/point.webp)

### 演示一次，之后自动重做

在智能体的浏览器中点击 **录制**，照平常那样做一件事：登录、选择月份、下载账单。应用会把它写成通俗易懂的步骤，去掉点错的地方，密码则从“密钥”中获取，不会录下来。从此应用会自己完成这件事，不需要模型：通过按钮、按计划，或者由监控触发。在付款、发送或删除的步骤之前，以及网站有变化时，它会询问你。

![在网站上录制一次下载，用文字写出的步骤，然后由应用重做，账单已放进项目](docs/media/actions.webp)

### 先给你看计划的研究

开启研究模式，提出一个需要查资料的问题。搜索之前，智能体会先给出研究计划：它如何理解问题、要查清哪些内容、在哪里搜索。你可以直接开始，换一个深度，或写下需要修改的地方。随后它会同时发出多条查询（使用内置服务，或你自己的 SearXNG、付费 API），把页面读成文本，记下带引文的发现并由应用对照页面核对，最后在回答中引用读过的页面。

![一个问题、研究计划、同时发出的多条查询、读过的页面，以及带来源的回答](docs/media/research.webp)

### 它记住了什么，一目了然

智能体的笔记就是一个你可以阅读和修改的页面。每条笔记都写明来自哪里、有效多久、派上过多少次用场。过时的笔记会移到“过往”，两条相互矛盾的笔记会并排显示，由你选择。回答下方有一行折叠的文字，列出这次回答真正用到的笔记。

![一条回答，下方一行列出它所依据的两条笔记；然后是“记忆”页面：两条相互矛盾的笔记，选中了其中一条，过时的笔记在“过往”中](docs/media/memory.webp)

### 每个子智能体都有独立标签页

把任务的一部分分给子智能体。每个子智能体都有自己的对话和标签页。主智能体等待时，你可以查看子智能体读取内容和推理的过程，也可以让它在后台运行。主智能体会汇总结果。启用 llama.cpp 槽位后，子智能体会占用一个空闲槽位，或者应用会将聊天缓存临时保存到服务器磁盘，从而避免之后重新读取聊天。

子智能体遇到阻碍时会先问主智能体，主智能体根据聊天内容回答。只有主智能体解决不了的问题才会交给你。也可以让子智能体使用 **设置 → 其他模型** 中的模型，连接不同的服务器或提供商，并在独立标签页中工作。

![两个子智能体分别审核：一个向主智能体提问并得到回答，另一个使用其他提供商的模型](docs/media/agents.webp)

### 流程图：画出你的智能体团队

绘制负责规划、编程或审核的模块。每个模块都有独立的系统提示词、工具（全部、只读、指定工具或无工具）、MCP 和子智能体。打开模块的高级设置，即可配置其模型和提供商、推理、温度等参数，以及 MCP 服务器、工具和允许使用的子智能体数量。连接这些模块，用自己的话写出每条连线的条件，例如“测试失败”或“布局已更改”。模块读取条件后选择路径。也可以使用现成的模板：总是、有把握时、没把握时或提及某项内容时。主模块按完成条件检查结果，如需修改，就退回再做一轮，可以继续模块的对话或重新开始。流程图上的“完成”卡片定义完成条件、可先执行的检查，以及完成后执行的操作：通知、提交、推送或部署。如果检查（例如测试）失败，输出会发送回你选中的模块。
([docs/SCHEMES.en.md](docs/SCHEMES.en.md))

![一个流程图：用自己的话写连线条件，审核模块使用独立模型，任务退回一次后完成](docs/media/schemes.webp)

### 每个智能体只获得所需的权限和工具

在流程图中，每个模块都有独立的工具、MCP 服务器、模型和权限。这里，负责调研的智能体可以通过 network 服务器访问互联网，但只能使用该服务器的 `http_request` 工具来阅读服务的最新文档。负责编程的智能体无法访问互联网，也无法使用 MCP，只能使用分配给它的文件工具。需要网上的信息时，它会向负责调研的智能体提问，由后者查找并回答。同样，你可以只让负责检查数据能否安全发送的模块获准向外发送数据。

![负责调研的智能体可以上网，负责编程的智能体无法上网。后者提问，前者阅读最新文档并回答](docs/media/access.webp)

<sub>视频中的文档页面由本机提供。对这个页面的请求通过应用自带的 network 服务器发送。</sub>

### Webhooks：随时调用智能体

每个 webhook 都有自己的地址、令牌、文件夹和指令。通过 `curl`、CI 或脚本的错误处理程序向它发送消息和文件，智能体就会开始工作。完成后，应用可以提交并推送更改、运行命令并向手机发送通知。运行期间的批准请求会发到双向通知渠道。在服务器上，`main.py --server` 可以无窗口运行。 ([docs/WEBHOOKS.en.md](docs/WEBHOOKS.en.md))

![夜间任务失败后调用 webhook。智能体修复代码，并在编辑和推送前通过手机上的 ntfy 请求批准](docs/media/automation.webp)

<sub>手机画面叠加在视频上。画面显示应用实际发送到本地 ntfy 服务器的内容，按钮也通过该服务器发送回复，和 ntfy 应用中的行为相同。</sub>

### 服务器自行修复：Webhook 运行流程图

Webhook 可以启动流程图来代替单个智能体。凌晨 3 点，你的服务器上的解析器出故障，错误处理程序把日志发给 webhook。接下来，流程图在自己的文件夹中处理。负责修复的智能体从日志中找出原因并修正代码。主模块审查修复，然后运行解析器进行验证。验证失败时，任务会连同运行输出退回给负责修复的智能体。随后，流程图推送修复，将解析器重新部署到服务器，并向你的手机发送通知，说明哪里出了故障以及采取了什么措施。无需有人守着。 ([docs/WEBHOOKS.en.md](docs/WEBHOOKS.en.md#a-scheme-instead-of-the-agent))

![服务器上的解析器崩溃并发送日志。流程图修复代码、审查修复、运行解析器、推送并部署变更，然后向手机发送通知](docs/media/oncall.webp)

<sub>服务器终端和手机画面叠加在视频上。它们显示的是解析器修复前后的实际输出，以及应用实际发送到本地 ntfy 服务器的内容。</sub>

### 替你留意各种变化

把要查看的页面、新闻源、文件夹、服务器或命令交给应用，并说明什么情况值得注意：价格跌破某个数值、出现新内容、服务器没有响应。查看和比较由普通代码完成，只有在你想要的地方才会询问模型。事情发生时，应用会在电脑上或手机上告诉你，智能体还可以提前准备好下一步。每个监控都有日志。 ([docs/WATCHERS.en.md](docs/WATCHERS.en.md))

![为页面上的价格设置监控，价格跌破设定的数值，智能体的草稿已经准备好](docs/media/watchers.webp)

### 学点新东西

写下你想学什么，例如“数学备考”或“零基础学吉他”，以及想在哪天之前学会。一个模型制定计划，另一个讲解并回答你的问题，第三个出题，第四个不看答案把题做一遍；没有通过检查的内容绝不会出现在你的课上。课程由应用本身来带：凡是能计算的，它都会重新算一遍；它记得你弄混过什么，并让每项内容在你忘记之前再次出现。

已经会一些了？最多十道小题就能看出你会多少，计划会从你现在的水平开始。讲得简略还是详细由你决定，可以针对整门课程，也可以只针对一个主题。加入你自己的教材，每节课就会按教材来讲，并注明页码。无论用你自己的模型还是云端模型，这一切都一样好用。

下面是已经试过的一些课程，以及你在课上做什么：

- **语言**：“旅行英语：酒店、咖啡馆、问路”。你把前台的对话排好顺序，用词块拼出句子，写下自己会怎么说；讲解始终用你自己的语言。
- **编程语言**：“用 Python 写小程序”“给网页写 JavaScript”。你说出程序会输出什么，填上缺少的部分，排好代码行，再自己写一个。
- **网络防护**：“从零开始：别人怎样入侵，又该怎样防护”。你找出钓鱼邮件的破绽，选择安全的做法；接着是链接、密码、两步验证，以及被入侵后先做什么。
- **求职面试**：“准备测试工程师面试”。你找出测试用例里错误的一步，写缺陷报告，分清各种测试。
- **学校与爱好**：八年级化学、欧洲各国首都、用手机拍出好照片、从零学吉他。

![输入目标，按周生成计划，拼句子时出错并得到讲解，再向老师提问](docs/media/learning.webp)

### 模型看不到你的密钥

只要把 `.env` 关闭一次，无论云端模型尝试什么工具或命令，都看不到其中的内容；你自己的模型只有在你允许时才能看到。智能体仍然可以把密钥从你的代码移到这个文件里：卡片会显示它想添加的那一行，文件的其余部分保持关闭，在你同意之前不会写入任何内容。 ([docs/LOCKS.en.md](docs/LOCKS.en.md))

![把密钥从代码移到已关闭的 .env：卡片上是要添加的那一行，之后代码从那里读取密钥](docs/media/envline.webp)

### 改主意了？撤销整个回合

每个回合都会保留所改文件的副本。查看更改后，点击两次即可还原。之后的回合也会一起撤销，智能体会收到文件已还原的通知。

![一个回合中的文件、差异和撤销结果](docs/media/undo.webp)

### 所有更改一目了然

逐行查看回合中的文件更改，并与聊天开始时的状态或 Git 比较。可以逐项、逐段批准编辑，也可以一次批准整个会话中的编辑。

![会话中的更改和一个文件的差异](docs/media/changes.png)

### 时间花在哪里？

轮次时间线先用文字说明：这一轮等待什么最久，哪个步骤用时最多。然后列出这一轮的步骤，每个步骤都标出用时和发生的时间；短步骤和子智能体点击即可展开。在设置中可以选择详细视图，其中数据更多：智能体和每个子智能体各有一条时间条，可以放大到单个步骤，还能看到它们各自的服务器缓存。

![轮次时间线：用文字说明最长的等待，显示时间占比，以及这一轮的各个步骤和它们发生的时间](docs/media/timeline.png)

### 自定义外观

一键切换主题，设置窗口后面的聊天会立即更新。你可以添加自己的 SVG、GIF 或 WebP 动画，在模型推理或工具运行时播放。

![依次切换主题，然后显示自定义思考动画](docs/media/customize.webp)

### 使用你的语言

English、العربية、বাংলা、Deutsch、Español、Français、हिन्दी、한국어、Polski、Português、Русский、Українська、اردو、Tiếng Việt 和 中文。

![依次展示全部十五种界面语言](docs/media/languages.webp)

<a name="download"></a>
## 下载

可直接运行的构建包在 **[发布页面](https://github.com/NjProVk/workroom-agent/releases/latest)**，内含 Python 和应用运行所需的所有组件。

| 系统 | 文件 | 用法 |
|---|---|---|
| Windows 10/11 | `WorkroomAgent-<version>-windows-x64-setup.exe` | 为当前用户安装，无需管理员权限。应用会添加到“开始”菜单，可在原位置更新。 |
| Windows 免安装版 | `WorkroomAgent-<version>-windows-x64-portable.zip` | 解压到任意位置并运行 `Workroom Agent.exe`。 |
| macOS 11+（Apple 芯片 / Intel） | `WorkroomAgent-<version>-macos-arm64.dmg` / `-macos-x64.dmg` | 将 *Workroom Agent* 拖到“应用程序”。 |
| Linux x64 | `WorkroomAgent-<version>-linux-x64.AppImage` | 用 `chmod +x` 添加执行权限后运行。 |
| Linux x64 文件夹版 | `WorkroomAgent-<version>-linux-x64.tar.gz` | 解压后运行 `./workroom-agent`。`./install-desktop-entry.sh` 会将应用添加到菜单。 |
| 任意系统，精简版 | `WorkroomAgent-<version>-source.zip` | 约 7 MB，需要 Python 3.11+。解压后，在压缩包的 `app/` 文件夹中依次运行 `setup` 和 `start`。 |

旁边的 `SHA256SUMS.txt` 列出了各文件的校验和。构建包尚未签名。Windows 可能提示 *Windows 已保护你的电脑*（**更多信息 → 仍要运行**）。macOS 首次打开时，右键点击应用并选择 **打开**。

每个文件还附有 GitHub 的构建来源证明：`gh attestation verify <FILE> --repo NjProVk/workroom-agent` 可确认它由本仓库的发布工作流构建。

**你还需要** Google Chrome 或 Microsoft Edge。应用会使用其中一个浏览器的应用窗口。如果两者都没有，就使用内置窗口。此外还需要一个模型，可通过 [llama.cpp](https://github.com/ggml-org/llama.cpp) 的 `llama-server`、Ollama、LM Studio 或兼容 OpenAI 的 API 提供。

**首次运行**时，设置向导会询问语言和外观，在本机查找模型服务器或用你的密钥连接云服务，最后询问工作文件夹。随时可通过 **设置 → 连接** 重新打开向导。应用每天在 GitHub Releases 检查一次新版本，可在 **设置 → 关于** 关闭。Windows 安装程序可以覆盖更新并保留聊天和设置。通过 **设置 → 配置档** 可将设置导出到一个文件以便在其他电脑使用，文件不含密钥。

<details>
<summary><b>从源代码运行</b></summary>

引擎包含在这个仓库中（`agent_sim/`），克隆一次即可获得全部代码。

在 Windows 上：

```powershell
git clone https://github.com/NjProVk/workroom-agent.git
cd workroom-agent
.\setup.bat      # 创建 .venv 并安装应用和引擎的依赖
.\start.bat      # 打开 Workroom Agent
```

在 macOS 或 Linux 上：

```sh
git clone https://github.com/NjProVk/workroom-agent.git
cd workroom-agent
./setup.sh       # 用 Python 3.11+ 创建 .venv（Mac 上先运行 brew install python@3.12）
./start.sh       # 打开 Workroom Agent
```

在 Mac 上，通过 **设置 → 关于 → 创建快捷方式** 将 *Workroom Agent.app* 添加到“应用程序”文件夹，之后可用 Launchpad 或 Spotlight 找到。快捷键中 ⌘ 的作用与 Ctrl 相同。在 Windows 上，同一按钮会将应用添加到“开始”菜单。

```powershell
.\start-console.bat    # 带控制台窗口启动，可查看应用输出
.\.venv\Scripts\python.exe main.py --project "D:\work\my-project" --data-dir "D:\agent-data"
.\.venv\Scripts\python.exe main.py --qt-window   # 使用内置 Qt 窗口代替 Chrome/Edge
```

在各个目标系统上运行 `python packaging/build_bundle.py full` 生成发布文件，精简包使用 `source`。添加版本标签后，`.github/workflows/release.yml` 会生成所有发布包。

</details>

<details>
<summary><b>无窗口控制台</b></summary>

同一套安装也可以作为终端智能体运行。`--cli` 在当前终端启动引擎自己的控制台，并使用启动时所在的文件夹。Qt 不会加载。

```powershell
.\start-cli.bat                 # 从克隆的仓库运行（macOS 和 Linux 上用 ./start-cli.sh）
.\start-cli.bat --mode chat     # 所有参数都会传给控制台。用 --help 查看列表
workroom-cli.cmd                # 在 Windows 构建包中，位于 Workroom Agent.exe 旁边
```

使用 macOS 或 Linux 构建包时，为启动程序添加 `--cli`（`./workroom-agent --cli` 或 `Workroom Agent.app/Contents/MacOS/Workroom Agent --cli`）。控制台从 `agent_sim/config.ini` 或 `~/.agent_sim/config.ini` 读取连接设置，可复制 `agent_sim/config.ini.example` 来创建配置。使用构建包时，请使用 `~/.agent_sim/config.ini`，因为更新会替换应用文件夹。

</details>

<a name="all-features"></a>
## 全部功能

<details>
<summary><b>聊天和工作区</b></summary>

- 工作区包含名称、一个或多个文件夹及其中的聊天，以树形结构展示。
- 同时使用多个聊天，每个聊天都有独立的引擎进程、权限、记忆和 MCP 连接。
- 新聊天由模型自己命名，名称写在第一次回答的第一行。你自己起的名称绝不会被改动。
- 两个聊天并排、长聊天目录、书签、自己的笔记和可筛选的全局搜索。
- 编辑、删除或重新发送消息，从任意消息创建聊天分支，或重新生成回复并保留旧版本。
- “询问此内容”：选中回复中的文本，即可在下一条消息中引用。
- 回复中可包含使用主题配色绘制的设计稿、示意图和小图表，点击其中的按钮即可将回复填入消息输入框。
- 回答中的媒体：智能体通过路径或链接提到的图片、GIF、视频或音频会直接显示在对话中，点击即可放大。GIF 可以在打开前保持静止；来自网络的文件只有在你允许时才会获取。
- 回复中的文件路径可点击。点击会打开相应文件的指定行或显示文件更改。
- 拖放或粘贴图片和文件。
- 询问屏幕上的任何内容：在任何程序中按 `Ctrl+Alt+S`，选取一个窗口或屏幕的一部分，小卡片就会在旁边回答。点击“在聊天中继续”，它就会变成一个聊天。
- 从引擎命令行导入会话，将聊天导出为 Markdown 或 HTML。
- 已删除的聊天保存在回收站。数据库每天备份。

</details>

<details>
<summary><b>智能体如何工作</b></summary>

- 权限模式（更改前询问、接受编辑、仅规划、完全访问）以及允许、询问和拒绝规则。
- 智能体用几句话说明每条命令的用途，说明显示在聊天、后台命令列表和批准卡片中的命令上方。
- 每个回合前的规划步骤，可读取项目，也可针对每条消息开关。
- 输入框上方实时显示智能体的任务清单。
- `/goal <condition>` 让聊天逐轮继续工作，直到检查确认已满足条件。
- 子智能体可以在后台或逐一运行，每个都有自己的对话和标签页。子智能体工作时可以给它发消息：它的记录下方有输入框，它会在当前步骤结束时读到。
- 智能体运行期间发送的消息会等待当前步骤结束。点击 **立即发送** 则可直接送达。
- 模型推理过久时可选择“停止思考”，之后模型会根据已有结论继续。
- 技能：`/skill-name task` 会用你的消息运行已安装的技能，`/skills` 会列出技能。
- 你自己的斜杠命令（设置 → 命令）：一个名称和一段文本，文本中留有位置放你在命令后输入的内容。命令可以发送这段文本、把它放进消息框、用它开始新聊天，或交给子智能体。
- MCP 服务器，提供互联网访问（去除多余内容的网页文本、API 和 DNS）和智能体操控的浏览器，你可以观察浏览器的操作，也可以接管。
- 钩子可在工具调用前后执行你的脚本，用于检查、拒绝、修改参数或运行代码检查器。
- 撤销一个回合时，会还原智能体写入的文件和控制台命令修改的文件。每个聊天在一个隐藏的 Git 仓库中保存副本，不会改动项目自己的 `.git`。
- 记忆：智能体在所有聊天中通用的笔记，以及每个项目自己的笔记，每条都写明来自哪里、有效多久、派上过多少次用场。回答下方的一行列出用到的笔记；项目说明保存在 `AGENTS.md` 中。
- 演示一次：在浏览器面板中录制你在网站上做的事，之后应用会自己重做，不需要模型，可以通过按钮、按计划，或者由监控触发。密码不会被录制；付款、发送或删除之前会询问你。
- 监控：应用会留意页面、新闻源、数值、文件夹、服务器或命令，出现你所说的变化时，就告诉你，或者给智能体布置任务（[docs/WATCHERS.en.md](docs/WATCHERS.en.md)）。
- 学习：为任何目标准备的课程。你选择的模型负责制定计划、讲解和出题；应用会先弄清你已经会什么，检查每道题后再给你看，把握进度，并带你复习快要忘记的内容。每个主题讲得简略还是详细，由你决定。
- 更强模型的帮助：当应用自身的记录显示聊天的模型卡住时，会有一张卡片提议询问另一个模型，并写明大致费用和将要发送的原文。
- 你的其他电脑、服务器和手机（设置 → 设备）：智能体可以在那里运行命令、传送文件，还能看到你向它开放的屏幕并使用那里的鼠标和键盘；每次调用都会询问，卡片上写明具体的设备。
- 研究：智能体同时执行多条查询，阅读页面，摘录原文做笔记，并在回答中引用读过的来源。应用会核对引文。内置方案适用于技术、科研、新闻等问题。可使用内置搜索服务（DuckDuckGo、Wikipedia、arXiv、OpenAlex、GitHub、Stack Overflow），也可添加自己的 SearXNG 实例或付费 API 等服务。 首次搜索前，智能体会先展示研究计划（它的理解和要查清的内容），并等待你的回答。
- 在回答流式输出时去掉其他文字：本地模型在另一种语言的文本里夹带的中文或西里尔字母单词。文件名或命令中含有外形相同的另一种字母的调用会被暂缓一次。
- 智能体逐个完成的任务队列，附带总结；以及按聊天正在做什么排列的看板。
- 每轮结束时运行项目自己的检查（代码检查、测试、构建），失败的内容交回智能体。
- 回答下方的一行说明：最后一次修改之后检查了什么、什么没有通过、什么没有完成，依据应用自身的记录，不询问任何模型。
- 项目资料库：由 PDF、Word、Markdown 和网页组成，智能体可在其中搜索并引用。
- 需要 JavaScript 的网站通过隐藏的 Chrome 读取，页面的每个请求都像智能体自己的请求一样经过检查。
- 局域网内的手机页面。
- 定时任务和桌面通知。

</details>

<details>
<summary><b>始终由你掌握的内容</b></summary>

- 锁：对 AI 模型关闭的文件、文件夹、名称模式和整个项目。每个请求发出之前，它们的内容都会被剪掉；你自己的模型可以读取你允许的内容（[docs/LOCKS.en.md](docs/LOCKS.en.md)）。
- 用名称代替的密钥：密码或令牌只需记录一次，模型在它的位置看到的是 `[[SECRET:name]]`。只有工具运行时才会填入真实值，而且会先询问你，说明是哪个密钥、发往哪里。
- 智能体可以向已关闭的 `.env` 添加一行，而看不到文件的内容。
- 工作中遇到的密钥和密码，无论是否命名，都会对本机以外的模型隐藏。
- 含有密钥的提交或推送会先询问你，卡片上列出相关的文件和行。
- 如果某个 MCP 工具在你第一次看到之后被它的服务器改动过，它会被暂缓，直到你看过改了什么。
- 两项规则：既读过外部内容、又接触过私密数据的聊天，向外发送任何内容之前都会先询问你。
- 安全计划：为获得授权的安全测试划定范围，包括目标、速率和每个请求的日志（[docs/SECURITY_PROGRAMS.en.md](docs/SECURITY_PROGRAMS.en.md)）。

</details>

<details>
<summary><b>通知、Webhooks 和流程图</b></summary>

- 通知渠道包括 Telegram、ntfy、Gotify、Pushover、Slack、Discord、电子邮件（SMTP）、Lark、Feishu、Mattermost、Matrix、Zulip 以及带自定义请求正文模板的通用 JSON webhook。每个渠道都可以选择通知事件：回合完成或失败、批准请求、问题、智能体主动发送的消息、webhook 任务或流程图。
- 双向渠道可以回答智能体：ntfy（按钮）、Matrix（文字或 👍 / 👎）、Zulip（文字）、Telegram（按钮和回复），以及你自己的服务器（通过通用 webhook）。单向渠道只能接收。应用采用最先收到的回复。
- 自定义渠道只需在渠道文件夹放入一个 Python 文件。“设置”中的表单由该文件中的字段生成（[docs/CHANNELS.en.md](docs/CHANNELS.en.md)）。“复制给 AI 的指南”可生成说明，让 AI 帮你编写文件。
- Webhook 有独立的令牌、文件夹、指令和权限模式。运行后可执行 Git 提交或推送、运行命令并发送通知，也可查询状态地址。无屏幕设备可使用 `--server`（[docs/WEBHOOKS.en.md](docs/WEBHOOKS.en.md)）。
- 流程图通过条件连接模块，每个模块都有自己的提示词、工具、MCP 和子智能体。主模块检查结果并退回未完成的工作。可以设置步骤上限和运行结束后的操作（[docs/SCHEMES.en.md](docs/SCHEMES.en.md)）。

</details>

<details>
<summary><b>本地模型</b></summary>

- 一键使用你自己的模型：应用根据这台电脑的显卡和内存挑选引擎构建版本和模型，下载它们（中断或暂停不会丢失进度），核对 SHA-256，启动模型，并让它给出一次回答和一次工具调用。引擎、构建版本、模型、文件夹以及 Hugging Face 镜像都可以更改。
- 已保存的连接：你电脑上的模型和云服务放在一起，点一下就切换，每个聊天保留自己的连接。
- 由应用启动的模型服务器（设置 → 模型服务器）：llama.cpp、Strata、Ollama、LM Studio、KoboldCpp、vLLM 或你自己的命令，配有预设。程序和模型在本机上查找，模型的视觉文件随之带上，服务器会一直被关注直到应答。
- 规划请求复用工作请求的内容，因此两者共享服务器缓存。
- 历史记录按服务器读到的样子保存每条消息，连同计划和工作笔记，因此下一个请求以上一个请求开头。只在请求结束处保留缓存的服务器（Strata、使用混合模型的 llama.cpp）只需读取新的部分。
- 权限模式和需要批准的工具随你的消息发送。延后加载的工具通过同一个固定工具调用，工具列表保持不变。
- llama.cpp 槽位：每个聊天保留自己的槽位，子智能体使用空闲槽位。使用 `--slot-save-path` 时，如果其他任务使用了该槽位，聊天缓存会先保存在服务器磁盘，之后再载入。
- 上下文计量采用服务器返回的数据，并支持自动压缩。模型不再响应时，应用会停止等待。因网络中断的回合会重试，必要时改用备用模型。
- 可以引导的压缩：你对摘要保留哪些内容的长期说明、固定后逐字保留的消息，以及被替换的消息完整保存在聊天文件夹中，供智能体查阅。摘要本身在聊天自身已缓存的请求中撰写。
- 查看所有聊天的统计数据，包括按日期和模型统计的 token、耗时和缓存用量，以及耗时最长的回合。

</details>

<details>
<summary><b>界面</b></summary>

- 15 种语言，使用阿拉伯语和乌尔都语时整个窗口左右翻转；浅色、深色和自定义主题。可以让 AI 根据内置格式指南生成 JSON，再粘贴到应用中。
- 无障碍：界面缩放和文字大小、更易读的字体、高对比度、适合色盲的颜色、左手布局、单手按键、屏幕阅读器（[docs/ACCESSIBILITY.en.md](docs/ACCESSIBILITY.en.md)）。
- 自定义图标、徽标和动画，在模型推理或工具运行时播放 SVG、GIF、WebP 或 PNG。
- 扩展是运行在沙箱中的小模块，可放在标签页、面板或输入框下方的一行中（[docs/EXTENSIONS.en.md](docs/EXTENSIONS.en.md)）。
- 语音输入连接自己的语音识别服务器（whisper.cpp 或兼容 OpenAI 的服务器）。
- 用系统语音或你自己的语音服务器朗读回答；会跳过代码、链接和表格。
- 各种操作均可使用键盘快捷键，也有命令面板和系统托盘图标。

影响智能体工作方式的功能都可以在“设置”中关闭。

</details>

<a name="faq"></a>
## FAQ

**支持哪些模型？** 任何通过兼容 OpenAI 的 API 提供的模型。应用针对 llama.cpp 的 `llama-server` 优化，支持其提示词缓存、槽位及 token 计数。Ollama、OpenRouter 和其他兼容服务器也可以使用。擅长工具调用的模型效果更好，因为智能体通过工具编辑文件和执行命令。

**我的代码会发到哪里？** 只会发送到你配置的模型服务器。如果使用本地 llama.cpp，数据会留在你的电脑上。

**为什么引擎是独立的？** 引擎（仓库中的 `agent_sim/`）也可作为控制台智能体独立运行（`--cli`）。桌面应用为每个聊天运行一个引擎进程，并保留引擎自身的配置。

**我的数据在哪里？** 在应用数据文件夹中，可通过 **设置 → 关于** 打开。里面有 SQLite 聊天记录、设置、笔记本和附件。Windows DPAPI 或 Linux 的系统密钥环会保护 API 密钥。`scripts/recover_chats.py` 可在文件夹副本中查找已从数据库删除的聊天。

**支持 macOS 吗？** 可以用 `./setup.sh` 和 `./start.sh` 运行，并在“应用程序”中创建应用。目前还没有在实体 Mac 上测试，欢迎反馈运行结果。

**可以用手机回复智能体吗？** 可以。在“设置 → 通知”配置 Telegram、ntfy、Matrix 或 Zulip，就能从对应渠道收到批准请求和智能体的问题，并直接回复。 局域网内的手机还可以打开专属页面（设置 → 手机）：查看聊天、审批、给智能体发消息和查看改动的文件；用电脑上显示的代码进入。

**用真实模型测试过吗？** 测过，2026 年 12 月在 Windows 上测了两次，每次 23 个场景：从普通聊天到需要批准的编码任务、子智能体、MCP 服务器、流程图和研究。第一次用本地的 Qwen4 35B-A3B（Q6，由 Strata 提供，单张显卡）：没有崩溃，但发现了 13 个 bug。第二次通过 OpenRouter 用云端的 DeepSeek V4.1 Flash，并加上了 Webhook 和内置浏览器：又发现四个。全部已修复，随后第二次的所有场景在修复后的代码上全部通过；结果是在磁盘上核对的，而不是听模型怎么说。最后这一轮花费 0.09 美元。尚未用模型试过的有：Linux（那里会运行自动化测试）、macOS、通知渠道、手机页面和语音。作者自己每天都在用 Workroom Agent 跑本地和云端模型。

## 已知限制

- 将聊天缓存写入磁盘需要用 `--slot-save-path` 启动 llama.cpp。长对话的文件会占数百 MB 到数 GB。
- 文件及差异视图只读，由智能体执行编辑。
- 流程图每次运行一个模块，暂不支持并行分支。
- 已为 macOS 做好准备，但还没有在实体 Mac 上测试。

## 开发

```powershell
.\.venv\Scripts\python.exe -m pip install pytest playwright psutil numpy
.\.venv\Scripts\python.exe -m playwright install chromium   # 仅在未安装 Chrome 时运行
.\.venv\Scripts\python.exe -m pytest -q tests
```

测试使用真实引擎（`agent_sim/`）以及按脚本回复的本地 OpenAI 兼容服务器，不调用真实模型。`scripts/demo/record.py` 用同样的方式录制上面的 GIF，需要 ffmpeg。引擎本身的测试：`.\.venv\Scripts\python.exe -m pytest -q agent_sim/tests/regression --noconftest`。用真实模型跑过的情况见 [FAQ](#faq)。

每次提交前都由 `scripts/check_private.py` 检查文件。`setup` 会启用该钩子，也可用 `git config core.hooksPath .githooks` 手动启用。检查会拦截来自引擎文件夹的技能、MCP 工具、`config.ini`、聊天和密钥，也会拦截提到用户主目录的文件。

```text
workroom-agent/
├── main.py                 # 入口：打开窗口，或用 --cli 启动控制台（sim_gui/launch.py）
├── agent_sim/              # 引擎：智能体、工具、MCP、技能、子智能体和控制台
├── sim_gui/
│   ├── app.py              # 启动和备用 Qt 窗口
│   ├── web_host.py         # Chrome/Edge 窗口、本地 WebSocket 和页面
│   ├── bridge.py           # 页面请求、聊天、流式传输
│   ├── channel_hub.py      # 通知渠道：卡片和回复
│   ├── webhooks.py         # webhook 服务器及其运行记录
│   ├── schemes.py          # 流程图：模块、连线和主模块
│   ├── terminal_host.py    # 聊天控制台
│   ├── engine/             # 引擎进程：worker、模型队列、槽位、钩子、审核等
│   ├── services/           # 设置、存储、搜索、技能、统计、语音、控制台、渠道等
│   ├── frontend/           # 界面的 HTML、CSS 和 JavaScript 以及翻译
│   └── builtin_extensions/ # 回合时间线
├── scripts/                # 翻译、聊天恢复、演示录制及私密文件检查
├── docs/                   # 指南、扩展和主题格式、架构、媒体
├── packaging/              # Windows、macOS 和 Linux 的发布包
└── tests/
```

HTML、CSS 和 JavaScript 负责呈现界面。进程、权限、文件、设置、密钥和存储由 Python 处理。无需安装 Node.js，也无需构建前端。

## 翻译

界面文本位于 [sim_gui/frontend/locales](sim_gui/frontend/locales)，源文件是 `en.json`。要添加语言，请复制 `en.json`，用语言代码命名文件（`pt-BR.json`），翻译各字段的值并设置 `languageName`。[scripts/locales.py](scripts/locales.py) 可检查每种语言是否完整：

```powershell
python scripts/locales.py check            # 检查每种语言是否包含全部字符串及相同的 {placeholders}
python scripts/locales.py missing todo     # 导出缺失的英文字符串，每种语言一个文件
python scripts/locales.py merge todo       # 合并已翻译的文件
```

应用各部分的详细说明见 [docs/GUIDE.zh.md](docs/GUIDE.zh.md)。

## 许可证

[Apache License 2.0](LICENSE)。可自由使用、修改和分发，包括商业用途；请保留版权和许可声明。
