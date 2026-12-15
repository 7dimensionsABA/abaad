import datetime

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0009_comm_board"),
    ]

    operations = [
        migrations.CreateModel(
            name="FamilyGoal",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("title", models.CharField(max_length=300, verbose_name="الهدف المنزلي")),
                ("how_to", models.TextField(blank=True, verbose_name="طريقة التطبيق للأسرة")),
                ("target_per_week", models.PositiveIntegerField(default=5, verbose_name="مرات الممارسة المطلوبة أسبوعياً")),
                ("is_active", models.BooleanField(default=True, verbose_name="نشط")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("child", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="family_goals", to="core.child")),
                ("created_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("goal", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to="core.goal",
                                           verbose_name="مرتبط بهدف في الخطة")),
            ],
            options={"ordering": ["-is_active", "-created_at"]},
        ),
        migrations.CreateModel(
            name="FamilyPractice",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("date", models.DateField(default=datetime.date.today, verbose_name="التاريخ")),
                ("result", models.CharField(choices=[("ind", "أداها بنفسه"), ("help", "بمساعدة"), ("no", "لم يؤدها")], default="ind", max_length=5,
                                            verbose_name="النتيجة")),
                ("notes", models.CharField(blank=True, max_length=500, verbose_name="ملاحظة")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("family_goal", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="practices", to="core.familygoal")),
                ("recorded_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-date", "-id"]},
        ),
        migrations.CreateModel(
            name="FamilyEngagement",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("date", models.DateField(default=datetime.date.today, verbose_name="التاريخ")),
                ("attended", models.BooleanField(default=False, verbose_name="حضرت الأسرة الجلسة أو جزءاً منها")),
                ("participation", models.PositiveSmallIntegerField(default=3, verbose_name="المشاركة والتفاعل (1-5)")),
                ("homework", models.PositiveSmallIntegerField(default=3, verbose_name="تطبيق الواجبات المنزلية (1-5)")),
                ("notes", models.CharField(blank=True, max_length=500, verbose_name="ملاحظة")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("child", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="family_engagement", to="core.child")),
                ("recorded_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("session", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="family_engagement",
                                                 to="core.session")),
            ],
            options={"ordering": ["-date", "-id"]},
        ),
    ]
