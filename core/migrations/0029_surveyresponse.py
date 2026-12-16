import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0028_center_ai_enabled"),
    ]

    operations = [
        migrations.CreateModel(
            name="SurveyResponse",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("role", models.CharField(blank=True, max_length=20, verbose_name="الدور")),
                ("status", models.CharField(choices=[("snoozed", "مؤجل"), ("dismissed", "رفض"), ("submitted", "أُرسل")], default="snoozed", max_length=10, verbose_name="الحالة")),
                ("snooze_until", models.DateTimeField(blank=True, null=True, verbose_name="مؤجل حتى")),
                ("snoozes", models.PositiveSmallIntegerField(default=0, verbose_name="مرات التأجيل")),
                ("answers", models.JSONField(blank=True, default=dict, verbose_name="الإجابات")),
                ("nps", models.PositiveSmallIntegerField(blank=True, null=True, verbose_name="التوصية (0–10)")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="أول ظهور")),
                ("submitted_at", models.DateTimeField(blank=True, null=True, verbose_name="تاريخ الإرسال")),
                ("center", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to="core.center", verbose_name="المركز")),
                ("user", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="survey", to=settings.AUTH_USER_MODEL, verbose_name="المستخدم")),
            ],
            options={"ordering": ["-submitted_at", "-id"], "verbose_name": "تقييم البرنامج", "verbose_name_plural": "تقييمات البرنامج"},
        ),
    ]
