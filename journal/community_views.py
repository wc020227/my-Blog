import hmac
import json
import logging
import secrets
from urllib.error import URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login as auth_login, logout as auth_logout
from django.contrib.auth.views import redirect_to_login
from django.core.cache import cache
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Prefetch, Q
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_safe

from .forms import ArticleCommentForm, TalkPostForm, TalkReplyForm
from .models import Article, ArticleComment, SocialAccount, TalkPost, TalkReply
from .views import owner, owner_required

logger = logging.getLogger(__name__)
User = get_user_model()


def _safe_next(request, fallback="home"):
    candidate = (request.POST.get("next") or request.GET.get("next") or "").strip()
    if candidate and url_has_allowed_host_and_scheme(
        candidate, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return candidate
    return reverse(fallback)


def _is_muted(user):
    social = getattr(user, "social_account", None)
    return bool(social and social.is_muted)


def _require_github_interaction(request, fallback_url, is_fetch=False):
    if not request.user.is_authenticated:
        login_url = f"{reverse('github_login')}?next={quote(fallback_url)}"
        if is_fetch:
            return JsonResponse({"error": "请先使用 GitHub 登录后再互动。", "login_url": login_url}, status=401)
        return redirect(login_url)
    if not owner(request.user) and not getattr(request.user, "social_account", None):
        if is_fetch:
            return JsonResponse({"error": "需使用 GitHub 账号登录后才能参与评论互动。"}, status=403)
        return HttpResponseForbidden("需使用 GitHub 账号登录后才能参与评论互动。")
    if _is_muted(request.user):
        if is_fetch:
            return JsonResponse({"error": "你的账号已被站主限制发言。"}, status=403)
        return HttpResponseForbidden("你的账号已被站主限制发言。")
    return None


def _bump_user_throttle(prefix, user_pk, limit=8, timeout=600):
    key = f"{prefix}:{user_pk}"
    cache.add(key, 0, timeout)
    try:
        count = cache.incr(key)
    except ValueError:
        cache.add(key, 1, timeout)
        count = 1
    return count <= limit


@never_cache
@require_safe
def github_login(request):
    next_url = _safe_next(request, "talks")
    if not settings.GITHUB_CLIENT_ID or not settings.GITHUB_CLIENT_SECRET:
        messages.error(request, "站主尚未配置 GitHub OAuth，暂时无法通过 GitHub 登录。")
        return redirect(next_url)

    state = secrets.token_urlsafe(24)
    request.session["github_oauth_state"] = state
    request.session["github_oauth_next"] = next_url
    callback_url = request.build_absolute_uri(reverse("github_callback"))
    params = urlencode({
        "client_id": settings.GITHUB_CLIENT_ID,
        "redirect_uri": callback_url,
        "scope": "read:user",
        "state": state,
    })
    return redirect(f"https://github.com/login/oauth/authorize?{params}")


@never_cache
@require_safe
def github_callback(request):
    fallback = request.session.pop("github_oauth_next", None) or reverse("talks")
    expected_state = request.session.pop("github_oauth_state", "")
    state = request.GET.get("state", "")
    code = request.GET.get("code", "")

    if not settings.GITHUB_CLIENT_ID or not settings.GITHUB_CLIENT_SECRET:
        messages.error(request, "GitHub 登录未配置。")
        return redirect(fallback)
    if not expected_state or not state or not hmac.compare_digest(expected_state, state) or not code:
        messages.error(request, "GitHub 登录验证已失效，请重新尝试。")
        return redirect(fallback)

    try:
        token_req = Request(
            "https://github.com/login/oauth/access_token",
            data=urlencode({
                "client_id": settings.GITHUB_CLIENT_ID,
                "client_secret": settings.GITHUB_CLIENT_SECRET,
                "code": code,
            }).encode("utf-8"),
            headers={"Accept": "application/json", "User-Agent": "LiubaiBlogAuth/1.0"},
        )
        with urlopen(token_req, timeout=10) as resp:
            token_data = json.loads(resp.read().decode("utf-8"))
        access_token = token_data.get("access_token")
        if not access_token:
            raise ValueError("Missing access_token")

        user_req = Request(
            "https://api.github.com/user",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/vnd.github+json",
                "User-Agent": "LiubaiBlogAuth/1.0",
            },
        )
        with urlopen(user_req, timeout=10) as resp:
            profile = json.loads(resp.read().decode("utf-8"))
    except (URLError, TimeoutError, ValueError, OSError) as error:
        logger.warning("GitHub OAuth failed: %s", type(error).__name__)
        messages.error(request, "连接 GitHub 登录服务失败，请稍后重试。")
        return redirect(fallback)

    github_id = profile.get("id")
    github_login_name = str(profile.get("login") or "").strip()[:80]
    if not github_id or not github_login_name:
        messages.error(request, "无法读取 GitHub 账户信息。")
        return redirect(fallback)

    display_name = str(profile.get("name") or github_login_name).strip()[:120]
    avatar_url = str(profile.get("avatar_url") or "")[:300]
    profile_url = str(profile.get("html_url") or "")[:300]

    with transaction.atomic():
        social = SocialAccount.objects.select_related("user").filter(github_id=github_id).first()
        if social is None:
            username = f"gh_{github_id}"
            user = User.objects.filter(username=username).first()
            if user is None:
                user = User.objects.create_user(username=username, password=None)
            # 社区用户的权限严格锁定为普通访客，绝不授予管理员或后台权限。
            user.is_superuser = False
            user.is_staff = False
            user.save(update_fields=["is_superuser", "is_staff"])
            social = SocialAccount.objects.create(
                user=user,
                github_id=github_id,
                github_login=github_login_name,
                display_name=display_name,
                avatar_url=avatar_url,
                profile_url=profile_url,
            )
        else:
            user = social.user
            social.github_login = github_login_name
            social.display_name = display_name
            social.avatar_url = avatar_url
            social.profile_url = profile_url
            social.save(update_fields=["github_login", "display_name", "avatar_url", "profile_url", "updated_at"])

    auth_login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    messages.success(request, f"欢迎回来，{social.label}！")
    return redirect(fallback)


