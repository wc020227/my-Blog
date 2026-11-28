# 证书、比赛和 AI 写作入门

这份教程从网页上的操作开始，再顺着代码读到数据库和模型。先登记一项成果，再完成一次草稿写作。每个练习都能在本机用虚构资料完成。

## 1. 在 Windows 启动项目

打开 PowerShell，进入博客目录。旧版升级时安装依赖和迁移各执行一次，之后直接运行最后一行即可。本机已准备 `.venv`。如果换了电脑，先按项目 README 创建虚拟环境。

```powershell
Set-Location 'C:\Users\22503\Desktop\blog'
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

用浏览器打开 <http://127.0.0.1:8000/>。如果提示端口占用，先访问该地址检查现有实例。在启动网站的原终端按 Ctrl+C 可以停止实例。第一次用后台时，另开 PowerShell，在项目目录执行 `.\.venv\Scripts\python.exe manage.py createsuperuser`，然后在右上角「工作台」登录。

数据库是 `data/blog.sqlite3`。证书、简历和项目附件在 `data/uploads/`。换机器或升级时一起备份。想隔离练习数据，可以按 [开发学习指南](LEARNING.md) 设置 `BLOG_DATA_DIR`。在 PyCharm 或 VS Code 中把解释器设为项目里的 `.venv/Scripts/python.exe`。

## 2. 录入和公开你的成果

1. 进入「工作台」→「证书与比赛」→「新建成果」。选择「证书」或「比赛」。
2. 填名称及颁发机构或主办方，再根据实际情况填取得日期、等级或成绩、个人角色、贡献说明和公开核验链接。写比赛贡献可以用三句话交代比赛任务、你的分工、怎么验证结果。
3. 在「证明附件」上传 PDF、JPEG、PNG 或 WebP，每份最多 8 MiB。勾选「公开这条记录」让访客在「成果」和「关于」看到它。勾选允许访客查看证明时，也要公开这条记录，才会提供下载链接。
4. 点击保存。用无痕窗口从导航进入「成果」，切换「证书」或「比赛」核对展示。若要公开原件，优先使用去掉证件号、签名和私密二维码的版本。
5. 更换附件时编辑原记录重新上传。移除附件可勾选「移除当前文件」并保存。取消公开后，原站内下载链接会返回 404。

### 从页面走到数据库

访问 `/desk/achievements/new/` 时，Django 用 `config/urls.py` 找到 `edit_entry`。这个视图在 `SECTIONS` 中找到 `AchievementForm`，表单从 `Achievement` 模型得到字段。保存时普通字段进入 SQLite，文件进入 `uploads`，数据库记下文件名。访客访问 `/achievements/` 时，后端只查询 `is_public=True` 的记录。下载视图还会检查 `proof_public`。这一判断放在后端，即使有人从别处拿到下载地址也一样适用。

动手试一次「只公开记录」和「同时公开证明」。在开发者工具的 Network 面板查看下载请求的 HTTP 状态码。 [数据模型](../journal/models.py) · [表单](../journal/forms.py) · [视图](../journal/views.py)

## 3. 整理长文和恢复旧版本

在正文里使用 `##` 和 `###` 写小标题。公开页有两个及以上小标题时会显示可折叠目录。点击目录会跳到相应小节。页面进入、卡片出现和等待动画分别由 `static/site.css` 与 `static/site.js` 控制。启用系统的「减少动态效果」会跳过非必要动画。

文章保存时会记录内容版本，相同内容连续保存不会重复生成。编辑页点击「版本历史」查看旧正文、摘要和标签。恢复会更新标题、摘要、分类、标签和正文，并保留恢复前的版本。当前发布状态、发布时间和置顶继续生效。已经公开的文章恢复后，访客会读到恢复后的内容。练习时可以先把文章保存为草稿。

试着保存「第一版」，重新编辑成「第二版」，再恢复第一版。检查历史列表是否能找回第二版。旧文章在升级后的第一次编辑时，会保留编辑前的内容。 [版本模型](../journal/models.py) · [版本页面](../templates/journal/desk/history.html)

