from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0012_supervisor_tools"),
    ]

    operations = [
        migrations.AddField(
            model_name="preferenceassessment",
            name="method",
            field=models.CharField(choices=[("paired", "العرض الزوجي"), ("mswo", "العرض المتعدد بدون إرجاع (MSWO)"), ("brief", "MSWO المختصر"), ("free", "العمل الحر"), ("single", "العرض المفرد"), ("pr", "تقييم المعزز (نسبة متصاعدة)"), ("raisd", "مقابلة ولي الأمر")], default="paired", max_length=10, verbose_name="الطريقة"),
        ),
        migrations.AddField(
            model_name="preferenceassessment",
            name="category",
            field=models.CharField(blank=True, choices=[("", "—"), ("edible", "أطعمة ومشروبات"), ("leisure", "ألعاب وأشياء"), ("activity", "أنشطة وأماكن"), ("mixed", "مختلطة")], max_length=10, verbose_name="فئة المثيرات"),
        ),
        migrations.AddField(
            model_name="preferenceassessment",
            name="data",
            field=models.JSONField(blank=True, default=dict, verbose_name="بيانات الطريقة"),
        ),
    ]
