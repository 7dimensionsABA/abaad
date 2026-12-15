import datetime

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0011_dev_history"),
    ]

    operations = [
        migrations.CreateModel(
            name="GoalProbe",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("kind", models.CharField(choices=[("m2w", "احتفاظ بعد أسبوعين"), ("m1m", "احتفاظ بعد شهر"), ("gen", "تعميم")], max_length=4,
                                          verbose_name="نوع الاختبار")),
                ("dimension", models.CharField(blank=True, choices=[("", "—"), ("person", "شخص مختلف"), ("place", "مكان مختلف"),
                                                                    ("materials", "أدوات مختلفة"), ("instruction", "تعليمات مختلفة")],
                                               max_length=12, verbose_name="بُعد التعميم")),
                ("date", models.DateField(default=datetime.date.today, verbose_name="التاريخ")),
                ("correct", models.PositiveIntegerField(default=0, verbose_name="الاستجابات الصحيحة")),
                ("total", models.PositiveIntegerField(default=0, verbose_name="عدد المحاولات")),
                ("pct", models.FloatField(default=0, verbose_name="النسبة %")),
                ("passed", models.BooleanField(default=False, verbose_name="ناجح")),
                ("notes", models.CharField(blank=True, max_length=500, verbose_name="ملاحظة")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("goal", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="probes", to="core.goal")),
                ("recorded_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-date", "-id"]},
        ),
        migrations.CreateModel(
            name="CompetencyAssessment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("date", models.DateField(default=datetime.date.today, verbose_name="تاريخ التقييم")),
                ("scores", models.JSONField(default=dict, verbose_name="الدرجات")),
                ("pct", models.FloatField(default=0, verbose_name="النسبة %")),
                ("strengths", models.TextField(blank=True, verbose_name="نقاط القوة")),
                ("needs", models.TextField(blank=True, verbose_name="جوانب التطوير والخطة")),
                ("next_date", models.DateField(blank=True, null=True, verbose_name="موعد التقييم القادم")),
                ("acknowledged_at", models.DateTimeField(blank=True, null=True, verbose_name="اطلع عليه الأخصائي")),
                ("staff_comment", models.TextField(blank=True, verbose_name="تعليق الأخصائي")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("assessor", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL,
                                               verbose_name="المقيّم")),
                ("center", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="competency_assessments", to="core.center")),
                ("staff", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="competency_assessments", to=settings.AUTH_USER_MODEL,
                                            verbose_name="الأخصائي")),
            ],
            options={"ordering": ["-date", "-id"]},
        ),
        migrations.CreateModel(
            name="Notification",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("text", models.CharField(max_length=300)),
                ("url", models.CharField(blank=True, max_length=300)),
                ("read_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="notifications", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-created_at"]},
        ),
    ]
