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
                ("role", models.CharField(blank=True, max_length=20)),
                ("status", models.CharField(choices=[("snoozed", "مؤجل"), ("dismissed", "رفض"), ("submitted", "أُرسل")], default="snoozed", max_length=10)),
                ("snooze_until", models.DateTimeField(blank=True, null=True)),
                ("snoozes", models.PositiveSmallIntegerField(default=0)),
                ("answers", models.JSONField(blank=True, default=dict)),
                ("nps", models.PositiveSmallIntegerField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("submitted_at", models.DateTimeField(blank=True, null=True)),
                ("center", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to="core.center")),
                ("user", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="survey", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-submitted_at", "-id"]},
        ),
    ]
