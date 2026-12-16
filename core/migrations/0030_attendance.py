import datetime

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0029_surveyresponse"),
    ]

    operations = [
        migrations.AddField(
            model_name="center",
            name="terms_url",
            field=models.URLField(blank=True, help_text="يظهر للأسرة عند الاعتذار عن موعد، ويُستند إليه في قرار احتساب الغياب.", verbose_name="رابط شروط وأحكام الخدمة"),
        ),
        migrations.AddField(
            model_name="center",
            name="notice_hours",
            field=models.PositiveSmallIntegerField(default=24, help_text="اعتذار الأسرة قبل الموعد بهذه المدة أو أكثر يُقترح «متوافقاً مع الشروط».", verbose_name="مهلة الاعتذار حسب الشروط (ساعة)"),
        ),
        migrations.CreateModel(
            name="SessionPackage",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("size", models.PositiveSmallIntegerField(default=12, verbose_name="عدد جلسات الباقة")),
                ("start_date", models.DateField(default=datetime.date.today, verbose_name="تاريخ البداية")),
                ("expires_on", models.DateField(blank=True, null=True, verbose_name="تنتهي صلاحيتها في")),
                ("minutes", models.PositiveSmallIntegerField(default=60, verbose_name="مدة الجلسة (دقيقة)")),
                ("is_active", models.BooleanField(default=True, verbose_name="نشطة")),
                ("note", models.CharField(blank=True, max_length=300, verbose_name="ملاحظة")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("child", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="packages", to="core.child")),
                ("created_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("therapist", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL, verbose_name="الأخصائي")),
            ],
            options={"verbose_name": "باقة جلسات", "verbose_name_plural": "باقات الجلسات", "ordering": ["-is_active", "-start_date", "-id"]},
        ),
        migrations.CreateModel(
            name="Appointment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("date", models.DateField(verbose_name="التاريخ")),
                ("time", models.TimeField(blank=True, null=True, verbose_name="الوقت")),
                ("original_date", models.DateField(blank=True, null=True, verbose_name="التاريخ الأصلي")),
                ("status", models.CharField(choices=[("scheduled", "مقرر"), ("attended", "حضر"), ("absent", "لم يحضر")], default="scheduled", max_length=10, verbose_name="الحالة")),
                ("reason", models.CharField(blank=True, choices=[("family", "تعذّر الأسرة"), ("therapist", "تعذّر الأخصائي"), ("center", "تعذّر المركز")], max_length=10, verbose_name="سبب الغياب")),
                ("terms", models.CharField(blank=True, choices=[("ok", "متوافق مع شروط وأحكام الخدمة"), ("breach", "غير متوافق مع شروط وأحكام الخدمة")], max_length=6, verbose_name="حسب شروط الخدمة")),
                ("counts", models.BooleanField(default=False, verbose_name="تُحسب من الباقة")),
                ("by_parent", models.BooleanField(default=False, verbose_name="اعتذار من الأسرة عبر البوابة")),
                ("note", models.CharField(blank=True, max_length=300, verbose_name="ملاحظة")),
                ("recorded_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("child", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="appointments", to="core.child")),
                ("package", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="appointments", to="core.sessionpackage")),
                ("recorded_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("session", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="appointments", to="core.session")),
                ("therapist", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="appointments", to=settings.AUTH_USER_MODEL, verbose_name="الأخصائي")),
            ],
            options={"verbose_name": "موعد جلسة", "verbose_name_plural": "مواعيد الجلسات", "ordering": ["date", "time", "id"]},
        ),
    ]
