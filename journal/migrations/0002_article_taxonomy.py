from unicodedata import normalize

from django.db import migrations, models


def copy_tags(apps, schema_editor):
    Article = apps.get_model("journal", "Article")
    Tag = apps.get_model("journal", "Tag")
    database = schema_editor.connection.alias
    for article in Article.objects.using(database).order_by("pk").iterator():
        tags = []
        for name in article.legacy_tags.replace("，", ",").split(","):
            if name := name.strip():
                key = normalize("NFC", name).casefold()
                tag, _ = Tag.objects.using(database).get_or_create(key=key, defaults={"name": name})
                tags.append(tag)
        article.tags.set(tags)


def restore_tags(apps, schema_editor):
    Article = apps.get_model("journal", "Article")
    database = schema_editor.connection.alias
    for article in Article.objects.using(database).prefetch_related("tags").iterator(chunk_size=200):
        article.legacy_tags = ",".join(tag.name for tag in article.tags.all())
        article.save(using=database, update_fields=["legacy_tags"])


class Migration(migrations.Migration):
    dependencies = [("journal", "0001_initial")]
    operations = [
        migrations.RenameField(model_name="article", old_name="tags", new_name="legacy_tags"),
        migrations.CreateModel(
            name="Tag",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=160, verbose_name="标签名")),
                ("key", models.CharField(max_length=512, unique=True)),
            ],
            options={"ordering": ["key"]},
        ),
        migrations.AddField(
            model_name="article", name="tags",
            field=models.ManyToManyField(blank=True, related_name="articles", to="journal.tag", verbose_name="标签"),
        ),
        migrations.AddField(
            model_name="article", name="is_pinned", field=models.BooleanField(default=False, verbose_name="置顶文章"),
        ),
        migrations.RunPython(copy_tags, restore_tags),
        migrations.RemoveField(model_name="article", name="legacy_tags"),
    ]