@require_POST
def user_logout(request):
    next_url = _safe_next(request, "home")
    auth_logout(request)
    return redirect(next_url)


@require_safe
def talks_page(request):
    topic = request.GET.get("topic", "")
    visible_replies = Prefetch(
        "replies",
        queryset=TalkReply.objects.filter(is_hidden=False).select_related("author", "author__social_account"),
    )
    qs = (
        TalkPost.objects.filter(is_hidden=False)
        .select_related("author", "author__social_account")
        .prefetch_related(visible_replies)
        .annotate(like_total=Count("likes", distinct=True))
        .order_by("-is_pinned", "-created_at", "-pk")
    )
    if topic in TalkPost.Topic.values:
        qs = qs.filter(topic=topic)
    else:
        topic = ""
    page_obj = Paginator(qs, 12).get_page(request.GET.get("page"))
    liked_ids = set()
    if request.user.is_authenticated:
        post_ids = [post.pk for post in page_obj]
        if post_ids:
            liked_ids = set(
                TalkPost.objects.filter(pk__in=post_ids, likes=request.user).values_list("pk", flat=True)
            )
    return render(request, "journal/talks.html", {
        "page_obj": page_obj,
        "topic": topic,
        "topics": TalkPost.Topic.choices,
        "post_form": TalkPostForm(),
        "reply_form": TalkReplyForm(),
        "liked_ids": liked_ids,
        "is_muted": _is_muted(request.user) if request.user.is_authenticated else False,
    })


@require_POST
def talk_create(request):
    denied = _require_github_interaction(request, reverse("talks"))
    if denied:
        return denied
    if not owner(request.user) and not _bump_user_throttle("talk-post", request.user.pk, limit=6, timeout=600):
        messages.error(request, "发言过于频繁，请稍后再试。")
        return redirect("talks")

    form = TalkPostForm(request.POST)
    if not form.is_valid():
        messages.error(request, "请填写有效的杂谈内容（最多 4000 字）。")
        return redirect("talks")
    post = form.save(commit=False)
    post.author = request.user
    post.save()
    messages.success(request, "杂谈已发布。")
    return redirect(f"{reverse('talks')}#talk-{post.pk}")


