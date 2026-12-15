import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0008_skill_age_band"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="CommBoard",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("cols", models.PositiveSmallIntegerField(default=3, verbose_name="عدد الأعمدة")),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("child", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="comm_board", to="core.child")),
            ],
        ),
        migrations.CreateModel(
            name="CommCard",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("label", models.CharField(max_length=60, verbose_name="الكلمة")),
                ("category", models.CharField(choices=[("person", "أشخاص"), ("action", "أفعال"), ("thing", "أشياء"), ("describe", "صفات ومشاعر"), ("social", "كلمات اجتماعية"), ("other", "أخرى")], default="thing", max_length=10, verbose_name="التصنيف")),
                ("image", models.TextField(blank=True, help_text="data URL مصغّرة", verbose_name="الصورة")),
                ("audio", models.TextField(blank=True, help_text="data URL", verbose_name="الصوت المسجّل")),
                ("order", models.PositiveIntegerField(default=0)),
                ("hidden", models.BooleanField(default=False, verbose_name="مخفية")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("board", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="cards", to="core.commboard")),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["order", "id"]},
        ),
        migrations.CreateModel(
            name="CommEvent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("label", models.CharField(max_length=60)),
                ("independent", models.BooleanField(default=True)),
                ("at", models.DateTimeField(default=django.utils.timezone.now)),
                ("card", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="events", to="core.commcard")),
                ("child", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="comm_events", to="core.child")),
                ("recorded_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("session", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="comm_events", to="core.session")),
            ],
            options={"ordering": ["at"]},
        ),
    ]
