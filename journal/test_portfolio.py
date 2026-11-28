import json
from tempfile import TemporaryDirectory
from contextlib import closing
from io import BytesIO
from unittest.mock import AsyncMock, patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from asgiref.sync import async_to_sync
import httpx2
from openai import AsyncOpenAI
from PIL import Image

from .models import Achievement, AgentSession, Article, Project, Publication
from .writing_agent import generate_reply


class PortfolioTests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_superuser("owner")
        self.client.force_login(self.owner)

    def test_achievement_record_and_proof_have_independent_visibility(self):
        directory = self.enterContext(TemporaryDirectory())
        self.enterContext(override_settings(MEDIA_ROOT=directory))
        fields = {"title": "校赛奖项", "kind": "competition", "organization": "学校", "outcome": "团队奖"}
        new = reverse("new_entry", args=["achievements"])
        invalid = self.client.post(new, {**fields, "proof": SimpleUploadedFile("proof.png", b"invalid")})
        self.assertContains(invalid, "无法读取这张图片")
        self.assertFalse(Achievement.objects.exists())
        image = BytesIO()
        Image.new("RGB", (10, 10)).save(image, format="PNG")
        self.assertEqual(self.client.post(new, {**fields, "proof": SimpleUploadedFile("proof.png", image.getvalue())}).status_code, 302)
        item = Achievement.objects.get()
        visitor = Client()
        proof = reverse("achievement_proof", args=[item.pk])
        self.assertNotContains(visitor.get(reverse("achievements")), item.title)
        self.assertEqual(visitor.get(proof).status_code, 404)
        with closing(self.client.get(proof)) as response:
            self.assertEqual(response.headers["Content-Type"], "image/png")
        edit = reverse("edit_entry", args=["achievements", item.pk])
        self.client.post(edit, {**fields, "is_public": "on"})
        self.assertContains(visitor.get(reverse("achievements") + "?kind=competition"), item.title)
        self.assertContains(visitor.get(reverse("about")), item.title)
        self.assertEqual(visitor.get(proof).status_code, 404)
        self.client.post(edit, {**fields, "is_public": "on", "proof_public": "on"})
        with closing(visitor.get(proof)) as response:
            self.assertEqual(response.status_code, 200)
        self.client.post(edit, {**fields, "proof_public": "on"})
        self.assertEqual(visitor.get(proof).status_code, 404)

    def test_revision_restore_keeps_publication_settings_and_before_edit_snapshot(self):
        entry = Article.objects.create(title="旧标题", body="旧正文", status=Publication.PUBLIC, is_pinned=True)
        entry.set_tags("旧标签")
        published_at = entry.published_at
        fields = {"title": "新标题", "body": "新正文", "status": "public", "kind": "essay", "is_pinned": "on"}
        edit = reverse("edit_entry", args=["articles", entry.pk])
        self.client.post(edit, fields)
        self.client.post(edit, fields)
        self.assertEqual(entry.revisions.count(), 2)
        revision = entry.revisions.last()
        url = reverse("article_revision", args=[entry.pk, revision.pk])
        self.assertContains(self.client.get(url), "旧正文")
        self.assertEqual(Client().get(url).status_code, 302)
        self.assertEqual(self.client.post(url).status_code, 302)
        entry.refresh_from_db()
        self.assertEqual(entry.title, "旧标题")
        self.assertEqual(entry.tag_list, ["旧标签"])
        self.assertEqual(entry.published_at, published_at)
        self.assertTrue(entry.is_pinned)
        self.assertEqual(entry.revisions.count(), 3)

    @override_settings(DEEPSEEK_API_KEY="test-only", OPENAI_API_KEY="")
    def test_agent_only_accepts_allowed_provider_and_creates_unpublished_draft(self):
        mock_reply = AsyncMock(return_value="## 写作结果")
        url = reverse("writing_reply")
        fields = {"prompt": "帮我写一节", "provider": "deepseek", "action": "section"}
        with patch("journal.writing_views.generate_reply", mock_reply):
            self.assertEqual(Client().post(url, fields).status_code, 302)
            self.assertEqual(self.client.post(url, {**fields, "provider": "openai"}).status_code, 400)
            self.assertEqual(self.client.post(url, {**fields, "history": json.dumps([
                {"role": "system", "content": "bad"}, {"role": "assistant", "content": "reply"},
            ])}).status_code, 400)
            response = self.client.post(url, {**fields, "files": SimpleUploadedFile("notes.md", b"Reference")})
        self.assertEqual(response.json(), {"reply": "## 写作结果", "truncated": False, "actions": []})
        mock_reply.assert_awaited_once_with(
            "deepseek", "section", fields["prompt"], [], [("notes.md", "Reference")], "", action_log=[]
        )
        self.assertFalse(Article.objects.exists())
        self.client.post(reverse("writing_draft"), {"title": "生成的文章", "body": response.json()["reply"], "status": "public"})
        entry = Article.objects.get()
        self.assertEqual(entry.status, Publication.DRAFT)
        self.assertEqual(Client().get(entry.get_absolute_url()).status_code, 404)

    @override_settings(DEEPSEEK_API_KEY="test-only", OPENAI_API_KEY="")
    def test_agent_persistent_session_memory_and_crud(self):
        captured = []

        async def fake_reply(provider, action, prompt, history, materials, editor_text, action_log=None):
            captured.append(list(history))
            if action_log is not None:
                action_log.append({"tool": "list_articles", "type": "read", "label": "查阅文章列表", "detail": "返回 0 篇"})
            return f"收到：{prompt}"

        url = reverse("writing_reply")
        with patch("journal.writing_views.generate_reply", side_effect=fake_reply):
            first = self.client.post(url, {
                "prompt": "第一轮对话：帮我构思笔记", "provider": "deepseek", "action": "assist", "persist": "1",
            })
            self.assertEqual(first.status_code, 200)
            payload1 = first.json()
            session_id = payload1["session"]["id"]
            self.assertEqual(captured[0], [])

            second = self.client.post(url, {
                "prompt": "第二轮追问：展开第二点", "provider": "deepseek", "action": "assist",
                "persist": "1", "session_id": str(session_id),
            })
            self.assertEqual(second.status_code, 200)
            self.assertEqual(captured[1], [
                {"role": "user", "content": "第一轮对话：帮我构思笔记"},
                {"role": "assistant", "content": "收到：第一轮对话：帮我构思笔记"},
            ])

        session = AgentSession.objects.get(pk=session_id)
        self.assertEqual(session.messages.count(), 4)
        room = self.client.get(reverse("writing_room"))
        self.assertContains(room, "第一轮对话：帮我构思笔记")
        self.assertContains(room, "查阅文章列表 · 返回 0 篇")

        detail_url = reverse("writing_session_detail", args=[session_id])
        delete_url = reverse("writing_session_delete", args=[session_id])
        self.assertEqual(Client().get(detail_url).status_code, 302)
        self.assertEqual(Client().post(delete_url).status_code, 302)

        detail_resp = self.client.get(detail_url)
        self.assertEqual(detail_resp.status_code, 200)
        self.assertEqual(len(detail_resp.json()["messages"]), 4)
        self.assertEqual(self.client.post(delete_url).json()["deleted"], True)
        self.assertFalse(AgentSession.objects.filter(pk=session_id).exists())

    @override_settings(DEEPSEEK_API_KEY="test-only", OPENAI_API_KEY="")
    def test_agent_create_and_update_article_tools_enforce_draft_and_revisions(self):
        Project.objects.create(title="留白博客系统", stack="Django, SQLite", summary="个人博客与智能体", status=Publication.PUBLIC)
        published = Article.objects.create(title="已有公开文", body="旧内容", status=Publication.PUBLIC)
        published_at = published.published_at
        payloads = []

        def mock_model(request):
            payload = json.loads(request.content)
            payloads.append(payload)
            step = len(payloads)
            if step == 1:
                message = {"role": "assistant", "content": None, "tool_calls": [
                    {"id": "call_1", "type": "function", "function": {"name": "list_projects", "arguments": '{"limit":5}'}},
                ]}
                finish = "tool_calls"
            elif step == 2:
                self.assertIn("留白博客系统", payload["messages"][-1]["content"])
                message = {"role": "assistant", "content": None, "tool_calls": [
                    {"id": "call_2", "type": "function", "function": {
                        "name": "create_article",
                        "arguments": json.dumps({
                            "title": "博客智能体实战笔记",
                            "kind": "note",
                            "summary": "记录智能体接入过程",
                            "tags": "Django, Agent",
                            "body": "## 架构\n基于 OpenAI Agents SDK。",
                        }, ensure_ascii=False),
                    }},
                    {"id": "call_3", "type": "function", "function": {
                        "name": "update_article",
                        "arguments": json.dumps({
                            "article_id": published.pk,
                            "body": "## 新内容\n已由智能体补充。",
                            "tags": "Django,更新",
                        }, ensure_ascii=False),
                    }},
                ]}
                finish = "tool_calls"
            else:
                message = {"role": "assistant", "content": "已查阅项目并生成学习笔记草稿《博客智能体实战笔记》，同时更新了《已有公开文》。"}
                finish = "stop"
            return httpx2.Response(200, json={
                "id": "test", "object": "chat.completion", "created": 1,
                "model": "deepseek-v4-flash",
                "choices": [{"index": 0, "message": message, "finish_reason": finish}],
            })

        def make_client(**options):
            return AsyncOpenAI(**options, http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(mock_model)))

        action_log = []
        with patch("openai.AsyncOpenAI", side_effect=make_client):
            text = async_to_sync(generate_reply)(
                "deepseek", "article", "查阅项目并写一篇笔记草稿，顺便更新已有文章", [], [], "", action_log=action_log
            )

        self.assertIn("博客智能体实战笔记", text)
        created = Article.objects.get(title="博客智能体实战笔记")
        self.assertEqual(created.status, Publication.DRAFT)
        self.assertEqual(created.kind, Article.Kind.NOTE)
        self.assertIsNone(created.published_at)
        self.assertEqual(created.tag_list, ["Agent", "Django"])
        self.assertEqual(created.revisions.count(), 1)
        self.assertEqual(Client().get(created.get_absolute_url()).status_code, 404)

        published.refresh_from_db()
        self.assertEqual(published.status, Publication.PUBLIC)
        self.assertEqual(published.published_at, published_at)
        self.assertIn("已由智能体补充", published.body)
        self.assertEqual(published.tag_list, ["Django", "更新"])
        self.assertEqual(published.revisions.count(), 2)

        write_actions = [item for item in action_log if item["type"] == "write"]
        self.assertEqual(len(write_actions), 2)
        self.assertEqual(write_actions[0]["edit_url"], reverse("edit_entry", args=["articles", created.pk]))
        self.assertEqual(write_actions[0]["preview_url"], reverse("preview_entry", args=["articles", created.pk]))


