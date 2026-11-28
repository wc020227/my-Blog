from contextlib import nullcontext
from dataclasses import dataclass
from functools import wraps
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.views import LoginView, redirect_to_login
from django.core.cache import cache
from django.core.paginator import Paginator
from django.db import OperationalError, transaction
from django.db.models import Count, Prefetch, Q
from django.db.models.functions import Length, TruncMonth
from django.http import FileResponse, Http404, HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from .forms import (
    AchievementForm,
    ArticleCommentForm,
    ArticleForm,
    ExperienceForm,
    GoalForm,
    OwnerAuthenticationForm,
    ProfileForm,
    ProjectForm,
    TrackForm,
)
from .models import (
    Achievement,
    Article,
    ArticleComment,
    ArticleRevision,
    Experience,
    Goal,
    Profile,
    Project,
    Publication,
    SocialAccount,
    Tag,
    TalkPost,
    Track,
)
from .templatetags.journal_ui import markdown_html
from .writing_agent import available_providers


def owner(user):
    return user.is_authenticated and user.is_active and user.is_superuser


def owner_required(view):
    @never_cache
    @wraps(view)
    def guarded(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if not owner(request.user):
            return HttpResponseForbidden()
        return view(request, *args, **kwargs)
    return guarded


def get_profile():
    return Profile.objects.filter(pk=1).first() or Profile(pk=1)


def filtered_articles(request):
    kind = request.GET.get("kind", "")
    articles = (Article.objects.published().defer("body").annotate(_body_length=Length("body")).prefetch_related("tags")
                .order_by("-is_pinned", "-published_at", "-pk"))
    if kind in Article.Kind.values:
        articles = articles.filter(kind=kind)
    else:
        kind = ""
    return articles, kind


def paginated(request, entries, size=9):
    return Paginator(entries, size).get_page(request.GET.get("page"))


@require_safe
def home(request):
    articles, kind = filtered_articles(request)
    return render(request, "journal/home.html", {
        "articles": articles[:3], "kind": kind, "kinds": Article.Kind.choices,
        "profile": get_profile(), "projects": Project.objects.published()[:3],
        "popular_tags": public_tags().order_by("-total", "key")[:10],
        "site_stats": {
            "articles": Article.objects.published().count(),
            "projects": Project.objects.published().count(),
            "achievements": Achievement.objects.filter(is_public=True).count(),
            "tracks": Track.objects.filter(is_public=True).count(),
            "talks": TalkPost.objects.filter(is_hidden=False).count(),
        },
    })


@require_safe
def articles(request):
    entries, kind = filtered_articles(request)
    return render(request, "journal/articles.html", {
        "page_obj": paginated(request, entries), "kind": kind, "kinds": Article.Kind.choices,
    })


@require_safe
def archive(request):
    months = (Article.objects.published().annotate(month=TruncMonth("published_at"))
              .values("month").annotate(total=Count("pk")).order_by("-month"))
    return render(request, "journal/archive.html", {"months": months})


@require_safe
def archive_month(request, year, month):
    if not 1 < year < 9999 or not 1 <= month <= 12:
        raise Http404
    entries = Article.objects.published().filter(published_at__year=year, published_at__month=month)
    entries = paginated(request, entries.defer("body").annotate(_body_length=Length("body")).prefetch_related("tags"))
    if not entries:
        raise Http404
    return render(request, "journal/article_collection.html", {
        "heading": f"{year} 年 {month} 月", "page_obj": entries, "browse": "archive",
    })


def public_tags():
    return Tag.objects.filter(articles__in=Article.objects.published()).annotate(total=Count("articles"))


@require_safe
def tags(request):
    entries = paginated(request, public_tags().order_by("-total", "key"), 40)
    return render(request, "journal/tags.html", {"page_obj": entries})


@require_safe
def tag_articles(request, pk):
    tag = get_object_or_404(public_tags(), pk=pk)
    entries = (Article.objects.published().filter(tags=tag)
               .defer("body").annotate(_body_length=Length("body")).prefetch_related("tags"))
    return render(request, "journal/article_collection.html", {
        "heading": tag.name, "page_obj": paginated(request, entries), "browse": "tags",
    })


@require_safe
def robots(request):
    sitemap = request.build_absolute_uri(reverse("sitemap"))
    return HttpResponse(f"User-agent: *\nDisallow: /desk/\nSitemap: {sitemap}\n", content_type="text/plain")


@never_cache
@require_safe
def health(request):
    try:
        Article.objects.exists()
    except OperationalError:
        return JsonResponse({"status": "unavailable"}, status=503)
    return JsonResponse({"status": "ok"})


@require_safe
def article(request, pk):
    entry = get_object_or_404(Article.objects.published().prefetch_related("tags"), pk=pk)
    published = Article.objects.published().defer("body").annotate(_body_length=Length("body"))
    prev_article = (published.filter(Q(published_at__lt=entry.published_at) | Q(published_at=entry.published_at, pk__lt=entry.pk))
                    .order_by("-published_at", "-pk").first())
    next_article = (published.filter(Q(published_at__gt=entry.published_at) | Q(published_at=entry.published_at, pk__gt=entry.pk))
                    .order_by("published_at", "pk").first())
    related = (published.filter(tags__in=entry.tags.all())
               .exclude(pk=pk).distinct().prefetch_related("tags")[:3])
    visible_replies = Prefetch(
        "replies",
        queryset=ArticleComment.objects.filter(is_hidden=False).select_related("author", "author__social_account"),
    )
    comments = list(
        entry.comments.filter(parent__isnull=True, is_hidden=False)
        .select_related("author", "author__social_account")
        .prefetch_related(visible_replies)
    )
    comment_count = entry.comments.filter(is_hidden=False).count()
    social = getattr(request.user, "social_account", None) if request.user.is_authenticated else None
    return render(request, "journal/detail.html", {
        "entry": entry,
        "related": related,
        "prev_article": prev_article,
        "next_article": next_article,
        "comments": comments,
        "comment_count": comment_count,
        "comment_form": ArticleCommentForm(),
        "is_muted": bool(social and social.is_muted),
    })


@require_safe
def projects(request):
    return render(request, "journal/projects.html", {
        "page_obj": paginated(request, Project.objects.published()),
    })


@require_safe
def project(request, pk):
    entry = get_object_or_404(Project.objects.published(), pk=pk)
    return render(request, "journal/detail.html", {"entry": entry, "is_project": True})


@require_safe
def about(request):
    return render(request, "journal/about.html", {
        "profile": get_profile(), "experiences": Experience.objects.filter(is_public=True),
        "achievements": Achievement.objects.filter(is_public=True)[:4],
    })


@require_safe
def achievements(request):
    entries = Achievement.objects.filter(is_public=True)
    kind = request.GET.get("kind", "")
    if kind in Achievement.Kind.values:
        entries = entries.filter(kind=kind)
    return render(request, "journal/achievements.html", {
        "page_obj": paginated(request, entries), "kind": kind, "kinds": Achievement.Kind.choices,
    })


def send_attachment(file, filename, content_type):
    if not file:
        raise Http404
    try:
        return FileResponse(file.open("rb"), as_attachment=True, filename=filename, content_type=content_type)
    except FileNotFoundError as error:
        raise Http404 from error


@never_cache
@require_safe
def project_attachment(request, pk):
    qs = Project.objects.all() if owner(request.user) else Project.objects.published().filter(attachment_public=True)
    item = get_object_or_404(qs, pk=pk)
    return send_attachment(item.attachment, f"project-{item.pk}.zip", "application/zip")


@never_cache
@require_safe
def resume(request):
    profile = get_profile()
    if not profile.resume_public and not owner(request.user):
        raise Http404
    return send_attachment(profile.resume, "resume.pdf", "application/pdf")


@never_cache
@require_safe
def achievement_proof(request, pk):
    entries = Achievement.objects.all()
    if not owner(request.user):
        entries = entries.filter(is_public=True, proof_public=True)
    item = get_object_or_404(entries, pk=pk)
    suffix = Path(item.proof.name or "").suffix.lower()
    types = {".pdf": "application/pdf", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
             ".png": "image/png", ".webp": "image/webp"}
    if suffix not in types:
        raise Http404
    return send_attachment(item.proof, f"achievement-{item.pk}{suffix}", types[suffix])


@require_safe
def search(request):
    query = request.GET.get("q", "").strip()[:120]
    article_results = Article.objects.none()
    project_results = Project.objects.none()
    if query:
        common = Q(title__icontains=query) | Q(summary__icontains=query) | Q(body__icontains=query)
        article_results = (Article.objects.published()
                           .filter(common | Q(tags__name__icontains=query) | Q(tags__key__icontains=query.casefold()))
                           .distinct().defer("body").annotate(_body_length=Length("body")).prefetch_related("tags"))
        project_results = Project.objects.published().filter(common | Q(stack__icontains=query))
    return render(request, "journal/search.html", {
        "query": query, "article_results": paginated(request, article_results, 10),
        "project_results": project_results[:10],
    })


class OwnerLogin(LoginView):
    template_name = "journal/login.html"
    authentication_form = OwnerAuthenticationForm
    redirect_authenticated_user = False

    @staticmethod
    def _bump_throttle(key):
        cache.add(key, 0, 600)
        try:
            return cache.incr(key)
        except ValueError:
            cache.add(key, 1, 600)
            return 1

    def post(self, request, *args, **kwargs):
        address = request.META.get("REMOTE_ADDR", "local")
        if settings.USE_REVERSE_PROXY:
            address = request.META.get("HTTP_X_REAL_IP", address)
        username = request.POST.get("username", "").strip().casefold()[:150]
        keys = [f"owner-login:{address}"]
        if username:
            keys.append(f"owner-login-user:{username}")
        if max(self._bump_throttle(key) for key in keys) > 8:
            response = render(request, self.template_name, {"throttled": True}, status=429)
            response.headers["Retry-After"] = "600"
            return response
        response = super().post(request, *args, **kwargs)
        if request.user.is_authenticated:
            cache.delete_many(keys)
        return response


@dataclass(frozen=True)
class DeskSection:
    label: str
    singular: str
    icon: str
    form: type
    search_fields: tuple[str, ...]
    attachment: str = ""


SECTIONS = {
    "articles": DeskSection("文章与笔记", "文章", "book-open", ArticleForm, ("title", "body", "tags__name")),
    "projects": DeskSection("项目管理", "项目", "layers", ProjectForm, ("title", "summary", "stack"), "attachment"),
    "music": DeskSection("音乐歌单", "曲目", "music", TrackForm, ("title", "artist", "album", "playlist"), "audio_file"),
    "goals": DeskSection("求职规划", "目标", "target", GoalForm, ("title", "next_action", "description")),
    "experience": DeskSection("经历管理", "经历", "briefcase", ExperienceForm, ("role", "organization", "description")),
    "achievements": DeskSection("证书与比赛", "成果", "award", AchievementForm,
                                ("title", "organization", "outcome", "description"), "proof"),
}


def get_section(section):
    if section not in SECTIONS:
        raise Http404
    return SECTIONS[section]


@owner_required
@require_safe
def desk(request):
    return render(request, "journal/desk/index.html", {
        "section": "overview",
        "article_count": Article.objects.count(), "project_count": Project.objects.count(),
        "goal_count": Goal.objects.exclude(state=Goal.State.DONE).count(),
        "experience_count": Experience.objects.count(),
        "achievement_count": Achievement.objects.count(),
        "track_count": Track.objects.count(),
        "talk_count": TalkPost.objects.count(),
        "comment_count": ArticleComment.objects.count(),
        "user_count": SocialAccount.objects.count(),
        "recent": Article.objects.order_by("-updated_at")[:5],
        "goals": Goal.objects.exclude(state=Goal.State.DONE).order_by("-updated_at")[:4],
    })


@owner_required
@require_safe
def desk_entries(request, section):
    config = get_section(section)
    order = ("-sort_order", "-pk") if section == "music" else ("-pk",) if section == "experience" else ("-updated_at", "-pk")
    entries = config.form.Meta.model.objects.order_by(*order)
    query = request.GET.get("q", "").strip()[:120]
    if query:
        matches = Q()
        for name in config.search_fields:
            matches |= Q(**{f"{name}__icontains": query})
        entries = entries.filter(matches).distinct()
    choices = Goal.State.choices if section == "goals" else Publication.choices if section in ("articles", "projects") else ()
    if section == "articles":
        choices = [*choices, ("scheduled", "待发布")]
    if section == "achievements":
        choices = Achievement.Kind.choices
    if section == "music":
        choices = (("public", "公开"), ("private", "仅自己"))
    selected = request.GET.get("state", "")
    if section == "articles" and selected == "scheduled":
        entries = entries.filter(status=Publication.PUBLIC, published_at__gt=timezone.now())
    elif section == "articles" and selected == Publication.PUBLIC:
        entries = entries.published()
    elif section == "achievements" and selected in Achievement.Kind.values:
        entries = entries.filter(kind=selected)
    elif section == "music" and selected in ("public", "private"):
        entries = entries.filter(is_public=(selected == "public"))
    elif selected in dict(choices):
        entries = entries.filter(**{"state" if section == "goals" else "status": selected})
    return render(request, "journal/desk/list.html", {
        "section": section, "section_config": config, "query": query, "choices": choices,
        "selected": selected, "page_obj": paginated(request, entries, 12),
    })


def remove_after_commit(file):
    if file:
        transaction.on_commit(lambda: file.storage.delete(file.name), robust=True)


def save_form(form, previous_file, attachment):
    entry = form.save()
    if previous_file and previous_file.name != getattr(entry, attachment).name:
        remove_after_commit(previous_file)
    return entry


@owner_required
@require_http_methods(["GET", "HEAD", "POST"])
def edit_entry(request, section, pk=None):
    config = get_section(section)
    model = config.form.Meta.model
    with transaction.atomic() if request.method == "POST" else nullcontext():
        entry = get_object_or_404(model, pk=pk) if pk is not None else model()
        # ModelForm 校验会在内存里修改实例，先保留旧内容供版本记录使用。
        original = get_object_or_404(Article, pk=pk) if pk and model is Article and request.method == "POST" else None
        previous_file = getattr(entry, config.attachment) if config.attachment else None
        form = config.form(request.POST, request.FILES, instance=entry) if request.method == "POST" else config.form(instance=entry)
        if request.method == "POST" and form.is_valid():
            if original:
                ArticleRevision.capture(original)
            entry = save_form(form, previous_file, config.attachment)
            if model is Article:
                ArticleRevision.capture(entry)
            messages.success(request, f"{config.singular}已保存。")
            return redirect("desk_entries", section=section)
    return render(request, "journal/desk/form.html", {
        "section": section, "section_config": config, "form": form, "entry": entry, "saved": pk is not None,
        "heading": f"{'编辑' if pk is not None else '新建'}{config.singular}",
        "back_url": reverse("desk_entries", args=[section]),
        "download_url": reverse("track_audio" if model is Track else "achievement_proof" if model is Achievement else "project_attachment", args=[pk])
                        if pk and previous_file else "",
        "preview_url": reverse("preview_entry", args=[section, pk]) if pk and model in (Article, Project) else "",
        "public_url": entry.get_absolute_url() if pk and model in (Article, Project)
                      and model.objects.published().filter(pk=pk).exists() else "",
        "ai_providers": available_providers() if model is Article else [],
    })


@owner_required
@require_safe
def article_history(request, pk):
    entry = get_object_or_404(Article, pk=pk)
    return render(request, "journal/desk/history.html", {
        "section": "articles", "entry": entry,
        "page_obj": paginated(request, entry.revisions.defer("body"), 15),
    })


@owner_required
@require_http_methods(["GET", "HEAD", "POST"])
def article_revision(request, pk, revision_pk):
    if request.method == "POST":
        with transaction.atomic():
            entry = get_object_or_404(Article, pk=pk)
            revision = get_object_or_404(entry.revisions, pk=revision_pk)
            ArticleRevision.capture(entry)
            for field in ("title", "summary", "kind", "body"):
                setattr(entry, field, getattr(revision, field))
            entry.save()
            entry.set_tags(revision.tags_text)
            ArticleRevision.capture(entry)
        messages.success(request, "已恢复选中的文章内容。")
        return redirect("edit_entry", section="articles", pk=pk)
    revision = get_object_or_404(ArticleRevision.objects.select_related("article"), article_id=pk, pk=revision_pk)
    return render(request, "journal/desk/revision.html", {"section": "articles", "revision": revision})


@owner_required
@require_safe
def preview_entry(request, section, pk):
    if section == "articles":
        entry = get_object_or_404(Article.objects.prefetch_related("tags"), pk=pk)
    elif section == "projects":
        entry = get_object_or_404(Project, pk=pk)
    else:
        raise Http404
    return render(request, "journal/detail.html", {
        "entry": entry, "is_project": section == "projects", "private_preview": True,
        "edit_url": reverse("edit_entry", args=[section, pk]),
    })


@owner_required
@require_http_methods(["GET", "HEAD", "POST"])
def delete_entry(request, section, pk):
    config = get_section(section)
    entry = get_object_or_404(config.form.Meta.model, pk=pk)
    if request.method == "POST":
        with transaction.atomic():
            entry = get_object_or_404(config.form.Meta.model, pk=pk)
            file = getattr(entry, config.attachment) if config.attachment else None
            entry.delete()
            remove_after_commit(file)
        messages.success(request, f"{config.singular}已删除。")
        return redirect("desk_entries", section=section)
    return render(request, "journal/desk/delete.html", {"section": section, "entry": entry})


@owner_required
@require_http_methods(["GET", "HEAD", "POST"])
def edit_profile(request):
    with transaction.atomic() if request.method == "POST" else nullcontext():
        profile = get_profile()
        previous_file = profile.resume
        form = ProfileForm(request.POST, request.FILES, instance=profile) if request.method == "POST" else ProfileForm(instance=profile)
        if request.method == "POST" and form.is_valid():
            save_form(form, previous_file, "resume")
            messages.success(request, "个人资料已保存。")
            return redirect("edit_profile")
    return render(request, "journal/desk/form.html", {
        "section": "profile", "form": form, "heading": "个人资料与简历", "back_url": reverse("desk"),
        "download_url": reverse("resume") if previous_file else "",
    })


@owner_required
@require_POST
def preview(request):
    return JsonResponse({"html": markdown_html(request.POST.get("body", "")[:120000])})
