import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0023_approver"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="diagnosis",
            name="source",
            field=models.CharField(blank=True, choices=[("", "المركز"), ("family", "الأسرة")], max_length=10, verbose_name="المصدر"),
        ),
        migrations.AddField(
            model_name="servicerecord",
            name="source",
            field=models.CharField(blank=True, choices=[("", "المركز"), ("family", "الأسرة")], max_length=10, verbose_name="المصدر"),
        ),
        migrations.CreateModel(
            name="FamilyIntake",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("data", models.JSONField(blank=True, default=dict)),
                ("status", models.CharField(choices=[("draft", "ناقصة"), ("submitted", "بانتظار المراجعة"), ("reviewed", "روجعت")], default="draft", max_length=10)),
                ("submitted_at", models.DateTimeField(blank=True, null=True)),
                ("reviewed_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("child", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="intake", to="core.child")),
                ("filled_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("reviewed_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
        ),
    ]
