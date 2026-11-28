# 留白手记 · 小白前后端学习手册与上线安全指南

欢迎来到你的个人博客源码世界！这份手册专门为零基础或刚入门的同学编写，不堆砌黑话，直接用你手头这套正在运行的**「留白手记」**项目作为活教材，带你从 0 搞懂前端、后端、数据库，以及如何安全地把它部署到阿里云 2核2G 服务器上。

> 想先跑起来看效果？请看项目根目录的 [README.md](../README.md)；想对照做进阶练习，可以看 [开发学习指南](LEARNING.md)。

---

## 第一章：网站全景图——把网站想象成一家「精品餐厅」

很多初学者一看到几十个文件就头晕，其实整个网站的分工就像一家餐厅的运转：

| 餐厅角色 | 对应的网站技术 | 本项目里的真实文件 |
| :--- | :--- | :--- |
| **门口保安 / 迎宾** | **Caddy（反向代理与 HTTPS）** | [Caddyfile](../Caddyfile) |
| **前台接待员** | **URL 路由（urls.py）** | [config/urls.py](../config/urls.py) |
| **后厨主厨** | **Django 视图（views.py）** | [journal/views.py](../journal/views.py) |
| **食材仓库与账本** | **SQLite 数据库 + 模型（models.py）** | [journal/models.py](../journal/models.py)、`data/blog.sqlite3` |
| **点菜单与质检员** | **表单校验（forms.py）** | [journal/forms.py](../journal/forms.py) |
| **摆盘模板** | **HTML 模板（templates）** | [templates/base.html](../templates/base.html)、[templates/journal/](../templates/journal/) |
| **装修与灯光** | **CSS 样式表** | [static/site.css](../static/site.css) |
| **服务员小机关** | **JavaScript 交互脚本** | [static/theme.js](../static/theme.js)、[static/site.js](../static/site.js) |
| **集装箱打包** | **Docker & Docker Compose** | [Dockerfile](../Dockerfile)、[compose.yaml](../compose.yaml) |

### 一次访问是怎么发生的？（请求流程图）

```text
访客浏览器
   │  1. 输入网址 https://你的域名/articles/1/
   ▼
Caddy（监听 80/443 端口）
   │  2. 帮你处理好 HTTPS 加密锁，加上安全响应头，转发给 Django
   ▼
config/urls.py（路由分发）
   │  3. 匹配到 path("articles/<int:pk>/", views.article, name="article")
   ▼
journal/views.py -> article(request, pk=1)
   │  4. 向数据库查询：id=1 且「已公开、已到发布时间」的文章
   ▼
journal/models.py（Article.objects.published()）
   │  5. 翻译成 SQL 去 data/blog.sqlite3 取回文章标题、正文、标签
   ▼
templates/journal/detail.html + templates/base.html
   │  6. 把文章数据填进 HTML 模板空位，生成完整的网页 HTML
   ▼
访客浏览器收到 HTML
   │  7. 自动再请求 /static/theme.js、/static/site.css、/static/site.js
   ▼
页面渲染完成！（排版、深色模式、目录高亮、代码复制按钮全部就位）
```

### 你必须记住的两个核心概念

1. **后端（Backend）**：运行在你的服务器上的程序（本项目是 **Python + Django**）。它负责：判断谁能看什么（权限）、去数据库读写数据、校验上传的文件安不安全、把数据填进模板发给浏览器。**访客永远看不到后端的 Python 源码和数据库密码。**
2. **前端（Frontend）**：下载到访客浏览器里运行的代码（**HTML + CSS + JavaScript**）。
   - **HTML** 是骨架（哪里是标题、哪里是文章段落、哪里是按钮）。
   - **CSS** 是皮肤和布局（字体、留白、暖米色/深色主题、手机端自适应）。
   - **JavaScript（JS）** 是动态交互（按 `Ctrl+K` 弹出搜索框、点击切换深色模式、代码一键复制、图片点击放大）。

---

## 第二章：全链路追踪——对照项目真实代码看懂「读」和「写」

学习编程最快的方法，不是背语法，而是**顺着一条线把真实代码走通**。

### 场景 A（读数据）：打开首页 `/` 发生了什么？

