from django import template
from django.templatetags.static import static
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from markdown_it import MarkdownIt

register = template.Library()
markdown = MarkdownIt("commonmark", {"html": False}).enable(["table", "strikethrough"])


@register.simple_tag(takes_context=True)
def absolute_url(context, path):
    return context["request"].build_absolute_uri(path)


@register.filter
def markdown_html(content):
    return mark_safe(markdown.render(content or ""))


@register.simple_tag
def icon(name, size=20):
    # Sprite IDs are the fixed Lucide icon names used by the templates.
    return format_html(
        '<svg class="icon" width="{0}" height="{0}" aria-hidden="true">'
        '<use href="{1}#{2}"></use></svg>', int(size), static("lucide.svg"), name,
    )
