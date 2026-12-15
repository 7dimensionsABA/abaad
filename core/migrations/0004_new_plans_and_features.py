"""الباقات الجديدة (انطلاقة، المحترف، المؤسسات) والميزات: الفروع، تحليل المهمة، طرق قياس إضافية، اتفاق المراقبين."""
import datetime

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

MEASURES = [("freq", "التكرار"), ("dur", "المدة"), ("lat", "الكمون"), ("int", "الفواصل الجزئية"), ("wint", "الفواصل الكلية"),
            ("mts", "العيّنة اللحظية"), ("abc", "ABC")]

# الترتيب مهم: «pro» القديمة (المركز الاحترافي) تصبح «center» قبل أن تصبح «individual» القديمة «pro»
OLD_TO_NEW = [("pro", "center"), ("enterprise", "center"), ("center", "center"), ("individual", "pro")]


def forwards(apps, schema_editor):
    Center = apps.get_model("core", "Center")
    done = set()
    for old, new in OLD_TO_NEW:
        ids = list(Center.objects.filter(plan=old).exclude(pk__in=done).values_list("pk", flat=True))
        Center.objects.filter(pk__in=ids).update(plan=new)
        done.update(ids)


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0003_behavior_phase"),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="center",
            name="plan",
            field=models.CharField(
                choices=[("trial", "تجربة المحترف (30 يوماً)"), ("free", "انطلاقة"), ("pro", "المحترف"), ("center", "المؤسسات")],
                default="trial", max_length=12, verbose_name="الباقة"),
        ),
        migrations.CreateModel(
            name="Branch",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=150, verbose_name="اسم الفرع")),
                ("city", models.CharField(blank=True, max_length=100, verbose_name="المدينة")),
                ("center", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="branches", to="core.center",
                                             verbose_name="المركز")),
            ],
            options={"verbose_name": "فرع", "verbose_name_plural": "الفروع", "ordering": ["name"]},
        ),
        migrations.AddField(
            model_name="user",
            name="branch",
            field=models.ForeignKey(blank=True, help_text="فارغ = كل الفروع", null=True, on_delete=django.db.models.deletion.SET_NULL,
                                    related_name="users", to="core.branch", verbose_name="الفرع"),
        ),
        migrations.AddField(
            model_name="child",
            name="branch",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="children",
                                    to="core.branch", verbose_name="الفرع"),
        ),
        migrations.AddField(
            model_name="goal",
            name="kind",
            field=models.CharField(choices=[("dtt", "محاولات منفصلة"), ("ta", "تحليل مهمة")], default="dtt", max_length=5,
                                   verbose_name="نوع الهدف"),
        ),
        migrations.AddField(
            model_name="goal",
            name="chaining",
            field=models.CharField(blank=True, choices=[("total", "تسلسل كلي"), ("forward", "تسلسل أمامي"), ("backward", "تسلسل خلفي")],
                                   default="total", max_length=10, verbose_name="طريقة التسلسل"),
        ),
        migrations.AlterField(
            model_name="behaviorrecord",
            name="measure",
            field=models.CharField(choices=MEASURES, max_length=5, verbose_name="نوع التسجيل"),
        ),
        migrations.AlterField(
            model_name="behaviorrecord",
            name="value",
            field=models.FloatField(default=0, help_text="التكرار: عدد المرات / المدة: دقائق / الكمون: متوسط الثواني / الفواصل والعيّنة: نسبة % / ABC: 1",
                                    verbose_name="القيمة"),
        ),
        migrations.AlterField(
            model_name="behaviorplan",
            name="measure",
            field=models.CharField(choices=MEASURES, default="freq", max_length=5, verbose_name="طريقة القياس"),
        ),
        migrations.CreateModel(
            name="IOARecord",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("kind", models.CharField(choices=[("trial", "محاولة بمحاولة"), ("interval", "فاصل بفاصل"), ("total", "العدد الكلي"),
                                                   ("duration", "المدة")], default="trial", max_length=10, verbose_name="طريقة الحساب")),
                ("behavior", models.CharField(blank=True, max_length=200, verbose_name="السلوك")),
                ("date", models.DateField(default=datetime.date.today, verbose_name="التاريخ")),
                ("secondary_name", models.CharField(blank=True, max_length=150, verbose_name="اسم المراقب الثاني (من خارج النظام)")),
                ("primary_data", models.CharField(blank=True, max_length=1000)),
                ("secondary_data", models.CharField(blank=True, max_length=1000)),
                ("primary_value", models.FloatField(blank=True, null=True)),
                ("secondary_value", models.FloatField(blank=True, null=True)),
                ("agreement", models.FloatField(default=0, verbose_name="نسبة الاتفاق %")),
                ("notes", models.TextField(blank=True, verbose_name="ملاحظات")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("child", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="ioa_records", to="core.child")),
                ("goal", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+",
                                           to="core.goal", verbose_name="الهدف")),
                ("primary_observer", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+",
                                                       to=settings.AUTH_USER_MODEL)),
                ("secondary_observer", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                                         related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-date", "-id"]},
        ),
    ]
