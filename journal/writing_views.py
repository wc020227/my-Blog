import json
import logging

from asgiref.sync import async_to_sync
from django import forms
from django.contrib import messages
from django.core.cache import cache
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST, require_safe
from openai import APIError, APIStatusError, APITimeoutError

from .models import AgentMessage, AgentSession, Article, ArticleRevision
from .views import owner_required
from .writing_agent import ACTIONS, MAX_REPLY_CHARS, MAX_SOURCE_CHARS, available_providers, extract_text, generate_reply

logger = logging.getLogger(__name__)


class WritingForm(forms.Form):
    provider = forms.ChoiceField()
    action = forms.ChoiceField(choices=[(name, name) for name in ACTIONS])
    prompt = forms.CharField(max_length=2000)
    materials = forms.CharField(max_length=MAX_SOURCE_CHARS, required=False)
    editor_text = forms.CharField(max_length=6000, required=False)
    history = forms.CharField(max_length=64000, required=False)
    session_id = forms.IntegerField(required=False, min_value=1)
    persist = forms.BooleanField(required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["provider"].choices = available_providers()

    def clean_history(self):
        try:
            history = json.loads(self.cleaned_data["history"] or "[]")
            if not isinstance(history, list) or len(history) > 16 or len(history) % 2:
                raise ValueError
            for index, item in enumerate(history):
                role = "user" if index % 2 == 0 else "assistant"
                if (not isinstance(item, dict) or item.keys() != {"role", "content"} or item["role"] != role
                        or not isinstance(item["content"], str) or len(item["content"]) > MAX_REPLY_CHARS):
                    raise ValueError
            return history
        except (ValueError, RecursionError) as error:
            raise forms.ValidationError("对话记录格式不正确，请开启新对话。") from error


def _load_session_history(session):
    recent = list(session.messages.order_by("-pk")[:16])
    recent.reverse()
    pairs = []
    index = 0
    while index + 1 < len(recent):
        first, second = recent[index], recent[index + 1]
        if first.role == AgentMessage.Role.USER and second.role == AgentMessage.Role.ASSISTANT:
            pairs.append({"role": "user", "content": first.content[:MAX_REPLY_CHARS]})
            pairs.append({"role": "assistant", "content": second.content[:MAX_REPLY_CHARS]})
            index += 2
        else:
            index += 1
    while pairs and len(json.dumps(pairs, ensure_ascii=False)) > 56000:
        pairs = pairs[2:]
    return pairs


def _serialize_session(session):
    return {
        "id": session.pk,
        "title": session.title,
        "provider": session.provider,
        "updated_at": timezone.localtime(session.updated_at).strftime("%m.%d %H:%M"),
        "url": reverse("writing_session_detail", args=[session.pk]),
        "delete_url": reverse("writing_session_delete", args=[session.pk]),
    }


def _serialize_message(msg):
    return {
        "id": msg.pk,
        "role": msg.role,
        "content": msg.content,
        "actions": msg.actions or [],
    }


@owner_required
@require_safe
def writing_room(request):
    sessions = list(AgentSession.objects.all()[:30])
    active_session = None
    if request.GET.get("new") != "1":
        requested = request.GET.get("session", "").strip()
        if requested.isdigit():
            active_session = AgentSession.objects.filter(pk=int(requested)).first()
        if active_session is None and sessions:
            active_session = sessions[0]
    session_messages = list(active_session.messages.all()) if active_session else []
    return render(request, "journal/desk/writing.html", {
        "section": "writing",
        "ai_providers": available_providers(),
        "sessions": sessions,
        "active_session": active_session,
        "session_messages": session_messages,
    })


@owner_required
@require_POST
def writing_reply(request):
    form = WritingForm(request.POST)
    if not form.is_valid():
        return JsonResponse({"error": "请确认已配置模型，并检查指令、素材和对话长度。"}, status=400)
    data = form.cleaned_data
    uploads = request.FILES.getlist("files")
    if len(uploads) > 3:
        return JsonResponse({"error": "一次最多附上 3 个素材文件。"}, status=400)

    # 单站主、单进程下以缓存挡住连续点击，模型请求期间不持有数据库事务。
    key = f"writing-in-flight:{request.user.pk}"
    if not cache.add(key, True, 120):
        return JsonResponse({"error": "上一条请求仍在处理，请稍后再试。"}, status=429)
    try:
        use_session = bool(data.get("persist") or data.get("session_id"))
        session = None
        if use_session and data.get("session_id"):
            session = AgentSession.objects.filter(pk=data["session_id"]).first()
            if session is None:
                return JsonResponse({"error": "该会话不存在或已被删除。"}, status=404)
        history = _load_session_history(session) if session else (data["history"] if not use_session else [])

        materials = [("粘贴的素材", data["materials"])] if data["materials"] else []
        remaining = MAX_SOURCE_CHARS - len(data["materials"])
        truncated = False
        for upload in uploads:
            if not remaining:
                truncated = True
                break
            content, file_truncated = extract_text(upload)
            materials.append((upload.name, content[:remaining]))
            truncated = truncated or file_truncated or len(content) > remaining
            remaining -= min(len(content), remaining)

        action_log = []
        reply = async_to_sync(generate_reply)(
            data["provider"],
            data["action"],
            data["prompt"],
            history,
            materials,
            data["editor_text"],
            action_log=action_log,
        )
        if not reply:
            return JsonResponse({"error": "模型没有返回可用内容，请换个指令或切换模型。"}, status=502)

        if use_session:
            with transaction.atomic():
                if session is None:
                    first_line = data["prompt"].splitlines()[0].strip()[:40]
                    session = AgentSession.objects.create(title=first_line or "新对话", provider=data["provider"])
                else:
                    session.provider = data["provider"]
                    session.save(update_fields=["provider", "updated_at"])
                AgentMessage.objects.create(session=session, role=AgentMessage.Role.USER, content=data["prompt"])
                AgentMessage.objects.create(
                    session=session,
                    role=AgentMessage.Role.ASSISTANT,
                    content=reply[:24000],
                    actions=action_log,
                )

        payload = {"reply": reply, "truncated": truncated, "actions": action_log}
        if session is not None:
            payload["session"] = _serialize_session(session)
        return JsonResponse(payload)
    except forms.ValidationError as error:
        return JsonResponse({"error": error.messages[0]}, status=400)
    except (TimeoutError, APITimeoutError):
        return JsonResponse({"error": "等待模型响应超时，请缩短素材或稍后再试。"}, status=504)
    except APIStatusError as error:
        logger.warning("Writing provider %s returned HTTP %d", data["provider"], error.status_code)
        details = {401: "请检查 API Key。", 402: "请检查账户余额。", 403: "请检查账户和模型权限。",
                   404: "请检查配置的模型名。", 429: "请求量或账户额度已达到限制。"}
        return JsonResponse({"error": f"模型服务返回 {error.status_code}。{details.get(error.status_code, '请稍后重试。')}"}, status=502)
    except (APIError, ValueError) as error:
        logger.warning("Writing provider %s failed with %s", data["provider"], type(error).__name__)
        return JsonResponse({"error": "写作请求未完成，请检查网络或缩短任务后重试。"}, status=502)
    finally:
        cache.delete(key)


@owner_required
@require_safe
def writing_session_detail(request, pk):
    session = get_object_or_404(AgentSession, pk=pk)
    return JsonResponse({
        "session": _serialize_session(session),
        "messages": [_serialize_message(msg) for msg in session.messages.all()],
    })


@owner_required
@require_POST
def writing_session_delete(request, pk):
    session = get_object_or_404(AgentSession, pk=pk)
    session.delete()
    return JsonResponse({"deleted": True, "id": pk})


@owner_required
@require_POST
def writing_draft(request):
    title = request.POST.get("title", "").strip()[:140]
    body = request.POST.get("body", "").strip()
    if not body or len(body) > MAX_REPLY_CHARS:
        messages.error(request, "请选择一条有效的写作回复。")
        return redirect("writing_room")
    with transaction.atomic():
        entry = Article.objects.create(title=title or "AI 写作草稿", body=body)
        ArticleRevision.capture(entry)
    messages.success(request, "已存为草稿，可以继续编辑后发布。")
    return redirect("edit_entry", section="articles", pk=entry.pk)
