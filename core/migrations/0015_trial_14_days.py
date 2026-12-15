from django.db import migrations, models


class Migration(migrations.Migration):
    """تقصير تجربة الباقة الاحترافية إلى 14 يوماً (تغيير اسم الخيار فقط)."""

    dependencies = [
        ("core", "0014_merge_competency_preference"),
    ]

    operations = [
        migrations.AlterField(
            model_name="center",
            name="plan",
            field=models.CharField(
                choices=[("trial", "تجربة المحترف (14 يوماً)"), ("free", "انطلاقة"), ("pro", "المحترف"), ("center", "المؤسسات")],
                default="trial", max_length=12, verbose_name="الباقة"),
        ),
    ]
