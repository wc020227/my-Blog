from pathlib import Path
from zipfile import is_zipfile

from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.core.files.uploadedfile import UploadedFile
from django.core.validators import URLValidator
from django.utils import timezone
from PIL import Image, UnidentifiedImageError

from .models import Achievement, Article, ArticleComment, Experience, Goal, Profile, Project, Publication, TalkPost, TalkReply, Track


class OwnerAuthenticationForm(AuthenticationForm):
    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not user.is_superuser:
            raise forms.ValidationError(self.error_messages["invalid_login"], code="invalid_login",
                                        params={"username": self.username_field.verbose_name})


class MarkdownInput(forms.Textarea):
    def __init__(self, rows=14):
        super().__init__({"rows": rows, "data-markdown": "", "spellcheck": "false"})


class DateInput(forms.DateInput):
    input_type = "date"

    def __init__(self):
        super().__init__(format="%Y-%m-%d")


class AttachmentInput(forms.ClearableFileInput):
    template_name = "journal/file_input.html"


def validate_attachment(upload, suffix, limit):
    if not isinstance(upload, UploadedFile):
        return upload
    if upload.size > limit * 1024 * 1024:
        raise forms.ValidationError(f"文件大小上限为 {limit} MB。")
    if Path(upload.name).suffix.lower() != suffix:
        raise forms.ValidationError(f"请选择 {suffix.upper()[1:]} 文件。")
    valid = upload.read(5) == b"%PDF-" if suffix == ".pdf" else is_zipfile(upload)
    upload.seek(0)
    if not valid:
        raise forms.ValidationError("文件格式与扩展名不符。")
    return upload


class ArticleForm(forms.ModelForm):
    tags_text = forms.CharField(label="标签", max_length=160, required=False,
                                help_text="用逗号分隔，例如 Python, Django。")
    schedule_at = forms.DateTimeField(
        label="定时发布时间", required=False, input_formats=["%Y-%m-%dT%H:%M"],
        widget=forms.DateTimeInput(format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local"}),
    )

    class Meta:
        model = Article
        fields = ["title", "kind", "summary", "body", "tags_text", "status", "schedule_at", "is_pinned"]
        widgets = {"body": MarkdownInput()}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial.setdefault("schedule_at", self.instance.published_at if self.instance.is_scheduled else None)
        if self.instance.pk:
            self.initial.setdefault("tags_text", ",".join(self.instance.tag_list))
        zone = timezone.get_current_timezone_name()
        self.fields["schedule_at"].help_text = f"仅在选择「公开」时生效，时区为 {zone}。留空表示不设定时。"

    def clean(self):
        data = super().clean()
        scheduled = data.get("schedule_at")
        if scheduled and data.get("status") == Publication.PUBLIC and scheduled <= timezone.now():
            self.add_error("schedule_at", "定时发布时间需要晚于当前时间。已发布文章可留空。")
        return data

    def save(self, commit=True):
        now = timezone.now()
        scheduled = self.cleaned_data["schedule_at"] if self.instance.status == Publication.PUBLIC else None
        if scheduled or (self.instance.published_at and self.instance.published_at > now):
            self.instance.published_at = scheduled
        return super().save(commit=commit)

    def _save_m2m(self):
        super()._save_m2m()
        self.instance.set_tags(self.cleaned_data["tags_text"])


class ProjectForm(forms.ModelForm):
    class Meta:
        model = Project
        fields = ["title", "phase", "summary", "body", "stack", "repository_url", "demo_url",
                  "status", "attachment", "attachment_public"]
        widgets = {"body": MarkdownInput(), "attachment": AttachmentInput(attrs={"accept": ".zip"})}
        help_texts = {"stack": "用逗号分隔技术名称。", "attachment": "ZIP 文件，最大 20 MB。"}

    def clean_stack(self):
        return self.cleaned_data["stack"].replace("，", ",")

    def clean_attachment(self):
        return validate_attachment(self.cleaned_data["attachment"], ".zip", 20)


class GoalForm(forms.ModelForm):
    class Meta:
        model = Goal
        fields = ["title", "state", "due_on", "next_action", "description"]
        widgets = {"due_on": DateInput(), "description": forms.Textarea(attrs={"rows": 6})}


class ExperienceForm(forms.ModelForm):
    class Meta:
        model = Experience
        fields = ["role", "organization", "started_on", "ended_on", "description", "is_public"]
        widgets = {"started_on": DateInput(), "ended_on": DateInput(), "description": MarkdownInput(7)}
        help_texts = {"ended_on": "仍在继续的经历可以留空。"}

    def clean(self):
        data = super().clean()
        start, end = data.get("started_on"), data.get("ended_on")
        if start and end and start > end:
            self.add_error("ended_on", "结束日期应晚于或等于开始日期。")
        return data


class ProfileForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ["display_name", "headline", "bio", "contact", "resume", "resume_public"]
        widgets = {"bio": MarkdownInput(8), "resume": AttachmentInput(attrs={"accept": ".pdf"})}
        help_texts = {"resume": "PDF 文件，最大 10 MB。"}

    def clean_resume(self):
        return validate_attachment(self.cleaned_data["resume"], ".pdf", 10)


class AchievementForm(forms.ModelForm):
    verification_url = forms.URLField(label="公开核验链接", required=False, max_length=200,
                                       validators=[URLValidator(schemes=["http", "https"])], assume_scheme="https")

    class Meta:
        model = Achievement
        fields = ["title", "kind", "organization", "outcome", "role", "achieved_on", "description",
                  "verification_url", "proof", "is_public", "proof_public"]
        widgets = {"achieved_on": DateInput(), "description": forms.Textarea(attrs={"rows": 5}),
                   "proof": AttachmentInput(attrs={"accept": ".pdf,.jpg,.jpeg,.png,.webp"})}
        help_texts = {"proof": "PDF、JPEG、PNG 或 WebP，最大 8 MiB。公开记录与公开附件分别设置。"}

    def clean_proof(self):
        upload = self.cleaned_data["proof"]
        if not isinstance(upload, UploadedFile):
            return upload
        suffix = Path(upload.name).suffix.lower()
        if suffix == ".pdf":
            return validate_attachment(upload, ".pdf", 8)
        expected = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}.get(suffix)
        if not expected or upload.size > 8 * 1024 * 1024:
            raise forms.ValidationError("请上传 8 MiB 以内的 PDF、JPEG、PNG 或 WebP。")
        try:
            with Image.open(upload) as image:
                if image.format != expected or image.width * image.height > 24_000_000:
                    raise forms.ValidationError("图片格式不符或超过 2400 万像素。")
                image.verify()
        except (Image.DecompressionBombError, UnidentifiedImageError, OSError, SyntaxError, ValueError) as error:
            raise forms.ValidationError("无法读取这张图片。") from error
        finally:
            upload.seek(0)
        return upload


