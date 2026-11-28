import os
from contextlib import closing
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from xml.etree import ElementTree
from zipfile import ZipFile

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db.models.functions import Length
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import Achievement, Article, Experience, Goal, Profile, Project, Publication, Tag


def sample_zip():
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        archive.writestr("README.txt", "Project notes")
    return SimpleUploadedFile("source.zip", stream.getvalue(), content_type="application/zip")


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class JournalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.owner = users.create_superuser("owner", password="testing-password")
        cls.reader = users.create_user("reader", password="testing-password")

    def setUp(self):
        cache.clear()
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        settings = override_settings(MEDIA_ROOT=temp.name)
        settings.enable()
        self.addCleanup(settings.disable)

    def test_visitor_visibility_in_lists_search_and_details(self):
        public = Article.objects.create(title="可见笔记", body="关键词回溯", status=Publication.PUBLIC)
        hidden = Article.objects.create(title="私密知识笔记", body="关键词回溯", status=Publication.PRIVATE)
        draft = Article.objects.create(title="未发布草稿", body="关键词回溯")
        project = Project.objects.create(title="私密项目", body="关键词回溯", status=Publication.PRIVATE)
        for url in (reverse("home"), reverse("articles"), reverse("search") + "?q=回溯"):
            response = self.client.get(url)
            self.assertContains(response, public.title)
            for entry in (hidden, draft, project):
                self.assertNotContains(response, entry.title)
        for entry in (hidden, draft, project):
            self.assertEqual(self.client.get(entry.get_absolute_url()).status_code, 404)

    def test_owner_access_and_csrf(self):
        self.assertRedirects(self.client.get(reverse("desk")), reverse("login") + "?next=/desk/")
        self.client.force_login(self.reader)
        self.assertEqual(self.client.get(reverse("desk")).status_code, 403)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.owner)
        self.assertEqual(csrf_client.post(reverse("preview"), {"body": "test"}).status_code, 403)

    def test_login_throttle(self):
        for _ in range(8):
            response = self.client.post(reverse("login"), {"username": "owner", "password": "incorrect"})
            self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.post(reverse("login"), {"username": "owner", "password": "incorrect"}).status_code, 429)

    def test_owner_publishes_then_hides_article_and_previews_markdown(self):
        response = self.client.post(reverse("login"), {"username": "owner", "password": "testing-password"})
        self.assertRedirects(response, reverse("desk"))
        fields = {"title": "Markdown 笔记", "kind": "note", "body": "## 正文\n\n<script>alert(1)</script>",
                  "status": "public", "tags_text": "Django， django,ORM"}
        url = reverse("new_entry", args=["articles"])
        self.assertRedirects(self.client.post(url, fields), reverse("desk_entries", args=["articles"]))
        entry = Article.objects.get()
        self.assertEqual(entry.tag_list, ["Django", "ORM"])
        self.assertIsNotNone(entry.published_at)
        response = Client().get(entry.get_absolute_url())
        self.assertContains(response, "<h2>正文</h2>")
        self.assertNotContains(response, "<script>alert(1)")
        self.assertIn("<h2>正文</h2>", self.client.post(reverse("preview"), fields).json()["html"])
        fields["status"] = "private"
        self.client.post(reverse("edit_entry", args=["articles", entry.pk]), fields)
        self.assertEqual(Client().get(entry.get_absolute_url()).status_code, 404)

    def test_project_attachment_requires_independent_opt_in(self):
        self.client.force_login(self.owner)
        fields = {"title": "打包项目", "body": "测试文件", "phase": "complete", "status": "public"}
        response = self.client.post(reverse("new_entry", args=["projects"]), {**fields, "attachment": sample_zip()})
        self.assertEqual(response.status_code, 302)
        project = Project.objects.get()
        url = reverse("project_attachment", args=[project.pk])
        self.assertEqual(Client().get(url).status_code, 404)
        with closing(self.client.get(url)) as download:
            self.assertEqual(download["Content-Type"], "application/zip")
            self.assertIn(b"README.txt", b"".join(download.streaming_content))
        self.assertEqual(Client().get(f"/uploads/{project.attachment.name}").status_code, 404)
        edit_url = reverse("edit_entry", args=["projects", project.pk])
        self.client.post(edit_url, {**fields, "attachment_public": "on"})
        with closing(Client().get(url)) as download:
            self.assertIn("attachment", download["Content-Disposition"])
        self.client.post(edit_url, {**fields, "status": "private", "attachment_public": "on"})
        self.assertEqual(Client().get(url).status_code, 404)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("delete_entry", args=["projects", project.pk]))
        self.assertFalse(project.attachment.storage.exists(project.attachment.name))

    def test_resume_upload_validation_and_visibility(self):
        self.client.force_login(self.owner)
        url = reverse("edit_profile")
        fields = {"display_name": "作者"}
        response = self.client.post(url, {**fields, "resume": SimpleUploadedFile("resume.pdf", b"invalid")})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Profile.objects.exists())
        self.client.post(url, {**fields, "resume": SimpleUploadedFile("resume.pdf", b"%PDF-1.5\n%%EOF")})
        download_url = reverse("resume")
        self.assertEqual(Client().get(download_url).status_code, 404)
        with closing(self.client.get(download_url)) as download:
            self.assertEqual(download["Content-Type"], "application/pdf")
        self.client.post(url, {**fields, "resume_public": "on"})
        with closing(Client().get(download_url)) as download:
            self.assertEqual(download.status_code, 200)
        old_file = Profile.objects.get().resume
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(url, {**fields, "resume-clear": "on"})
        self.assertFalse(old_file.storage.exists(old_file.name))
        self.assertEqual(self.client.get(download_url).status_code, 404)

    def test_goals_are_private_and_experience_requires_opt_in(self):
        self.client.force_login(self.owner)
        fields = {"title": "求职方向", "state": "active", "next_action": "完成测试", "due_on": "2027-02-01"}
        self.assertEqual(self.client.post(reverse("new_entry", args=["goals"]), fields).status_code, 302)
        self.assertEqual(Goal.objects.get().due_on, date(2027, 2, 1))
        self.assertContains(self.client.get(reverse("desk")), "求职方向")
        self.assertNotContains(Client().get(reverse("search") + "?q=求职方向"), "完成测试")
        items = {"role": "示例经历", "started_on": "2025-05-01"}
        self.assertEqual(self.client.post(reverse("new_entry", args=["experience"]), items).status_code, 302)
        self.assertNotContains(Client().get(reverse("about")), "示例经历")
        item = Experience.objects.get()
        self.client.post(reverse("edit_entry", args=["experience", item.pk]), {**items, "is_public": "on"})
        self.assertContains(Client().get(reverse("about")), "示例经历")

    def test_archive_and_tags_exclude_private_and_future_articles(self):
        now = timezone.now()
        previous = now - timedelta(days=45)
        pinned = Article.objects.create(title="置顶旧文", body="内容", status=Publication.PUBLIC,
                                        published_at=previous, is_pinned=True)
        recent = Article.objects.create(title="最近文章", body="内容", status=Publication.PUBLIC)
        hidden = Article.objects.create(title="私密文章", body="内容", status=Publication.PRIVATE)
        future = Article.objects.create(title="定时文章", body="内容", status=Publication.PUBLIC,
                                         published_at=now + timedelta(days=20), is_pinned=True)
        pinned.set_tags("Django,Web")
        recent.set_tags("django,Web")
        hidden.set_tags("Django,私密专用")
        future.set_tags("Django,定时专用")
        self.assertEqual(Tag.objects.filter(key="django").count(), 1)
        tags = self.client.get(reverse("tags"))
        self.assertContains(tags, "Django")
        self.assertNotContains(tags, "私密专用")
        self.assertNotContains(tags, "定时专用")
        self.assertEqual(self.client.get(Tag.objects.get(key="私密专用").get_absolute_url()).status_code, 404)
        django = Tag.objects.get(key="django")
        page = self.client.get(django.get_absolute_url())
        self.assertContains(page, "2 篇公开文章")
        self.assertNotContains(page, future.title)
        archive = self.client.get(reverse("archive"))
        month_url = reverse("archive_month", args=[timezone.localtime(previous).year, timezone.localtime(previous).month])
        self.assertContains(archive, month_url)
        self.assertContains(self.client.get(month_url), pinned.title)
        self.assertEqual(self.client.get(reverse("archive_month", args=[2026, 13])).status_code, 404)
        self.assertEqual(self.client.get(reverse("articles")).context["page_obj"][0], pinned)
        detail = self.client.get(pinned.get_absolute_url())
        self.assertEqual(list(detail.context["related"]), [recent])
        self.assertNotContains(detail, hidden.title)
        search = self.client.get(reverse("search") + "?q=Web")
        self.assertEqual([entry.pk for entry in search.context["article_results"]], [recent.pk, pinned.pk])

    def test_scheduling_and_private_preview_until_release(self):
        self.client.force_login(self.owner)
        release = timezone.localtime() + timedelta(days=7)
        fields = {"title": "定时发布", "body": "## 私下预览", "kind": "essay", "status": "public",
                  "schedule_at": release.strftime("%Y-%m-%dT%H:%M"), "is_pinned": "on"}
        self.assertEqual(self.client.post(reverse("new_entry", args=["articles"]), fields).status_code, 302)
        entry = Article.objects.get()
        self.assertEqual(entry.published_at, release.replace(second=0, microsecond=0))
        self.assertTrue(entry.is_pinned)
        self.assertContains(self.client.get(reverse("desk_entries", args=["articles"]) + "?state=scheduled"), entry.title)
        edit_url = reverse("edit_entry", args=["articles", entry.pk])
        self.assertContains(self.client.get(edit_url), fields["schedule_at"])
        preview_url = reverse("preview_entry", args=["articles", entry.pk])
        preview = self.client.get(preview_url)
        self.assertContains(preview, "<h2>私下预览</h2>")
        self.assertIn("no-store", preview.headers["Cache-Control"])
        self.assertContains(preview, "noindex")
        visitor = Client()
        self.assertEqual(visitor.get(preview_url).status_code, 302)
        self.assertEqual(visitor.get(entry.get_absolute_url()).status_code, 404)
        with patch("journal.models.timezone.now", return_value=entry.published_at):
            self.assertContains(visitor.get(entry.get_absolute_url()), entry.title)
        self.assertEqual(self.client.post(edit_url, {**fields, "schedule_at": ""}).status_code, 302)
        self.assertContains(visitor.get(entry.get_absolute_url()), entry.title)

    def test_feed_and_sitemap_have_only_public_content_and_use_https(self):
        public = Article.objects.create(title="公开文章", body="内容", summary="<b>摘要</b>", status=Publication.PUBLIC)
        hidden = Article.objects.create(title="私密文章", body="内容", status=Publication.PRIVATE)
        future = Article.objects.create(title="未到公开时间", body="内容", status=Publication.PUBLIC,
                                         published_at=timezone.now() + timedelta(days=2))
        project = Project.objects.create(title="公开项目", body="内容", status=Publication.PUBLIC)
        feed = self.client.get(reverse("feed"), secure=True)
        self.assertEqual(feed.status_code, 200)
        items = ElementTree.fromstring(feed.content).findall("channel/item")
        self.assertEqual([item.findtext("title") for item in items], [public.title])
        self.assertEqual(items[0].findtext("link"), f"https://testserver{public.get_absolute_url()}")
        self.assertEqual(items[0].findtext("description"), "&lt;b&gt;摘要&lt;/b&gt;")
        sitemap = self.client.get(reverse("sitemap"), secure=True)
        self.assertEqual(sitemap.status_code, 200)
        locations = [node.text for node in ElementTree.fromstring(sitemap.content).findall(".//{*}loc")]
        for entry in (public, project):
            self.assertIn(f"https://testserver{entry.get_absolute_url()}", locations)
        for entry in (hidden, future):
            self.assertNotIn(f"https://testserver{entry.get_absolute_url()}", locations)
        self.assertContains(self.client.get(reverse("robots"), secure=True), "https://testserver/sitemap.xml")
        self.assertEqual(self.client.get(reverse("health")).json(), {"status": "ok"})

    def test_login_throttle_blocks_distributed_ip_attack_by_username(self):
        for index in range(8):
            response = self.client.post(
                reverse("login"),
                {"username": "Owner", "password": "incorrect"},
                REMOTE_ADDR=f"10.0.0.{index + 1}",
            )
            self.assertEqual(response.status_code, 200)
        blocked = self.client.post(
            reverse("login"),
            {"username": "owner", "password": "incorrect"},
            REMOTE_ADDR="10.0.0.99",
        )
        self.assertEqual(blocked.status_code, 429)
        self.assertEqual(blocked.headers["Retry-After"], "600")
        cache.clear()
        success = self.client.post(
            reverse("login"),
            {"username": "owner", "password": "testing-password"},
            REMOTE_ADDR="10.0.0.50",
        )
        self.assertRedirects(success, reverse("desk"))
        self.assertIsNone(cache.get("owner-login:10.0.0.50"))
        self.assertIsNone(cache.get("owner-login-user:owner"))

    def test_article_prev_next_excludes_private_draft_and_future(self):
        now = timezone.now()
        older = Article.objects.create(title="更早公开", body="内容", status=Publication.PUBLIC,
                                       published_at=now - timedelta(days=3))
        Article.objects.create(title="中间私密", body="内容", status=Publication.PRIVATE,
                               published_at=now - timedelta(days=2))
        Article.objects.create(title="中间草稿", body="内容", status=Publication.DRAFT)
        current = Article.objects.create(title="当前文章", body="内容", status=Publication.PUBLIC,
                                         published_at=now - timedelta(days=1))
        newer = Article.objects.create(title="较新公开", body="内容", status=Publication.PUBLIC,
                                       published_at=now)
        Article.objects.create(title="未来定时", body="内容", status=Publication.PUBLIC,
                               published_at=now + timedelta(days=2))
        response = self.client.get(current.get_absolute_url())
        self.assertEqual(response.context["prev_article"], older)
        self.assertEqual(response.context["next_article"], newer)
        self.assertContains(response, older.title)
        self.assertContains(response, newer.title)
        self.assertNotContains(response, "中间私密")
        self.assertNotContains(response, "未来定时")

    def test_home_popular_tags_and_stats_only_count_public_content(self):
        now = timezone.now()
        public = Article.objects.create(title="公开文章", body="内容", status=Publication.PUBLIC)
        public.set_tags("Python")
        hidden = Article.objects.create(title="私密文章", body="内容", status=Publication.PRIVATE)
        hidden.set_tags("SecretTag")
        future = Article.objects.create(title="定时文章", body="内容", status=Publication.PUBLIC,
                                         published_at=now + timedelta(days=1))
        future.set_tags("FutureTag")
        Project.objects.create(title="公开项目", body="内容", status=Publication.PUBLIC)
        Project.objects.create(title="私密项目", body="内容", status=Publication.PRIVATE)
        Achievement.objects.create(title="公开成果", organization="主办方", is_public=True)
        Achievement.objects.create(title="私密成果", organization="主办方", is_public=False)

        response = self.client.get(reverse("home"))
        self.assertEqual(response.context["site_stats"], {
            "articles": 1, "projects": 1, "achievements": 1, "tracks": 0, "talks": 0,
        })
        tag_names = [tag.name for tag in response.context["popular_tags"]]
        self.assertEqual(tag_names, ["Python"])
        self.assertContains(response, "Python")
        self.assertNotContains(response, "SecretTag")
        self.assertNotContains(response, "FutureTag")

    def test_article_word_count_and_annotated_reading_minutes(self):
        article = Article.objects.create(title="字数测试", body="你好 世界\n\nPython Django", status=Publication.PUBLIC)
        self.assertEqual(article.word_count, len("你好世界PythonDjango"))
        annotated = Article.objects.published().defer("body").annotate(_body_length=Length("body")).get(pk=article.pk)
        with self.assertNumQueries(0):
            self.assertEqual(annotated.reading_minutes, 1)

    def test_load_dotenv_respects_existing_env_and_strips_quotes(self):
        from config.settings import _load_dotenv

        with TemporaryDirectory() as directory:
            env_file = Path(directory) / ".env"
            env_file.write_text(
                "# comment\n"
                "\n"
                "NEW_DOTENV_VAR= 'quoted-val' \n"
                "DOUBLE_DOTENV_VAR=\"double-val\"\n"
                "EXISTING_DOTENV_VAR=from-file\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {"EXISTING_DOTENV_VAR": "from-process"}, clear=False):
                os.environ.pop("NEW_DOTENV_VAR", None)
                os.environ.pop("DOUBLE_DOTENV_VAR", None)
                _load_dotenv(env_file)
                self.assertEqual(os.environ.get("NEW_DOTENV_VAR"), "quoted-val")
                self.assertEqual(os.environ.get("DOUBLE_DOTENV_VAR"), "double-val")
                self.assertEqual(os.environ.get("EXISTING_DOTENV_VAR"), "from-process")
