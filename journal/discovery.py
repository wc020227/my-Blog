from django.contrib.sitemaps import Sitemap
from django.contrib.syndication.views import Feed
from django.urls import reverse, reverse_lazy
from django.utils.html import escape

from .models import Article, Project


class ArticleFeed(Feed):
    title = "亦灿灿的小窝"
    description = "学习笔记与个人随笔"
    link = reverse_lazy("articles")
    feed_url = reverse_lazy("feed")

    def items(self):
        return Article.objects.published().defer("body")[:20]

    def item_title(self, item):
        return item.title

    def item_description(self, item):
        return escape(item.summary)

    def item_pubdate(self, item):
        return item.published_at

    def item_updateddate(self, item):
        return item.updated_at


class SitePages(Sitemap):
    def items(self):
        return ("home", "articles", "projects", "achievements", "about", "archive", "tags")

    def location(self, item):
        return reverse(item)


class PublicEntries(Sitemap):
    def __init__(self, model):
        self.model = model

    def items(self):
        return self.model.objects.published().only("pk", "published_at", "updated_at")

    def lastmod(self, item):
        return item.updated_at


sitemaps = {"pages": SitePages, "articles": PublicEntries(Article), "projects": PublicEntries(Project)}
