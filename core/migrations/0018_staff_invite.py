import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    """دعوات الفريق (الأخصائيون والمشرفون)."""

    dependencies = [
        ("core", "0017_session_note"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="StaffInvite",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=150, verbose_name="الاسم")),
                ("email", models.EmailField(blank=True, max_length=254, verbose_name="البريد الإلكتروني")),
                ("phone", models.CharField(blank=True, max_length=20, verbose_name="الجوال")),
                ("role", models.CharField(choices=[("therapist", "أخصائي"), ("supervisor", "مشرف")], default="therapist", max_length=20, verbose_name="الدور")),
                ("token_hash", models.CharField(blank=True, db_index=True, max_length=64)),
                ("status", models.CharField(choices=[("pending", "بانتظار القبول"), ("accepted", "مقبولة"), ("revoked", "ملغاة")], default="pending", max_length=10)),
                ("expires_at", models.DateTimeField(blank=True, null=True)),
                ("sent_via", models.CharField(blank=True, choices=[("whatsapp", "واتساب"), ("email", "البريد"), ("link", "رابط")], max_length=10)),
                ("sent_at", models.DateTimeField(blank=True, null=True)),
                ("attempts", models.PositiveSmallIntegerField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("accepted_at", models.DateTimeField(blank=True, null=True)),
                ("branch", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to="core.branch", verbose_name="الفرع")),
                ("center", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="staff_invites", to="core.center")),
                ("created_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("user", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-created_at"]},
        ),
    ]
