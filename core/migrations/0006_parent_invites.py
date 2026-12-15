import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0005_center_logo"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ParentInvite",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=150, verbose_name="الاسم")),
                ("phone", models.CharField(blank=True, max_length=20, verbose_name="الجوال")),
                ("email", models.EmailField(blank=True, max_length=254, verbose_name="البريد الإلكتروني")),
                ("relation", models.CharField(choices=[("father", "الأب"), ("mother", "الأم"), ("guardian", "ولي أمر آخر")], default="guardian", max_length=10, verbose_name="الصفة")),
                ("token_hash", models.CharField(blank=True, db_index=True, max_length=64)),
                ("status", models.CharField(choices=[("pending", "بانتظار التفعيل"), ("accepted", "مفعّل"), ("revoked", "ملغاة")], default="pending", max_length=10)),
                ("expires_at", models.DateTimeField(blank=True, null=True)),
                ("sent_via", models.CharField(blank=True, choices=[("whatsapp", "واتساب"), ("email", "البريد"), ("link", "رابط")], max_length=10)),
                ("sent_at", models.DateTimeField(blank=True, null=True)),
                ("attempts", models.PositiveSmallIntegerField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("accepted_at", models.DateTimeField(blank=True, null=True)),
                ("center", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="parent_invites", to="core.center")),
                ("child", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="parent_invites", to="core.child")),
                ("created_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("user", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="ParentConsent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("version", models.CharField(max_length=10)),
                ("text", models.TextField()),
                ("ip", models.GenericIPAddressField(blank=True, null=True)),
                ("accepted_at", models.DateTimeField(auto_now_add=True)),
                ("child", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="consents", to="core.child")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="consents", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-accepted_at"]},
        ),
    ]