@require_POST
def talk_reply(request, pk):
    post = get_object_or_404(TalkPost.objects.filter(is_hidden=False), pk=pk)
    denied = _require_github_interaction(request, f"{reverse('talks')}#talk-{post.pk}")
    if denied:
        return denied
    if not owner(request.user) and not _bump_user_throttle("talk-reply", request.user.pk, limit=12, timeout=600):
        messages.error(request, "回复过于频繁，请稍后再试。")
        return redirect(f"{reverse('talks')}#talk-{post.pk}")

    form = TalkReplyForm(request.POST)
    if not form.is_valid():
        messages.error(request, "回复内容不能为空。")
        return redirect(f"{reverse('talks')}#talk-{post.pk}")
    reply = form.save(commit=False)
    reply.post = post
    reply.author = request.user
    reply.save()
    messages.success(request, "已发表回复。")
    return redirect(f"{reverse('talks')}#talk-{post.pk}")


@require_POST
def talk_like(request, pk):
    is_fetch = request.headers.get("X-Requested-With") == "fetch"
    post = get_object_or_404(TalkPost.objects.filter(is_hidden=False), pk=pk)
    denied = _require_github_interaction(request, f"{reverse('talks')}#talk-{post.pk}", is_fetch=is_fetch)
    if denied:
        return denied
    if post.likes.filter(pk=request.user.pk).exists():
        post.likes.remove(request.user)
        liked = False
    else:
        post.likes.add(request.user)
        liked = True
    count = post.likes.count()
    if is_fetch:
        return JsonResponse({"liked": liked, "count": count})
    return redirect(f"{reverse('talks')}#talk-{post.pk}")


@require_POST
def talk_delete(request, pk):
    if not request.user.is_authenticated:
        return redirect_to_login(reverse("talks"))
    post = get_object_or_404(TalkPost, pk=pk)
    if post.author_id != request.user.pk and not owner(request.user):
        return HttpResponseForbidden()
    post.delete()
    messages.success(request, "该条杂谈已删除。")
    return redirect(_safe_next(request, "talks"))


@require_POST
def article_comment_create(request, pk):
    entry = get_object_or_404(Article.objects.published(), pk=pk)
    article_url = entry.get_absolute_url()
    denied = _require_github_interaction(request, f"{article_url}#comments")
    if denied:
        return denied
    if not owner(request.user) and not _bump_user_throttle("article-comment", request.user.pk, limit=10, timeout=600):
        messages.error(request, "评论过于频繁，请稍后再试。")
        return redirect(f"{article_url}#comments")

    form = ArticleCommentForm(request.POST)
    if not form.is_valid():
        messages.error(request, "请填写有效的评论内容（最多 2000 字）。")
        return redirect(f"{article_url}#comments")

    parent = None
    parent_id = form.cleaned_data.get("parent_id")
    if parent_id:
        candidate = ArticleComment.objects.filter(pk=parent_id, article=entry, is_hidden=False).first()
        if candidate:
            # 将回复统一归并到顶层评论下，保持一层清晰讨论串。
            parent = candidate.parent or candidate

    comment = form.save(commit=False)
    comment.article = entry
    comment.author = request.user
    comment.parent = parent
    comment.save()
    messages.success(request, "评论已发布。")
    return redirect(f"{article_url}#comment-{comment.pk}")


@require_POST
def article_comment_delete(request, pk):
    comment = get_object_or_404(ArticleComment.objects.select_related("article"), pk=pk)
    fallback = comment.article.get_absolute_url()
    if not request.user.is_authenticated:
        return redirect_to_login(fallback)
    if comment.author_id != request.user.pk and not owner(request.user):
        return HttpResponseForbidden()
    comment.delete()
    messages.success(request, "评论已删除。")
    return redirect(_safe_next(request, "home"))


