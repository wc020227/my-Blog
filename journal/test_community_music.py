import json
from contextlib import closing
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .models import Article, ArticleComment, Publication, SocialAccount, TalkPost, TalkReply, Track

User = get_user_model()


class _MockHttpResponse:
    def __init__(self, payload):
        self._buf = BytesIO(json.dumps(payload).encode("utf-8"))

    def read(self):
        return self._buf.getvalue()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class CommunityAndMusicTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_superuser("owner", password="testing-password")
        cls.gh_user = User.objects.create_user("gh_1001", password=None)
        cls.social = SocialAccount.objects.create(
            user=cls.gh_user,
            github_id=1001,
            github_login="octocat",
            display_name="Octocat",
            avatar_url="https://avatars.githubusercontent.com/u/1001",
            profile_url="https://github.com/octocat",
        )
        cls.other_user = User.objects.create_user("gh_1002", password=None)
        SocialAccount.objects.create(user=cls.other_user, github_id=1002, github_login="helper")

    def setUp(self):
        cache.clear()
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        media = override_settings(MEDIA_ROOT=temp.name)
        media.enable()
        self.addCleanup(media.disable)

    def test_music_page_audio_permissions_search_and_owner_save(self):
        public_track = Track.objects.create(
            title="晴天本地版",
            artist="周杰伦",
            playlist="华语精选",
            audio_file=SimpleUploadedFile("sunny.mp3", b"ID3sunny", content_type="audio/mpeg"),
            is_public=True,
        )
        private_track = Track.objects.create(
            title="未公开Demo",
            artist="作者",
            audio_file=SimpleUploadedFile("secret.mp3", b"ID3secret", content_type="audio/mpeg"),
            is_public=False,
        )

        visitor = Client()
        page = visitor.get(reverse("music"))
        titles = [item["title"] for item in page.context["tracks_payload"]]
        self.assertIn("晴天本地版", titles)
        self.assertNotIn("未公开Demo", titles)

        public_audio_url = reverse("track_audio", args=[public_track.pk])
        private_audio_url = reverse("track_audio", args=[private_track.pk])
        self.assertEqual(visitor.get(private_audio_url).status_code, 404)
        with closing(visitor.get(public_audio_url)) as resp:
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp["Content-Type"], "audio/mpeg")

        self.client.force_login(self.owner)
        with closing(self.client.get(private_audio_url)) as resp:
            self.assertEqual(resp.status_code, 200)

        itunes_payload = {
            "results": [
                {
                    "trackId": 9988,
                    "trackName": "晴天",
                    "artistName": "Jay Chou",
                    "collectionName": "叶惠美",
                    "previewUrl": "https://audio-ssl.itunes.apple.com/itunes-assets/sunny.m4a",
                    "artworkUrl100": "https://is1-ssl.mzstatic.com/image/100x100bb.jpg",
                    "trackTimeMillis": 269000,
                }
            ]
        }
        with patch("journal.music_views.urlopen", return_value=_MockHttpResponse(itunes_payload)):
            search_resp = visitor.get(reverse("music_search_api") + "?q=晴天")
        self.assertEqual(search_resp.status_code, 200)
        tracks = search_resp.json()["tracks"]
        self.assertEqual(len(tracks), 2)
        self.assertEqual(tracks[0]["source"], "local")
        self.assertEqual(tracks[1]["source"], "online")

        save_url = reverse("desk_save_online_track")
        save_fields = {
            "title": "晴天",
            "artist": "Jay Chou",
            "album": "叶惠美",
            "audio_url": "https://audio-ssl.itunes.apple.com/itunes-assets/sunny.m4a",
            "cover_url": "https://is1-ssl.mzstatic.com/image/300x300bb.jpg",
            "duration_seconds": "269",
        }
        self.assertEqual(visitor.post(save_url, save_fields).status_code, 302)
        gh_client = Client()
        gh_client.force_login(self.gh_user)
        self.assertEqual(gh_client.post(save_url, save_fields).status_code, 403)

        saved_resp = self.client.post(save_url, save_fields)
        self.assertEqual(saved_resp.status_code, 200)
        self.assertTrue(saved_resp.json()["saved"])
        self.assertEqual(Track.objects.filter(title="晴天", artist="Jay Chou").count(), 1)

    @override_settings(GITHUB_CLIENT_ID="cid-123", GITHUB_CLIENT_SECRET="sec-456")
    def test_github_oauth_creates_non_superuser_and_denies_desk(self):
        client = Client()
        login_resp = client.get(reverse("github_login") + "?next=/talks/")
        self.assertEqual(login_resp.status_code, 302)
        self.assertTrue(login_resp.headers["Location"].startswith("https://github.com/login/oauth/authorize"))
        state = client.session["github_oauth_state"]

        bad_resp = client.get(reverse("github_callback") + "?code=abc&state=wrong-state")
        self.assertEqual(bad_resp.status_code, 302)
        self.assertFalse(User.objects.filter(username="gh_7777").exists())

        client.get(reverse("github_login") + "?next=/talks/")
        state = client.session["github_oauth_state"]

        def fake_urlopen(req, timeout=10):
            url = req.full_url if hasattr(req, "full_url") else str(req)
            if "access_token" in url:
                return _MockHttpResponse({"access_token": "tok-xyz"})
            return _MockHttpResponse({
                "id": 7777,
                "login": "newwhale",
                "name": "New Whale",
                "avatar_url": "https://avatars.githubusercontent.com/u/7777",
                "html_url": "https://github.com/newwhale",
            })

        with patch("journal.community_views.urlopen", side_effect=fake_urlopen):
            ok_resp = client.get(reverse("github_callback") + f"?code=good&state={state}")
        self.assertRedirects(ok_resp, reverse("talks"))

        new_user = User.objects.get(username="gh_7777")
        self.assertFalse(new_user.is_superuser)
        self.assertFalse(new_user.is_staff)
        self.assertEqual(new_user.social_account.github_login, "newwhale")
        self.assertEqual(client.get(reverse("desk")).status_code, 403)

    def test_talks_interaction_mute_and_desk_moderation(self):
        gh_client = Client()
        gh_client.force_login(self.gh_user)

        create_resp = gh_client.post(reverse("talk_create"), {
            "topic": "tech",
            "title": "DeepSeek 大肥鱼真好看",
            "body": "来聊聊新的界面动效和歌单功能。",
        })
        self.assertEqual(create_resp.status_code, 302)
        post = TalkPost.objects.get()

        reply_resp = gh_client.post(reverse("talk_reply", args=[post.pk]), {"body": "我也喜欢！"})
        self.assertEqual(reply_resp.status_code, 302)
        self.assertEqual(post.replies.count(), 1)

        like_resp = gh_client.post(
            reverse("talk_like", args=[post.pk]),
            HTTP_X_REQUESTED_WITH="fetch",
        )
        self.assertEqual(like_resp.status_code, 200)
        self.assertEqual(like_resp.json(), {"liked": True, "count": 1})

        self.client.force_login(self.owner)
        self.client.post(reverse("desk_users"), {"account_id": self.social.pk, "action": "toggle_mute"})
        self.social.refresh_from_db()
        self.assertTrue(self.social.is_muted)

        self.assertEqual(gh_client.post(reverse("talk_create"), {"topic": "chat", "body": "被禁言了"}).status_code, 403)
        self.assertEqual(gh_client.post(reverse("talk_reply", args=[post.pk]), {"body": "被禁言回复"}).status_code, 403)

        self.client.post(reverse("desk_talks"), {"post_id": post.pk, "action": "pin"})
        post.refresh_from_db()
        self.assertTrue(post.is_pinned)

        self.client.post(reverse("desk_talks"), {"post_id": post.pk, "action": "hide"})
        self.assertNotContains(Client().get(reverse("talks")), "DeepSeek 大肥鱼真好看")

        self.client.post(reverse("desk_talks"), {"post_id": post.pk, "action": "delete"})
        self.assertFalse(TalkPost.objects.filter(pk=post.pk).exists())

    def test_article_comments_replies_and_desk_moderation(self):
        pub_article = Article.objects.create(title="公开博客", body="正文内容", status=Publication.PUBLIC)
        draft_article = Article.objects.create(title="草稿博客", body="草稿内容", status=Publication.DRAFT)

        gh_client = Client()
        gh_client.force_login(self.gh_user)
        other_client = Client()
        other_client.force_login(self.other_user)

        self.assertEqual(
            gh_client.post(reverse("article_comment_create", args=[draft_article.pk]), {"body": "偷看草稿"}).status_code,
            404,
        )

        resp = gh_client.post(reverse("article_comment_create", args=[pub_article.pk]), {"body": "写得很清楚！"})
        self.assertEqual(resp.status_code, 302)
        parent_comment = ArticleComment.objects.get()

        reply_resp = other_client.post(reverse("article_comment_create", args=[pub_article.pk]), {
            "body": "同感！",
            "parent_id": str(parent_comment.pk),
        })
        self.assertEqual(reply_resp.status_code, 302)
        child_comment = ArticleComment.objects.get(parent=parent_comment)

        detail_page = Client().get(pub_article.get_absolute_url())
        self.assertContains(detail_page, "写得很清楚！")
        self.assertContains(detail_page, "同感！")

        self.assertEqual(other_client.post(reverse("article_comment_delete", args=[parent_comment.pk])).status_code, 403)
        self.assertEqual(other_client.post(reverse("article_comment_delete", args=[child_comment.pk])).status_code, 302)
        self.assertFalse(ArticleComment.objects.filter(pk=child_comment.pk).exists())

        self.client.force_login(self.owner)
        self.client.post(reverse("desk_comments"), {
            "kind": "article_comment",
            "item_id": parent_comment.pk,
            "action": "hide",
        })
        self.assertNotContains(Client().get(pub_article.get_absolute_url()), "写得很清楚！")
        self.client.post(reverse("desk_comments"), {
            "kind": "article_comment",
            "item_id": parent_comment.pk,
            "action": "delete",
        })
        self.assertFalse(ArticleComment.objects.filter(pk=parent_comment.pk).exists())

    def test_music_multisource_search_and_resolve_api(self):
        def fake_fetch(url, timeout=8):
            if "types=search" in url:
                return [
                    {
                        "id": "186016",
                        "name": "夜曲",
                        "artist": ["周杰伦"],
                        "album": "十一月的萧邦",
                        "pic_id": "109951165",
                        "lyric_id": "186016",
                        "source": "netease",
                    }
                ]
            if "types=url" in url:
                return {"url": "http://m701.music.126.net/2026/song.mp3", "br": 320}
            if "types=pic" in url:
                return {"url": "http://p1.music.126.net/cover.jpg"}
            if "types=lyric" in url:
                return {"lyric": "[00:01.00]一群嗜血的蚂蚁", "tlyric": ""}
            return {}

        visitor = Client()
        with patch("journal.music_views._fetch_json", side_effect=fake_fetch):
            search_resp = visitor.get(reverse("music_search_api") + "?q=夜曲&source=netease")
            self.assertEqual(search_resp.status_code, 200)
            tracks = search_resp.json()["tracks"]
            self.assertEqual(len(tracks), 1)
            self.assertEqual(tracks[0]["title"], "夜曲")
            self.assertTrue(tracks[0]["needs_resolve"])

            resolve_resp = visitor.get(
                reverse("music_resolve_api") + "?source=netease&id=186016&pic_id=109951165&lyric_id=186016"
            )
            self.assertEqual(resolve_resp.status_code, 200)
            resolved = resolve_resp.json()
            self.assertEqual(resolved["audio_url"], "https://m701.music.126.net/2026/song.mp3")
            self.assertEqual(resolved["cover_url"], "https://p1.music.126.net/cover.jpg")
            self.assertIn("嗜血的蚂蚁", resolved["lyric"])

    def test_strict_github_only_interaction_allows_anonymous_reading(self):
        pub_article = Article.objects.create(title="纯阅读文章", body="文章正文", status=Publication.PUBLIC)
        talk_post = TalkPost.objects.create(author=self.owner, topic=TalkPost.Topic.CHAT, body="开放阅读的杂谈")

        visitor = Client()
        home_page = visitor.get(reverse("home"))
        self.assertEqual(home_page.status_code, 200)
        self.assertNotContains(home_page, "DeepSeek 鲸落美学")

        article_page = visitor.get(pub_article.get_absolute_url())
        self.assertEqual(article_page.status_code, 200)
        self.assertContains(article_page, "访客需使用 GitHub 登录后才能评论互动")

        talks_page = visitor.get(reverse("talks"))
        self.assertEqual(talks_page.status_code, 200)

        comment_url = reverse("article_comment_create", args=[pub_article.pk])
        anon_comment = visitor.post(comment_url, {"body": "匿名尝试评论"})
        self.assertEqual(anon_comment.status_code, 302)
        self.assertTrue(anon_comment.headers["Location"].startswith(reverse("github_login")))

        anon_talk = visitor.post(reverse("talk_create"), {"topic": "chat", "body": "匿名发帖"})
        self.assertEqual(anon_talk.status_code, 302)
        self.assertTrue(anon_talk.headers["Location"].startswith(reverse("github_login")))

        anon_like = visitor.post(reverse("talk_like", args=[talk_post.pk]), HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(anon_like.status_code, 401)

        plain_user = User.objects.create_user("plain_reader", password="testing-password")
        plain_client = Client()
        plain_client.force_login(plain_user)
        self.assertEqual(plain_client.post(comment_url, {"body": "非GitHub账号"}).status_code, 403)
        self.assertEqual(plain_client.post(reverse("talk_create"), {"topic": "chat", "body": "非GitHub"}).status_code, 403)
        self.assertEqual(plain_client.post(reverse("talk_reply", args=[talk_post.pk]), {"body": "非GitHub"}).status_code, 403)
        self.assertEqual(plain_client.post(reverse("talk_like", args=[talk_post.pk])).status_code, 403)
