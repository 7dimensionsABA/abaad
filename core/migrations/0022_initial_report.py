import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0021_center_contact"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="servicerecord",
            name="sessions_per_week",
            field=models.PositiveSmallIntegerField(blank=True, null=True, verbose_name="عدد الجلسات أسبوعياً"),
        ),
        migrations.AddField(
            model_name="servicerecord",
            name="session_minutes",
            field=models.PositiveSmallIntegerField(blank=True, null=True, verbose_name="مدة الجلسة (دقيقة)"),
        ),
        migrations.AlterField(
            model_name="servicerecord",
            name="hours_per_week",
            field=models.DecimalField(blank=True, decimal_places=1, help_text="تُحسب تلقائياً من عدد الجلسات ومدتها إذا تُركت فارغة", max_digits=4, null=True, verbose_name="ساعات أسبوعياً"),
        ),
        migrations.CreateModel(
            name="InitialReport",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("title", models.CharField(default="التقرير الأولي", max_length=150, verbose_name="عنوان التقرير")),
                ("sections", models.JSONField(blank=True, default=dict)),
                ("data", models.JSONField(blank=True, default=dict)),
                ("status", models.CharField(choices=[("draft", "مسودة"), ("approved", "معتمد")], default="draft", max_length=10)),
                ("approved_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("approved_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("child", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="initial_reports", to="core.child")),
                ("created_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-created_at"]},
        ),
    ]