@owner_required
def desk_talks(request):
    if request.method == "POST":
        post = get_object_or_404(TalkPost, pk=request.POST.get("post_id"))
        action = request.POST.get("action")
        if action == "pin":
            post.is_pinned = not post.is_pinned
            post.save(update_fields=["is_pinned", "updated_at"])
            messages.success(request, "已切换置顶状态。")
        elif action == "hide":
            post.is_hidden = not post.is_hidden
            post.save(update_fields=["is_hidden", "updated_at"])
            messages.success(request, "已切换可见状态。")
        elif action == "delete":
            post.delete()
            messages.success(request, "杂谈已删除。")
        return redirect(request.get_full_path())

    query = request.GET.get("q", "").strip()[:120]
    state = request.GET.get("state", "")
    qs = TalkPost.objects.select_related("author", "author__social_account").annotate(
        reply_count=Count("replies", distinct=True),
        like_count=Count("likes", distinct=True),
    )
    if query:
        qs = qs.filter(
            Q(title__icontains=query)
            | Q(body__icontains=query)
            | Q(author__username__icontains=query)
            | Q(author__social_account__github_login__icontains=query)
        )
    if state == "hidden":
        qs = qs.filter(is_hidden=True)
    elif state == "visible":
        qs = qs.filter(is_hidden=False)
    elif state == "pinned":
        qs = qs.filter(is_pinned=True)
    return render(request, "journal/desk/talks.html", {
        "section": "talks",
        "query": query,
        "state": state,
        "page_obj": Paginator(qs.order_by("-is_pinned", "-created_at", "-pk"), 15).get_page(request.GET.get("page")),
    })


@owner_required
def desk_comments(request):
    tab = "talks" if request.GET.get("tab") == "talks" else "articles"
    if request.method == "POST":
        kind = request.POST.get("kind")
        action = request.POST.get("action")
        item_id = request.POST.get("item_id")
        model = TalkReply if kind == "talk_reply" else ArticleComment
        item = get_object_or_404(model, pk=item_id)
        if action == "hide":
            item.is_hidden = not item.is_hidden
            item.save(update_fields=["is_hidden"])
            messages.success(request, "已更新显示状态。")
        elif action == "delete":
            item.delete()
            messages.success(request, "已删除。")
        return redirect(request.get_full_path())

    query = request.GET.get("q", "").strip()[:120]
    if tab == "talks":
        qs = TalkReply.objects.select_related("post", "author", "author__social_account").order_by("-created_at", "-pk")
        if query:
            qs = qs.filter(Q(body__icontains=query) | Q(post__body__icontains=query))
    else:
        qs = ArticleComment.objects.select_related("article", "author", "author__social_account").order_by("-created_at", "-pk")
        if query:
            qs = qs.filter(Q(body__icontains=query) | Q(article__title__icontains=query))
    return render(request, "journal/desk/comments.html", {
        "section": "comments",
        "tab": tab,
        "query": query,
        "page_obj": Paginator(qs, 18).get_page(request.GET.get("page")),
    })


@owner_required
def desk_users(request):
    if request.method == "POST":
        account = get_object_or_404(SocialAccount, pk=request.POST.get("account_id"))
        if request.POST.get("action") == "toggle_mute":
            account.is_muted = not account.is_muted
            account.save(update_fields=["is_muted", "updated_at"])
            messages.success(request, f"已{'禁言' if account.is_muted else '解除禁言'} @{account.github_login}。")
        return redirect(request.get_full_path())

    query = request.GET.get("q", "").strip()[:120]
    qs = SocialAccount.objects.select_related("user").annotate(
        post_count=Count("user__talk_posts", distinct=True),
        article_comment_count=Count("user__article_comments", distinct=True),
        talk_reply_count=Count("user__talk_replies", distinct=True),
    )
    if query:
        qs = qs.filter(Q(github_login__icontains=query) | Q(display_name__icontains=query))
    return render(request, "journal/desk/users.html", {
        "section": "users",
        "query": query,
        "page_obj": Paginator(qs.order_by("-created_at", "-pk"), 18).get_page(request.GET.get("page")),
    })
