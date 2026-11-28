# 留白手记开发学习指南

从这个项目的真实页面入手，依次练习读取数据、提交表单、修改界面、变更数据库和发布代码。每个阶段都有可核对的结果。初次运行见 [项目入口](../README.md)，工作台日常操作见 [内容与维护手册](MAINTENANCE.md)。

## 1. 建立本地开发环境

在 Windows PowerShell 中进入项目目录。现有 `.venv` 可以继续使用。想反复做练习时，可为当前终端单独指定数据库和附件目录。

```powershell
$env:BLOG_DATA_DIR = Join-Path (Get-Location) 'data/learning'
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py seed_demo
.\.venv\Scripts\python.exe manage.py createsuperuser
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8001
```

访问 `http://127.0.0.1:8001/`，然后通过「工作台」登录。`data/learning` 包含这个练习环境的 `blog.sqlite3` 和上传文件。终端关闭后，环境变量随之失效。要在当前终端切回默认数据库，运行 `Remove-Item Env:BLOG_DATA_DIR`。

## 2. 识别代码的职责

| 层 | 入口 | 负责的事 |
| --- | --- | --- |
| 启动与配置 | [manage.py](../manage.py)、[config/settings.py](../config/settings.py) | 开发命令、认证、SQLite、静态文件和时区 |
| 路由 | [config/urls.py](../config/urls.py) | 将 URL 映射到视图。模板用 `url` 标签反向生成路径 |
| 数据 | [journal/models.py](../journal/models.py)、[迁移](../journal/migrations/) | 模型字段、关联、公开查询和数据库的升级历史 |
| 请求逻辑 | [journal/views.py](../journal/views.py)、[journal/forms.py](../journal/forms.py) | 查询、权限、分页、校验、写入和重定向 |
| HTML | [templates/base.html](../templates/base.html)、[templates/journal](../templates/journal/) | 站点外壳、公开页面、工作台和可复用列表行 |
| 样式与交互 | [static/site.css](../static/site.css)、[static/site.js](../static/site.js) | 响应式布局、搜索对话框、手机菜单、Markdown 预览 |
| 对外发现 | [journal/discovery.py](../journal/discovery.py) | RSS 订阅和 XML 站点地图 |
| 发布与运行 | [Dockerfile](../Dockerfile)、[compose.yaml](../compose.yaml)、[Caddyfile](../Caddyfile) | 构建应用、保存数据、探测健康状态及提供 HTTPS |

## 3. 练习 GET、ORM 和模板

1. 打开 `/articles/?kind=note`，用浏览器开发者工具的「网络」查看路径、查询参数和响应状态。找到返回 HTML 的请求，而后检查对应元素和样式。
2. 在 `config/urls.py` 找到名为 `articles` 的路由。读 `journal/views.py` 中的 `filtered_articles`、`articles` 和 `paginated`。`kind=note` 是 GET 参数，`published()` 保证查询只返回已到发布时间的公开内容。
3. 打开 [articles.html](../templates/journal/articles.html) 和 [article_row.html](../templates/journal/article_row.html)，对照 `page_obj`、`for` 循环以及模板继承。把筛选切到「个人随笔」，观察响应数据和 DOM 的改变。
4. 在练习环境终端执行 `manage.py shell`，从 ORM 取数据并查看 SQL。

```python
from journal.models import Article

entries = Article.objects.published().filter(kind=Article.Kind.NOTE)
print(entries.query)
print(list(entries.values_list("title", flat=True)[:5]))
```

验收时能指出哪一层接收 URL，哪一层查询数据，哪一层拼装 HTML。再读 `Article.tags` 的多对多关系，观察 `prefetch_related("tags")` 如何批量获取列表页的标签。时间允许时读 [0002 迁移](../journal/migrations/0002_article_taxonomy.py)，看旧逗号分隔标签如何传入新关系表。

## 4. 练习 POST、表单和权限

