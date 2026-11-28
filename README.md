# 留白手记

留白手记是一个个人博客和站主管理工作台。公开页面展示学习笔记、个人随笔、项目和作者资料。工作台用于整理草稿、私密笔记、求职目标、简历和经历。

- [小白前后端学习手册与安全指南](docs/BEGINNER-GUIDE.md) 零基础全景讲解前后端原理、本地实战练习，以及阿里云 2 核 2 GB 部署与个人信息安全边界。
- [开发学习指南](docs/LEARNING.md) 从 GET、POST 和前端交互入门，完成一个模型到页面的功能扩展练习。
- [服务器部署手册](docs/DEPLOYMENT.md) 覆盖 2 核 2 GB Ubuntu 上线、HTTPS 验收、备份恢复、更新回滚和故障排查。
- [内容与维护手册](docs/MAINTENANCE.md) 覆盖日常发文、改简历、管理附件、修改样式及扩展功能。
- [证书、比赛和 AI 写作教程](docs/PORTFOLIO-AND-AI.md) 覆盖 DeepSeek/OpenAI 接入、Windows 与服务器配置，以及三个源码练习。

## 在本机启动

需要 Python 3.12 或更新版本。以下命令在项目目录的 PowerShell 中运行。已有 `.venv` 和本地示例数据库时，从 `createsuperuser` 开始即可。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py seed_demo
.\.venv\Scripts\python.exe manage.py createsuperuser
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

打开 <http://127.0.0.1:8000/>，点击「工作台」并用刚创建的账号登录。`seed_demo` 可选，只往开发数据库写入样例，不创建登录账号。正式站点初始化后从空白内容开始。

从上一版升级时先备份 `data/`，再执行 `manage.py migrate`。`0002_article_taxonomy` 会保留文章 ID，将原有逗号分隔标签迁移到关联表。

| 工作台页面 | 可以做什么                                    |
| ----- | ---------------------------------------- |
| 文章与笔记 | 写 Markdown、预览草稿、维护标签、置顶和定时发布 |
| 项目管理  | 记录项目介绍、阶段、技术栈、源码和演示链接，上传不超过 20 MiB 的 ZIP |
| 求职规划  | 记录主攻方向、进度、目标日期和下一步行动，仅站主可见               |
| 资料与简历 | 修改作者介绍，上传不超过 10 MiB 的 PDF 简历             |
| 经历管理  | 维护个人经历和时间线，按条决定是否公开                      |

项目发布与项目附件公开独立设置。简历和经历默认私密。公开邮箱会出现在作者页面。把文章改回「仅自己」后，其公开链接和站内搜索结果会立即撤下。

「证书与比赛」用于记录成果与证明附件。文章工作台可以恢复文章版本，或通过 AI 写作窗将模型回复追加到正文及另存草稿。

## 公开页面和接口

文章列表在 `/articles/`，年月归档在 `/archive/`，标签专题在 `/tags/`。订阅使用 `/feed.xml`，站点地图在 `/sitemap.xml`，部署探针在 `/healthz/`。草稿、私密内容和未到发布时间的文章不会进入公开内容入口。

## 本地验证

```powershell
.\.venv\Scripts\python.exe manage.py test
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
```

## DjangoBlog 参考价值

[DjangoBlog](https://github.com/liangliangyy/DjangoBlog) 适合对照学习成熟博客的文章组织、配置、部署和扩展方式。它的 README 也介绍了 OAuth、Redis 缓存和插件系统，适合在掌握本项目的请求流程后阅读。本项目采用独立实现，先聚焦单站主发布与私密管理，让一个页面的路由、视图、数据库和前端都能在少量文件中找到。

## 素材

- 首页工作桌照片来自 [Unsplash](https://images.unsplash.com/photo-1499750310107-5fef28a66643)，按 [Unsplash License](https://unsplash.com/license) 使用。
- 图标来自 [Lucide](https://lucide.dev/)，授权信息见 [Lucide 许可证](static/lucide-LICENSE.txt)。
- 首页标题使用本地加载的 Noto Serif SC 字体子集，许可为 [SIL Open Font License](static/site-title-OFL.txt)。
