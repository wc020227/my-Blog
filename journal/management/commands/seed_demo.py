from datetime import datetime

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from journal.models import Article, Experience, Goal, Profile, Project, Publication


ARTICLES = [
    (24, "note", "从浏览器到数据表：一次 Django 请求是怎么走的？",
     "把 URL、视图、ORM 和模板串起来，拆解从访问页面到返回 HTML 的完整过程。",
     "Django,后端开发",
     "## 一次请求的四站\n\n1. 浏览器发送 `GET /articles/`。\n2. URL 配置把路径交给对应的视图。\n3. 视图用 ORM 查询公开文章。\n4. 模板接收查询结果，渲染成 HTML。\n\n## 用代码跟一下\n\n```python\nentries = Article.objects.published()\nreturn render(request, 'journal/articles.html', {'page_obj': entries})\n```\n\n阅读站点的 URL、视图和模板，是理解这个过程最快的方法。"),
    (20, "essay", "把学习记录留给三个月后的自己",
     "一篇写给未来的学习笔记，最好能交代当时的问题、尝试过的办法和最终的判断。",
     "学习方法,复盘",
     "## 记录当时的问题\n\n同一个错误在几周后看起来会完全陌生。把报错前后的操作、观察到的现象以及最小复现记下来，就能重新理解当时的处境。\n\n## 给下一次留下起点\n\n最后写下我已经验证了什么，以及下一步还可以检查什么。这样的记录可以接着用。"),
    (16, "note", "Git 工作流：从一次提交到一次复盘",
     "用小而完整的提交记录上下文，也给自己留出检查和回退的空间。",
     "Git,工程实践",
     "## 提交之前\n\n先用 `git status` 和 `git diff` 看清变化范围，再为一次可验证的改动写下提交说明。\n\n## 学习时怎么用\n\n给每个练习建立独立分支。结束后对比开始和结束的差异，写下哪里有效、哪里需要重试。"),
    (10, "note", "给小站做一次可恢复的备份",
     "从数据库到上传附件，列清楚恢复站点需要的文件和顺序。",
     "部署,SQLite",
     "## 备份包含什么\n\n数据库保存文章和附件的索引，上传目录保存实际文件。两者需要来自同一个备份时点。\n\n## 在测试环境恢复\n\n用一份备份启动独立环境，然后检查文章数量和附件下载，记录恢复花了多久。"),
]


def published_on(day):
    return timezone.make_aware(datetime(2026, 11, day, 10))


class Command(BaseCommand):
    help = "Populate a local development database with example content."

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Demo data can only be loaded with DJANGO_DEBUG=1.")
        for day, kind, title, summary, tags, body in ARTICLES:
            article, created = Article.objects.get_or_create(title=title, defaults={
                "kind": kind, "summary": summary, "body": body, "is_pinned": day == 24,
                "status": Publication.PUBLIC, "published_at": published_on(day),
            })
            if created:
                article.set_tags(tags)
        for day, title, summary, stack, phase, body in (
            (22, "亦灿灿的小窝", "把公开写作和私密规划放进同一个可维护的个人站点。", "Django,SQLite,Caddy", Project.Phase.MAINTAINED,
             "## 项目概览\n\n这个站点用 Django 模板渲染页面，用 SQLite 保存内容，支持 Markdown、公开发布和私密工作台。"),
            (12, "阅读清单实验", "按主题整理技术资料，并记录每次阅读留下的问题。", "HTML,CSS,JavaScript", Project.Phase.BUILDING,
             "## 当前进展\n\n示例项目。第一步是把阅读记录拆成标题、主题、链接和读后问题，再设计按主题浏览的界面。"),
        ):
            Project.objects.get_or_create(title=title, defaults={
                "summary": summary, "body": body, "stack": stack, "phase": phase,
                "status": Publication.PUBLIC, "published_at": published_on(day),
            })
        Article.objects.get_or_create(title="阶段复盘草稿", defaults={
            "body": "## 这周\n\n复盘项目中的一个技术决定。", "status": Publication.DRAFT,
        })
        Profile.objects.get_or_create(pk=1, defaults={
            "display_name": "站点作者",
            "bio": "这里是一份关于学习、项目和思考的个人档案。\n\n我用这座小站积累做过的事、学会的知识，以及值得回头看的想法。",
        })
        Goal.objects.get_or_create(title="Python 后端开发方向", defaults={
            "state": Goal.State.ACTIVE, "next_action": "整理这个项目的请求流程和部署步骤。",
            "description": "示例目标。逐步整理数据库、HTTP、认证和部署方面的实践成果。",
        })
        Experience.objects.get_or_create(role="全栈项目练习", defaults={
            "organization": "个人项目", "started_on": published_on(10).date(),
            "description": "用一个博客练习 Django 模型、路由、HTML 表单与容器部署。",
        })
        self.stdout.write(self.style.SUCCESS("本地示例内容已就绪。"))