@override_settings(DEEPSEEK_API_KEY="test-only")
class AgentProtocolTests(SimpleTestCase):
    def test_deepseek_adapter_executes_read_tool_and_returns_final_message(self):
        payloads = []

        def mock_model(request):
            self.assertEqual(str(request.url), "https://api.deepseek.com/chat/completions")
            payload = json.loads(request.content)
            payloads.append(payload)
            self.assertEqual(payload["thinking"], {"type": "disabled"})
            if len(payloads) == 1:
                tools = {tool["function"]["name"] for tool in payload["tools"]}
                self.assertIn("read_material", tools)
                message = {"role": "assistant", "content": None, "tool_calls": [
                    {"id": "call_1", "type": "function", "function": {"name": "read_material", "arguments": '{"number":1}'}},
                ]}
                finish = "tool_calls"
            else:
                result = payload["messages"][-1]
                self.assertEqual(result["role"], "tool")
                self.assertIn("比赛中负责界面", result["content"])
                message = {"role": "assistant", "content": "## 我的分工\n负责界面。"}
                finish = "stop"
            return httpx2.Response(200, json={"id": "test", "object": "chat.completion", "created": 1,
                                             "model": "deepseek-v4-flash", "choices": [
                                                 {"index": 0, "message": message, "finish_reason": finish},
                                             ]})

        def make_client(**options):
            return AsyncOpenAI(**options, http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(mock_model)))

        with patch("openai.AsyncOpenAI", side_effect=make_client):
            text = async_to_sync(generate_reply)("deepseek", "section", "写个人分工", [], [("笔记", "比赛中负责界面")], "")
        self.assertEqual(text, "## 我的分工\n负责界面。")
        self.assertEqual(len(payloads), 2)
