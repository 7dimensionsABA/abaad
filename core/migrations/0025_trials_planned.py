from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0024_family_intake"),
    ]

    operations = [
        migrations.AddField(
            model_name="goal",
            name="trials_planned",
            field=models.PositiveSmallIntegerField(blank=True, default=10, help_text="5 أو 10، أو فارغ = حسب الفرص الطبيعية في الجلسة", null=True, verbose_name="عدد المحاولات في الجلسة"),
        ),
    ]