1. 登录工作台，新建一篇标题为「表单练习」的笔记。正文写 `## 检查 Markdown`，旁边点击预览，再保存草稿。
2. 在浏览器网络面板打开 Preserve log，观察保存请求。表单 POST 经过 CSRF 校验，后端校验成功后重定向到工作台列表，列表显示保存结果。
3. 从 `edit_entry` 跟到 `ArticleForm`。对照 `is_valid()`、`cleaned_data` 和 `save()`，理解表单字段、模型字段以及 `tags_text`、`schedule_at` 两个编辑字段的区别。
4. 打开同一篇文章的「预览已保存内容」，复制该地址到无痕窗口。无痕窗口应转到登录页。把文章改为公开后，另用无痕窗口访问 `/articles/文章ID/`，然后改回「仅自己」，该公开地址应返回 404。
5. 在 `static/site.js` 找到 Markdown 预览的 `fetch`，对照 `/desk/preview/` 的请求体与返回 JSON。直接打开私密预览时，Django 另走 `preview_entry` 生成整页。

验收时能解释浏览器输入限制、Django 表单校验、CSRF 和站主权限分别在何处生效。新增公开入口应从 `published()` 起查。新增仅后台使用的视图，应沿用 `owner_required`。

## 5. 练习前端和无 JavaScript 路径

依次修改一处 `static/site.css` 的行距和一处 `article_row.html` 的日期格式。桌面窗口和手机模拟器都检查文章标题、标签、导航和长文本。恢复前端改动前先保存手工验证结果。关闭 JavaScript 后，从搜索图标进入独立搜索页并提交表单，确认基本浏览流程仍可用。

要加一个小交互，先写能提交的 HTML 表单，再增强 JavaScript。使用开发者工具检查焦点、控制台报错、网络请求和窄屏下的横向滚动。

## 6. 从头扩展一个功能

练习目标为「求职目标增加优先级」。先用练习库完成，现有目标需要有适用的默认值。

1. 在 `Goal` 模型内增加 `Priority` 枚举和 `priority` 字段。保留低、普通、高三个选项，默认普通。

```python
class Priority(models.TextChoices):
    LOW = "low", "低"
    NORMAL = "normal", "普通"
    HIGH = "high", "高"

priority = models.CharField("优先级", max_length=6, choices=Priority, default=Priority.NORMAL)
```

2. 在 `GoalForm.Meta.fields` 加入 `priority`。工作台公用表单会渲染它。在 [工作台列表模板](../templates/journal/desk/list.html) 的求职目标分支添加 `{{ entry.get_priority_display }}`，检查其他分支不会访问这个字段。
3. 生成、预览并应用迁移。以命令实际生成的迁移编号和名称为准。

```powershell
.\.venv\Scripts\python.exe manage.py makemigrations journal
.\.venv\Scripts\python.exe manage.py migrate --plan
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py test
```

4. 新建高优先级目标，返回列表检查显示并再次打开编辑。旧目标应显示普通。补一条测试，验证提交 `priority=high` 后数据库和列表显示高，未经授权的访客依然无法访问。
5. 把模型、表单、模板、迁移和测试放在同一次版本变更中。上线前备份并执行 [部署手册的更新步骤](DEPLOYMENT.md#7-更新和回滚)。

验收后还可尝试在工作台列表增加优先级筛选。筛选字段应与原有搜索、状态和页码参数同时工作。

## 7. 验证改动

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py test
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
```

至少检查一条成功路径、一条无效输入和一条无权访问。改动文章发布规则时，也核对首页、详情、搜索、标签、归档、RSS 和站点地图。改动手机界面时，查看窄屏导航和工作台表单能否操作。改动迁移时，分别从空库和旧数据副本执行一次。

## 参考资料

- Django 官方教程从 URL 配置、模型到表单和测试逐步展开。[Django 教程](https://docs.djangoproject.com/en/5.2/intro/tutorial01/)
- DjangoBlog 可用于比较成熟博客的应用目录、缓存和插件组织。[DjangoBlog](https://github.com/liangliangyy/DjangoBlog)
- 本站的标签、归档和订阅可与 Ghost 和 Hugo 的使用方式对照。[Ghost 标签](https://ghost.org/help/tags/) · [Ghost RSS](https://ghost.org/help/rss/) · [Hugo 分类体系](https://gohugo.io/content-management/taxonomies/)