## 4. 配置 DeepSeek 或 OpenAI

先在供应商的开发者平台创建 API Key 并配置余额或额度。Key 用于 API 调用计费。请把它保存在启动进程的环境变量或服务器 `.env`，避免放到文章、聊天框、Git 和 JavaScript。 [DeepSeek API](https://api-docs.deepseek.com/) · [OpenAI API 快速入门](https://developers.openai.com/api/docs/quickstart)

### 本地 Windows

先停止占用原端口的开发服务。在同一个 PowerShell 里设置 Key 并启动 Django。`Read-Host` 使用隐藏输入，粘贴后回车。

```powershell
Set-Location 'C:\Users\22503\Desktop\blog'
$env:DEEPSEEK_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host '输入 DeepSeek API Key' -AsSecureString)).Password
$env:BLOG_DEEPSEEK_MODEL = 'deepseek-v4-flash'
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

使用 OpenAI 时改设 `OPENAI_API_KEY` 与 `BLOG_OPENAI_MODEL`，模型填账号可用且支持 Responses 工具调用的型号，默认值为 `gpt-5-mini`。两家都配置后，站主可以从下拉框切换。关闭终端后，当前终端的环境变量随之失效。也可以用 `Remove-Item Env:DEEPSEEK_API_KEY` 清除，再重启站点。本地 Django 直接读取进程环境，Compose 则把 `.env` 中的配置注入容器。

### Linux 服务器

在服务器项目目录编辑现有 `.env`。只填写需要的供应商，下面的占位文字请换成实际值。保留已有的域名、Django 密钥和时区。

```dotenv
DEEPSEEK_API_KEY=替换为自己的密钥
BLOG_DEEPSEEK_MODEL=deepseek-v4-flash
OPENAI_API_KEY=
BLOG_OPENAI_MODEL=gpt-5-mini
```

```bash
chmod 600 .env
docker compose config --quiet
docker compose up -d --build
docker compose ps
```

重新登录工作台查看模型列表。先用短指令和虚构素材验证联网、模型权限与计费。DeepSeek 使用 Chat Completions 兼容接口及工具调用，OpenAI 使用 Responses。换模型时检查账号可用范围和工具调用能力。 [DeepSeek 工具调用](https://api-docs.deepseek.com/guides/tool_calls) · [Agents SDK 模型适配](https://openai.github.io/openai-agents-python/models/)

## 5. 让助手写一小部分文章

1. 在文章编辑页点「AI 写作」打开对话窗口，也可从工作台侧栏进入独立写作页。
2. 选择模型和任务。任务包括自由对话、列提纲、写指定小节、润色改写和核对素材。
3. 展开素材栏，粘贴参考文字，或选择最多 3 个 UTF-8 TXT、Markdown、含文字的 PDF。单文件最大 3 MiB，PDF 读取前 12 页，粘贴和附件累计提供至多 12000 字符。扫描 PDF 可以先做 OCR。
4. 在编辑器里可先选一段正文，再打开窗口并勾选「本轮附上正文选区或正文开头」。没选中文字就使用正文开头，最多 6000 字符。
5. 输入一句话，例如「只写个人分工，约 150 字，材料没写到的成绩标为待核实」。发送后能追问「保留第二段，第一段写具体一些」。回复后素材栏会收起，原素材留在表单，可展开修改。模型所见的内容包括当前材料和有限的最近对话，切换模型会把本次材料和最近对话交给选中的供应商。刷新页面会清空对话。
6. 审核回复后可复制 Markdown、追加到编辑器正文，或在独立页面存成新草稿。存草稿后继续编辑，按原有流程决定何时发布。

可以先用这份虚构材料练习。

```text
比赛主题是校园闲置物品交换。小组有四人。
我负责首页和物品检索界面，并录制三分钟演示。
小屏幕下让卡片从三列变成单列，并测试了表单提交。
作品已经提交，比赛组委会尚未公布奖项和排名。
```

先让助手写「我的分工与验证方法」，再让它核对段落中缺少证据的句子。存草稿前检查有没有把「尚未公布」改写成已经获奖。

## 6. AI Agent 在代码里如何工作

| 位置 | 负责什么 |
| --- | --- |
| [写作界面](../templates/journal/desk/writing_panel.html) | 模型选择、指令、素材和发送按钮 |
| [writing.js](../static/writing.js) | `FormData` 提交文本与文件，管理当前对话，展示回复 |
| [config/urls.py](../config/urls.py) | `/desk/writing/reply/` 和草稿保存路由 |
| [writing_views.py](../journal/writing_views.py) | 站主身份、CSRF、输入校验、并发限制和响应 |
| [writing_agent.py](../journal/writing_agent.py) | 素材提取、供应商适配、定义模型有权调用的工具 |
| [test_portfolio.py](../journal/test_portfolio.py) | 测试附件权限、恢复版本和模拟工具调用 |

用浏览器 DevTools → Network 看一次写作请求。Request 中有供应商标识、写作模式和本轮文字。Django 接到请求后在后端读取 API Key，并把选中的模型和工具交给 Agents SDK。模型可以返回 `read_material` 之类的结构化调用，例如要读第 1 份素材。SDK 调用 Python 函数后，将结果交回模型，模型再生成最终文字。此处工具有三个，分别列出素材、读取素材和读取明确附上的正文。保存草稿由独立的站主 POST 接口处理。

本项目选用 OpenAI Agents SDK 的 `Agent`、`Runner`、函数工具和模型适配器。模型运行限制在四轮内和 45 秒内，等待期间不持有 SQLite 写事务。LangGraph 的状态图、持久执行和人工审批适合作为下一阶段的学习材料。 [Agents SDK 工具指南](https://openai.github.io/openai-agents-python/tools/) · [LangGraph 概览](https://docs.langchain.com/oss/python/langgraph/overview)

## 7. 三个从易到难的源码练习

### A. 修改成果卡片间距

在 `static/site.css` 找到 `.achievement-card`，把内边距改为 `24px`。刷新成果页，然后用窄屏模拟器看长标题是否换行。用系统的「减少动态效果」查看动效开关的行为。

### B. 增加「生成摘要」模式

在 `writing_agent.py` 的 `ACTIONS` 添加 `summary`，指令写成「根据素材输出 120 字以内摘要」。在 `writing_panel.html` 给下拉框加 `<option value="summary">生成摘要</option>`。发送虚构素材，在 Network 看 `action=summary`。后端表单用 `ACTIONS` 统一生成合法选项。可加一条测试验证新模式确实进入 `generate_reply`。

### C. 给成果添加「赛题编号」

在 `Achievement` 增加一个 `blank=True` 的短文本字段，再把字段名加到 `AchievementForm.Meta.fields`。只有决定将它公开时才改 `achievement_card.html`。生成迁移、查看计划并在练习库运行。

```powershell
.\.venv\Scripts\python.exe manage.py makemigrations journal
.\.venv\Scripts\python.exe manage.py migrate --plan
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py test
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
```

确认旧成果仍能打开和保存。新成果填写编号后，再从编辑页和无痕公开页核对显示。把模型、表单、迁移和测试一起提交。更多基础练习见 [开发学习指南](LEARNING.md)。

## 8. 常见问题

| 表现 | 操作 |
| --- | --- |
| 窗口提示「连接写作模型」 | 检查实际启动服务的终端或容器是否收到 Key，然后重启 |
| 模型接口返回 401、402 或 404 | 分别核对密钥、账户额度与模型名 |
| 模型返回 429 | 提示上一条仍在处理时等回复。供应商的 429 则检查平台限额 |
| PDF 无法提取文字 | 用 PDF 阅读器选一段文字试试，扫描件可以先 OCR，或换 TXT 和 Markdown |
| 成果公开后附件仍不可下载 | 检查是否已保存附件，并打开附件单独的公开开关 |
| 线上样式仍是旧版 | 重建镜像，并在 Network 检查加载的静态文件版本 |

上线前需要验证服务器到所选供应商的连接，并实测公网 HTTPS 和备份恢复。操作在 [服务器部署手册](DEPLOYMENT.md)。
