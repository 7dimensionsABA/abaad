import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0014_merge_competency_preference"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="center",
            name="share_code",
            field=models.CharField(blank=True, max_length=12, null=True, unique=True, verbose_name="رمز المركز لأولياء الأمور"),
        ),
        migrations.AddField(
            model_name="child",
            name="transferred_at",
            field=models.DateTimeField(blank=True, null=True, verbose_name="تاريخ النقل"),
        ),
        migrations.AddField(
            model_name="child",
            name="transferred_to",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to="core.center", verbose_name="نُقل إلى"),
        ),
        migrations.CreateModel(
            name="ChildTransfer",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("phone", models.CharField(max_length=20, verbose_name="جوال ولي الأمر")),
                ("email", models.EmailField(blank=True, max_length=254)),
                ("sections", models.JSONField(blank=True, default=list)),
                ("status", models.CharField(choices=[("pending", "بانتظار موافقة ولي الأمر"), ("awaiting", "بانتظار قبول المركز"), ("accepted", "تم"), ("declined", "مرفوض"), ("cancelled", "ملغى"), ("locked", "أُغلق بعد محاولات خاطئة")], default="pending", max_length=10)),
                ("mode", models.CharField(choices=[("transfer", "نقل"), ("share", "مشاركة")], default="transfer", max_length=10)),
                ("by_parent", models.BooleanField(default=False)),
                ("token_hash", models.CharField(blank=True, db_index=True, max_length=64)),
                ("expires_at", models.DateTimeField(blank=True, null=True)),
                ("sent_at", models.DateTimeField(blank=True, null=True)),
                ("attempts", models.PositiveSmallIntegerField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("decided_at", models.DateTimeField(blank=True, null=True)),
                ("decided_ip", models.GenericIPAddressField(blank=True, null=True)),
                ("from_center", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="transfers_out", to="core.center")),
                ("from_child", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="transfers_out", to="core.child")),
                ("new_child", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="transfers_in", to="core.child")),
                ("requested_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("to_center", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="transfers_in", to="core.center")),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="ChildShare",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("ended_at", models.DateTimeField(blank=True, null=True)),
                ("center", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="shared_children", to="core.center")),
                ("child", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="shares", to="core.child")),
                ("ended_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-created_at"]},
        ),
    ]