def validate_audio_upload(upload):
    if not isinstance(upload, UploadedFile):
        return upload
    if upload.size > 20 * 1024 * 1024:
        raise forms.ValidationError("音频文件大小上限为 20 MB。")
    suffix = Path(upload.name).suffix.lower()
    if suffix not in (".mp3", ".m4a", ".ogg", ".wav"):
        raise forms.ValidationError("仅支持 MP3、M4A、OGG 或 WAV 音频文件。")
    header = upload.read(12)
    upload.seek(0)
    valid = (
        (suffix == ".mp3" and (header.startswith(b"ID3") or (len(header) >= 2 and header[0] == 0xFF and (header[1] & 0xE0) == 0xE0)))
        or (suffix == ".ogg" and header.startswith(b"OggS"))
        or (suffix == ".wav" and header.startswith(b"RIFF"))
        or (suffix == ".m4a" and len(header) >= 8 and header[4:8] == b"ftyp")
    )
    if not valid:
        raise forms.ValidationError("音频文件格式与扩展名不符。")
    return upload


class TrackForm(forms.ModelForm):
    cover_url = forms.URLField(label="封面图片地址", required=False, max_length=500,
                               validators=[URLValidator(schemes=["http", "https"])], assume_scheme="https")
    audio_url = forms.URLField(label="外部音频链接", required=False, max_length=500,
                               validators=[URLValidator(schemes=["http", "https"])], assume_scheme="https")

    class Meta:
        model = Track
        fields = ["title", "artist", "album", "playlist", "cover_url", "audio_file", "audio_url",
                  "duration_seconds", "note", "sort_order", "is_public"]
        widgets = {
            "audio_file": AttachmentInput(attrs={"accept": ".mp3,.m4a,.ogg,.wav"}),
            "note": forms.Textarea(attrs={"rows": 3}),
        }
        help_texts = {
            "audio_file": "支持 MP3/M4A/OGG/WAV，最大 20 MB。与外部音频链接二选一即可。",
            "audio_url": "可填写直链音频 URL（推荐 HTTPS），若同时上传文件则优先播放本地文件。",
            "sort_order": "数字越大越靠前，默认 0。",
        }

    def clean_audio_file(self):
        return validate_audio_upload(self.cleaned_data["audio_file"])

    def clean(self):
        data = super().clean()
        audio_file = data.get("audio_file")
        audio_url = (data.get("audio_url") or "").strip()
        if not audio_file and not audio_url:
            raise forms.ValidationError("请上传音频文件，或填写外部音频链接。")
        return data


class TalkPostForm(forms.ModelForm):
    class Meta:
        model = TalkPost
        fields = ["topic", "title", "body"]
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "可选标题，留空则直接展示正文"}),
            "body": MarkdownInput(5),
        }


class TalkReplyForm(forms.ModelForm):
    class Meta:
        model = TalkReply
        fields = ["body"]
        widgets = {"body": forms.Textarea(attrs={"rows": 3, "placeholder": "写下你的回复…"})}


class ArticleCommentForm(forms.ModelForm):
    parent_id = forms.IntegerField(required=False, widget=forms.HiddenInput())

    class Meta:
        model = ArticleComment
        fields = ["body"]
        widgets = {"body": forms.Textarea(attrs={"rows": 4, "placeholder": "写下你的想法或疑问（支持纯文本换行）…"})}
