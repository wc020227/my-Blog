from pathlib import Path
from unicodedata import normalize
from uuid import uuid4

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone


def attachment_path(instance, filename):
    suffix = Path(filename).suffix.lower()
    return f"{instance._meta.model_name}/{uuid4().hex}{suffix}"


class Publication(models.TextChoices):
    DRAFT = "draft", "草稿"
    PUBLIC = "public", "公开"
    PRIVATE = "private", "仅自己"


class PublicationQuerySet(models.QuerySet):
    def published(self):
        # 所有访客入口共用这条规则，定时发布到点后由查询自动生效。
        return self.filter(status=Publication.PUBLIC, published_at__lte=timezone.now())


class Publishable(models.Model):
    title = models.CharField("标题", max_length=140)
    summary = models.CharField("摘要", max_length=280, blank=True)
    body = models.TextField("正文", max_length=120000)
    status = models.CharField("可见性", max_length=8, choices=Publication, default=Publication.DRAFT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    published_at = models.DateTimeField(null=True, blank=True, db_index=True)

    objects = PublicationQuerySet.as_manager()

    class Meta:
        abstract = True
        ordering = ["-published_at", "-pk"]

    def save(self, *args, **kwargs):
        if self.status == Publication.PUBLIC and self.published_at is None:
            self.published_at = timezone.now()
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = {*kwargs["update_fields"], "published_at"}
        super().save(*args, **kwargs)

    def __str__(self):
        return self.title


class Tag(models.Model):
    name = models.CharField("标签名", max_length=160)
    key = models.CharField(max_length=512, unique=True)

    class Meta:
        ordering = ["key"]

    @staticmethod
    def parse_names(value):
        names = {}
        for name in value.replace("，", ",").split(","):
            if name := name.strip():
                names.setdefault(normalize("NFC", name).casefold(), name)
        return names

    def get_absolute_url(self):
        return reverse("tag_articles", args=[self.pk])

    def __str__(self):
        return self.name


class Article(Publishable):
    class Kind(models.TextChoices):
        NOTE = "note", "学习笔记"
        ESSAY = "essay", "个人随笔"

    kind = models.CharField("分类", max_length=8, choices=Kind, default=Kind.NOTE)
    tags = models.ManyToManyField(Tag, related_name="articles", blank=True, verbose_name="标签")
    is_pinned = models.BooleanField("置顶文章", default=False)

    @property
    def tag_list(self):
        return [tag.name for tag in self.tags.all()]

    def set_tags(self, value):
        tags = [Tag.objects.get_or_create(key=key, defaults={"name": name})[0]
                for key, name in Tag.parse_names(value).items()]
        self.tags.set(tags)

    @property
    def is_scheduled(self):
        return self.status == Publication.PUBLIC and self.published_at and self.published_at > timezone.now()

    @property
    def word_count(self):
        return len("".join(self.body.split()))

    @property
    def reading_minutes(self):
        length = getattr(self, "_body_length", None)
        if length is None:
            length = len(self.body)
        return max(1, (length + 419) // 420)

    def get_absolute_url(self):
        return reverse("article", args=[self.pk])


class Project(Publishable):
    class Phase(models.TextChoices):
        BUILDING = "building", "开发中"
        COMPLETE = "complete", "已完成"
        MAINTAINED = "maintained", "维护中"

    phase = models.CharField("项目阶段", max_length=10, choices=Phase, default=Phase.BUILDING)
    stack = models.CharField("技术栈", max_length=160, blank=True)
    repository_url = models.URLField("源码地址", blank=True)
    demo_url = models.URLField("演示地址", blank=True)
    attachment = models.FileField("项目 ZIP", upload_to=attachment_path, blank=True)
    attachment_public = models.BooleanField("允许访客下载附件", default=False)

    @property
    def tag_list(self):
        return [tag.strip() for tag in self.stack.split(",") if tag.strip()]

    def get_absolute_url(self):
        return reverse("project", args=[self.pk])


class Goal(models.Model):
    class State(models.TextChoices):
        PLANNED = "planned", "待开始"
        ACTIVE = "active", "进行中"
        DONE = "done", "已完成"

    title = models.CharField("主攻方向 / 阶段目标", max_length=140)
    description = models.TextField("目标说明", max_length=8000, blank=True)
    next_action = models.CharField("下一步行动", max_length=240, blank=True)
    state = models.CharField("进度", max_length=8, choices=State, default=State.PLANNED)
    due_on = models.DateField("目标日期", null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-pk"]

    def __str__(self):
        return self.title


class Profile(models.Model):
    display_name = models.CharField("公开称呼", max_length=80, default="站点作者")
    headline = models.CharField("一句话介绍", max_length=160, blank=True)
    bio = models.TextField("公开自我介绍", max_length=8000, blank=True)
    contact = models.EmailField("公开邮箱", blank=True)
    resume = models.FileField("PDF 简历", upload_to=attachment_path, blank=True)
    resume_public = models.BooleanField("允许访客下载简历", default=False)


class Experience(models.Model):
    role = models.CharField("角色 / 经历标题", max_length=120)
    organization = models.CharField("组织 / 项目", max_length=120, blank=True)
    started_on = models.DateField("开始日期")
    ended_on = models.DateField("结束日期", null=True, blank=True)
    description = models.TextField("经历描述", max_length=12000, blank=True)
    is_public = models.BooleanField("公开这段经历", default=False)

    class Meta:
        ordering = ["-started_on", "-pk"]

    def __str__(self):
        return self.role


class Achievement(models.Model):
    class Kind(models.TextChoices):
        CERTIFICATE = "certificate", "证书"
        COMPETITION = "competition", "比赛"

    title = models.CharField("名称", max_length=140)
    kind = models.CharField("类型", max_length=12, choices=Kind, default=Kind.CERTIFICATE)
    organization = models.CharField("颁发机构 / 主办方", max_length=140)
    outcome = models.CharField("级别 / 成绩 / 奖项", max_length=140, blank=True)
    role = models.CharField("个人角色", max_length=100, blank=True)
    achieved_on = models.DateField("取得日期", null=True, blank=True)
    description = models.TextField("成果与贡献", max_length=4000, blank=True)
    verification_url = models.URLField("公开核验链接", blank=True)
    proof = models.FileField("证明附件", upload_to=attachment_path, blank=True)
    is_public = models.BooleanField("公开这条记录", default=False)
    proof_public = models.BooleanField("允许访客查看证明附件", default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = [models.F("achieved_on").desc(nulls_last=True), "-pk"]

    def __str__(self):
        return self.title


class ArticleRevision(models.Model):
    article = models.ForeignKey(Article, related_name="revisions", on_delete=models.CASCADE)
    title = models.CharField(max_length=140)
    summary = models.CharField(max_length=280, blank=True)
    body = models.TextField(max_length=120000)
    kind = models.CharField(max_length=8, choices=Article.Kind)
    tags_text = models.CharField(max_length=160, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-pk"]

    @classmethod
    def capture(cls, article):
        # 保存编辑内容的快照。发布状态和时间继续由原文章管理。
        content = {field: getattr(article, field) for field in ("title", "summary", "body", "kind")}
        content["tags_text"] = ",".join(article.tag_list)
        latest = article.revisions.first()
        if latest and all(getattr(latest, key) == value for key, value in content.items()):
            return latest
        return article.revisions.create(**content)


class AgentSession(models.Model):
    title = models.CharField("会话标题", max_length=120, default="新对话")
    provider = models.CharField("模型", max_length=20, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-pk"]

    def __str__(self):
        return self.title


class AgentMessage(models.Model):
    class Role(models.TextChoices):
        USER = "user", "站主"
        ASSISTANT = "assistant", "智能体"

    session = models.ForeignKey(AgentSession, related_name="messages", on_delete=models.CASCADE)
    role = models.CharField(max_length=12, choices=Role)
    content = models.TextField(max_length=24000)
    actions = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]


class SocialAccount(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, related_name="social_account", on_delete=models.CASCADE)
    github_id = models.BigIntegerField(unique=True)
    github_login = models.CharField("GitHub 用户名", max_length=80)
    display_name = models.CharField("显示昵称", max_length=120, blank=True)
    avatar_url = models.URLField("头像链接", max_length=300, blank=True)
    profile_url = models.URLField("GitHub 主页", max_length=300, blank=True)
    is_muted = models.BooleanField("禁止发言", default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-pk"]

    @property
    def label(self):
        return self.display_name or self.github_login

    def __str__(self):
        return f"@{self.github_login}"


class Track(models.Model):
    title = models.CharField("歌曲名称", max_length=160)
    artist = models.CharField("歌手 / 作者", max_length=140)
    album = models.CharField("专辑", max_length=140, blank=True)
    playlist = models.CharField("所属歌单", max_length=60, default="站主精选")
    cover_url = models.URLField("封面图片地址", max_length=500, blank=True)
    audio_file = models.FileField("上传音频文件", upload_to=attachment_path, blank=True)
    audio_url = models.URLField("外部音频链接", max_length=500, blank=True)
    duration_seconds = models.PositiveIntegerField("时长（秒）", default=0)
    note = models.CharField("听歌笔记 / 推荐语", max_length=240, blank=True)
    is_public = models.BooleanField("公开播放", default=True)
    sort_order = models.IntegerField("排序权重", default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-sort_order", "-pk"]

    @property
    def stream_url(self):
        if self.audio_file:
            return reverse("track_audio", args=[self.pk])
        return self.audio_url

    def __str__(self):
        return f"{self.title} - {self.artist}"


class TalkPost(models.Model):
    class Topic(models.TextChoices):
        CHAT = "chat", "日常随聊"
        TECH = "tech", "技术讨论"
        SHARE = "share", "好物分享"
        QUESTION = "question", "提问交流"

    author = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="talk_posts", on_delete=models.CASCADE)
    topic = models.CharField("话题分类", max_length=12, choices=Topic, default=Topic.CHAT)
    title = models.CharField("标题", max_length=120, blank=True)
    body = models.TextField("内容", max_length=4000)
    is_pinned = models.BooleanField("置顶", default=False)
    is_hidden = models.BooleanField("已隐藏", default=False)
    likes = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name="liked_talks", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_pinned", "-created_at", "-pk"]

    def __str__(self):
        return self.title or self.body[:40]


class TalkReply(models.Model):
    post = models.ForeignKey(TalkPost, related_name="replies", on_delete=models.CASCADE)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="talk_replies", on_delete=models.CASCADE)
    body = models.TextField("回复内容", max_length=2000)
    is_hidden = models.BooleanField("已隐藏", default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]


class ArticleComment(models.Model):
    article = models.ForeignKey(Article, related_name="comments", on_delete=models.CASCADE)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="article_comments", on_delete=models.CASCADE)
    parent = models.ForeignKey("self", null=True, blank=True, related_name="replies", on_delete=models.CASCADE)
    body = models.TextField("评论内容", max_length=2000)
    is_hidden = models.BooleanField("已隐藏", default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]