1. **找路**：浏览器请求 `/`，Django 先看 [config/urls.py](../config/urls.py#L10)：
   ```python
   path("", views.home, name="home"),
   ```
   意思是：空路径（首页）交给 `views.home` 函数处理。
2. **备菜**：打开 [journal/views.py](../journal/views.py)，找到 `home(request)`：
   - 调用 `filtered_articles(request)` 拿出最新 3 篇公开文章（`articles[:3]`）。
   - 调用 `get_profile()` 拿出站主头像旁边的昵称与简介。
   - 查出最新 3 个公开项目（`Project.objects.published()[:3]`）。
   - 查出热门标签（`public_tags().order_by("-total", "key")[:10]`）和公开数量统计（`site_stats`）。
   - 最后用 `render(request, "journal/home.html", {...})` 把这些数据交给模板。
3. **摆盘**：打开 [templates/journal/home.html](../templates/journal/home.html)：
   - 顶部写着 `{% extends 'base.html' %}`，意思是「继承公共外壳（导航栏、搜索框、页脚）」。
   - `{{ profile.display_name }}` 会被替换成你的昵称；`{% for entry in articles %}` 会把 3 篇文章循环渲染成 3 行。

### 场景 B（写数据）：在工作台保存一篇文章发生了什么？

1. **守门员拦截（权限检查）**：
   工作台的所有视图函数头上都戴着一顶「帽子」——装饰器 `@owner_required`（定义在 [journal/views.py](../journal/views.py)）。
   - 如果访客没登录，直接踢回登录页 `/login/`。
   - 如果登录了但不是站主超级管理员（`is_superuser`），直接返回 `403 Forbidden`（拒绝访问）。
2. **浏览器提交表单（POST 请求）**：
   打开 [templates/journal/desk/form.html](../templates/journal/desk/form.html)，你会看到：
   ```html
   <form class="stack-form editor-form" method="post" enctype="multipart/form-data">
     {% csrf_token %}
   ```
   - `method="post"` 表示「我要往服务器提交/修改数据」（只读页面用 `GET`，修改数据必须用 `POST`）。
   - `{% csrf_token %}` 是一张**防伪通行证**，防止坏人诱导你在别的网页偷偷提交请求到你自己的博客。
3. **质检与入库（Forms + Models）**：
   `edit_entry` 收到 POST 数据后，交给 `ArticleForm`（在 [journal/forms.py](../journal/forms.py)）检查标题长度、标签格式、定时时间是否合理。检查通过（`form.is_valid()`）后：
   - 用 `ArticleRevision.capture(...)` 保存一份历史版本快照，方便以后反悔回滚。
   - 保存文章到 `data/blog.sqlite3`，并用 `messages.success(...)` 显示绿色成功提示条，最后 `redirect` 跳回列表页。

---

## 第三章：前端入门精讲（HTML / CSS / JS）

### 1. HTML 与 Django 模板语法（只需掌握 4 个符号）

打开任意模板（如 [templates/base.html](../templates/base.html)），HTML 就是用 `<标签>` 包裹内容：`<header>` 是页头，`<nav>` 是导航，`<main>` 是主体，`<article>` 是一篇文章，`<footer>` 是页脚。

Django 模板只在标准 HTML 里加了 3 种小语法：
- `{{ 变量 }}`：把后端传来的值显示出来，例如 `{{ entry.title }}`。Django 会**自动转义**危险字符（把 `<script>` 变成纯文本），天然防 XSS 注入。
- `{% 指令 %}`：控制逻辑，比如 `{% if ... %} ... {% endif %}` 条件判断、`{% for ... in ... %}` 循环、`{% url 'articles' %}` 根据路由名自动生成 `/articles/`。
- `{{ 内容|过滤器 }}`：对变量加工，比如 `{{ entry.published_at|date:'Y.m.d' }}` 把时间格式化为 `2026.11.27`，`{{ entry.body|markdown_html }}` 把 Markdown 转成 HTML。

### 2. CSS 变量与深色模式（为什么改 1 处颜色全站都能变？）

打开 [static/site.css](../static/site.css) 开头，你会看到 `:root { --paper: #f8f7f2; --green: #345640; ... }`：
- **`--paper` 这类以 `--` 开头的是 CSS 变量**（就像给颜色起了绰号：「纸张底色」「墨绿主题色」）。
- 下面紧接着的 `:root[data-theme="dark"]` 重新定义了同一批变量在深色模式下的颜色。
- 当你在网页右上角点击月亮图标时，JS 只需要做一件事：`document.documentElement.dataset.theme = "dark"`，整个网站的所有卡片、文字、边框就会瞬间切换为深色！

**响应式布局（手机和电脑都能看）**：
- CSS 里用了 **Grid 网格**（如 `.home-grid` 把首页分为左栏文章 + 右栏作者卡片）和 **Flex 弹性布局**（让导航链接和标签自动排成一行并换行）。
- `@media (max-width: 640px) { ... }` 表示「当屏幕宽度小于 640px（手机）时生效的规则」，自动把双栏变成单栏、收起导航菜单。

### 3. JavaScript（JS）与「严格安全策略（CSP）」

打开 [static/site.js](../static/site.js) 和 [static/theme.js](../static/theme.js)，看看前端交互是怎么写的：
1. **找元素**：`document.querySelector("[data-theme-toggle]")` 找到页面上的切换按钮。
2. **绑事件**：`button.addEventListener("click", () => { ... })` 监听用户点击。
3. **改界面或发异步请求**：
   - 比如点击「回到顶部」，调用 `window.scrollTo({ top: 0, behavior: "smooth" })`。
   - 比如工作台点击「预览 Markdown」，用 `fetch("/desk/preview/", { method: "POST", ... })` 在不刷新整个页面的情况下，悄悄把你写的 Markdown 发给后端渲染成 HTML 再塞回页面。

> **小白必问：为什么本项目不在 HTML 里直接写 `<script>...</script>`，而要专门新建一个 `static/theme.js`？**
> 因为在 [Caddyfile](../Caddyfile) 中，我们开启了非常严格的 **CSP（内容安全策略）**：`default-src 'self'`。它禁止网页运行任何内联 `<script>` 标签，只允许运行来自自己域名 `/static/` 下的独立 `.js` 文件。这样就算万一有人想注入恶意脚本，浏览器也会直接拦截，安全性极高！

---

## 第四章：后端入门精讲（Python + Django）

### 1. 数据模型（`journal/models.py`）就是你的「数据库设计图」

传统开发要手写很多 SQL 建表语句，Django 用 Python 的 `class`（类）来定义数据库表：
- **一个类 = 一张表**（如 `Article` 文章表、`Project` 项目表、`Goal` 求职目标表、`Experience` 经历表、`Achievement` 证书比赛表）。
- **一个属性 = 一列字段**（如 `title = models.CharField("标题", max_length=140)`）。
- **表与表的关系**：一篇文章可以有多个标签，一个标签也可以对应多篇文章，这叫**多对多关系**（`ManyToManyField(Tag)`）。

### 2. ORM（不用手写 SQL 也能查数据库）

在 Django 里，你用 Python 语法就能查库：
- 查全部公开文章：`Article.objects.published()`
- 只查「学习笔记」：`Article.objects.published().filter(kind="note")`
- 查某篇文章并防报错：`get_object_or_404(Article.objects.published(), pk=pk)`（找不到或未公开时直接返回 404）。

### 3. 数据库迁移（`makemigrations` 和 `migrate` 是干嘛的？）

当你修改了 `journal/models.py`（比如给某张表加了一个新字段）时，Python 代码改了，但 `data/blog.sqlite3` 文件里的表结构还没变。
- `python manage.py makemigrations`：对比「代码里的模型」和「之前的记录」，自动生成一份**「改表说明书」**（存放在 `journal/migrations/`）。
- `python manage.py migrate`：真正把这份说明书执行到 SQLite 数据库文件里，**保留已有数据的同时把新列加上**。

### 4. 隐私与附件权限是怎么保护的？

很多人担心：我上传了 PDF 简历、比赛证明或项目源码 ZIP 到服务器，别人会不会猜个链接直接下载走？
在本项目里，答案是**不会**！原因如下：
- 上传的附件保存在 `data/uploads/`（对应 `settings.py` 的 `MEDIA_ROOT`），**并没有配成公开静态目录**。访客直接访问 `/uploads/xxx.pdf` 会直接得到 `404`。
- 所有附件下载必须经过 [journal/views.py](../journal/views.py) 里的专门视图函数：
  - `resume`：检查 `if not profile.resume_public and not owner(request.user): raise Http404`
  - `project_attachment`：检查项目本身已公开 **且** `attachment_public=True`
  - `achievement_proof`：检查记录本身已公开 **且** `proof_public=True`
- 就连你上传时的原文件名（比如 `张三_身份证号_简历.pdf`），在保存时都会通过 `attachment_path` 自动重命名成随机 UUID（如 `profile/8f3a1c...pdf`），防止文件名泄露信息或路径穿越攻击。

---

## 第五章：5 个小白动手实战练习（安全练手，不怕搞坏）

建议先在 PowerShell 里新建一个**练习专用数据库**，这样怎么改都不会影响你自己的正式内容：

```powershell
$env:BLOG_DATA_DIR = Join-Path (Get-Location) 'data/learning'
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py seed_demo
.\.venv\Scripts\python.exe manage.py createsuperuser
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8001
```

打开浏览器访问 `http://127.0.0.1:8001/`，开始以下 5 个任务：

1. **练习 1（改前端样式）**：打开 [static/site.css](../static/site.css)，找到 `:root` 里的 `--green: #345640;`，临时改成你喜欢的颜色（比如海蓝色 `#23577a`），刷新浏览器（可能需要按 `Ctrl + F5` 强刷缓存），体验 CSS 变量如何一键换肤，最后改回来。
2. **练习 2（改首页文案）**：打开 [templates/journal/home.html](../templates/journal/home.html)，找到 `学习 · 实践 · 思考`，改成你自己的座右铭，保存并刷新首页。
3. **练习 3（用命令行直接操作数据库）**：运行 `.\.venv\Scripts\python.exe manage.py shell`，输入以下 Python 代码亲眼看看 ORM 是怎么查数据的：
   ```python
   from journal.models import Article
   for a in Article.objects.published():
       print(a.pk, a.title, a.word_count, a.reading_minutes)
   ```
4. **练习 4（按 F12 观察网络请求）**：在浏览器按 `F12` 打开开发者工具 → 切到 **Network（网络）** → 在博客右上角搜一个词，看看浏览器发出的 `/search/?q=...` 请求、HTTP 状态码 `200`、以及响应返回的 HTML。
5. **练习 5（运行自动化测试）**：在终端执行以下命令，看看工程师是如何用代码自动测试「私密文章会不会泄露」「登录暴力破解会不会被拦截」的：
   ```powershell
   .\.venv\Scripts\python.exe manage.py test
   ```

---

## 第六章：阿里云 2核2G 部署与个人信息安全必修课

这是你最关心的问题：**「我在工作台填了很多个人信息并上传附件，部署到阿里云 2核2G 服务器后，会容易被人攻击、盗取个人信息吗？」**

### 1. 先说大实话：公网服务器确实会被「扫描」，但「被扫描 ≠ 被攻破」

只要你的服务器有公网 IP，上线几分钟内就会有全世界的自动化扫描机器人来敲门（扫 SSH 22 端口弱密码、扫 `/wp-login.php`、`/.env`、`/.git` 等常见漏洞路径）。这就像把门店开在大街上，每天都有人路过试着推一下门。

**好消息是：只要基础安全做到位，绝大多数自动化脚本根本进不来。** 你的这个博客项目相比市面上很多重型博客或开源 CMS，天生更轻量、更耐打：
- **没有暴露常见重灾区接口**：没有开放注册、没有评论区垃圾注入、没有 WordPress/PHPMyAdmin 那种老牌高频漏洞路径、甚至没有开启 Django 默认的 `/admin/` 后台。
- **登录防暴力破解**：[journal/views.py](../journal/views.py) 的 `OwnerLogin` 对**单个 IP** 和**单个用户名**分别做了限流——连续输错 8 次密码直接锁死 10 分钟（返回 `429`），能同时防住单 IP 爆破和换 IP 撞库。
- **附件与私密数据强隔离**：求职目标（`Goal`）、草稿、私密文章、未勾选公开的简历/经历/证书附件，在视图层和查询层全部被拦截，直接请求文件路径也会返回 `404`。
- **现代 HTTP 安全防线**：[Caddyfile](../Caddyfile) + [config/settings.py](../config/settings.py) 启用了自动 HTTPS（传输加密，公共 Wi-Fi 下防窃听）、严格 CSP（防 XSS）、`HttpOnly + Secure + SameSite=Lax` Cookie（防会话劫持）、CSRF 保护、`X-Frame-Options: DENY`（防点击劫持）、`nosniff`（防伪装文件嗅探）。
- **容器隔离与非 root 运行**：[Dockerfile](../Dockerfile) 用普通低权限用户 `blog` 运行网站，就算极端情况下 Python 进程出问题，攻击者也拿不到宿主机 root 权限。

### 2. 依然存在的风险点（小白一定要知道！）

再稳的程序，如果**运维习惯**或**信息摆放**出了问题，照样有风险：
1. **密码太简单或密码复用**：如果你的站主密码是 `123456`、`admin123`，或者和其他被泄露过的网站共用密码，再强的代码也挡不住别人用撞库字典直接登录你的工作台。
2. **服务器 SSH 登录没加固**：很多新手买完阿里云直接用密码登录 `root`，被爆破进服务器底层，那对方就能直接拷走你的整个 `data/blog.sqlite3` 数据库文件！
3. **2核2G 内存虽够跑本博客，但怕突发构建/恶意刷请求导致 OOM（内存耗尽卡死）**：本博客日常内存很低（Caddy + 1 个 Gunicorn 进程 + SQLite），但执行 `docker compose build` 或同时遇到大并发爬虫时，2G 内存如果没开 Swap 虚拟内存可能会瞬间卡死。
4. **一旦服务器本身被攻陷（或忘记取消「公开」勾选）**：SQLite 数据库默认是明文存储在你的服务器磁盘上的。如果服务器 SSH 被破，或者你在工作台不小心把「允许访客下载简历」勾上了，上面的信息就会被直接读走。

### 3. 个人信息「红 / 黄 / 绿灯」存放指南（最实用！）

在把个人信息填进工作台之前，请对照这张表做分类：

| 安全等级 | 可以放什么？ | 处理建议 |
| :--- | :--- | :--- |
| 🟢 **绿灯（放心放）** | 技术文章、学习笔记、开源项目介绍、技术栈、竞赛奖项名称、学校/公开工作履历年份、昵称、专门用于博客的公开邮箱 | 适合展示给面试官和访客看；工作邮箱建议单独注册一个副邮箱，不要用绑定银行卡/支付宝的主邮箱。 |
| 🟡 **黄灯（脱敏后放工作台）** | 求职目标规划、个人复盘、对外投递版 PDF 简历、作品集附件 | **PDF 简历里建议去掉身份证号、精确家庭住址、紧急联系人**；只保留姓名/称呼、求职邮箱、微信号或城市即可。不打算公开的简历和经历，保持「公开」开关**不勾选**。 |
| 🔴 **红灯（绝对不要放进任何公网博客！）** | **身份证号/照片、银行卡号、家庭详细门牌号、手机号（如非必要）、各类网站/服务器密码、API Key 明文笔记、公司内部保密代码/客户资料** | 这类高敏隐私请留在本地加密笔记或密码管理器（如 Bitwarden / 1Password）里，**不要上传到任何自己维护的公网服务器上**。 |

### 4. 阿里云 2核2G 服务器上线加固清单（照着做就稳了）

部署前，按 [服务器部署手册](DEPLOYMENT.md) 操作的同时，强烈建议顺手完成以下 **6 步加固**：

1. **开启 2GB Swap 虚拟内存（2核2G 必做）**：
   防止 `docker compose build` 或爬虫高峰时内存吃满导致服务器死机：
   ```bash
   sudo fallocate -l 2G /swapfile
   sudo chmod 600 /swapfile
   sudo mkswap /swapfile
   sudo swapon /swapfile
   echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
   ```
2. **阿里云安全组只开 3 个端口**：
   在阿里云控制台「安全组」中，**只放行**：`22`（SSH，最好限制为仅你常用的家庭/公司 IP，或改用密钥）、`80`（HTTP 跳转）、`443`（HTTPS）。数据库端口、8000 端口等**绝对不要对公网放行**！
3. **SSH 禁用密码登录，改用密钥登录 + 装 Fail2Ban**：
   在阿里云控制台绑定 SSH 密钥对后，在服务器 `/etc/ssh/sshd_config` 设置 `PasswordAuthentication no` 并重启 SSH；安装 `fail2ban`（`sudo apt install -y fail2ban`）自动封禁狂扫 SSH 的恶意 IP。
4. **设置高强度随机密码 & 随机 `DJANGO_SECRET_KEY`**：
   - `.env` 里的 `DJANGO_SECRET_KEY` 用 `openssl rand -hex 48` 生成（至少 50 位随机字符），且 `.env` 权限设为 `chmod 600 .env`。
   - `createsuperuser` 创建站主账号时，**不要叫 `admin` 或 `root`**（换一个别人猜不到的用户名），密码用 14 位以上大小写+数字+符号的随机组合。
5. **用专用域名 + HTTPS 访问，不要直接用 IP 登录工作台**：
   配置好域名后，Caddy 会自动申请并续期 Let's Encrypt 免费 SSL 证书。永远通过 `https://你的域名/desk/` 登录，不要在纯 `http://IP` 下输密码。
6. **定期备份到本地电脑**：
   每隔一段时间按 [部署手册第 5 节](DEPLOYMENT.md#5-备份数据库和附件) 打包 `blog_data`，用 `scp` 下载一份回自己电脑或网盘加密保存——哪怕极端情况下服务器出问题，你的心血文章和资料也不会丢。
