from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0007_preference_assessment"),
    ]

    operations = [
        migrations.AddField(
            model_name="skill",
            name="age_min_months",
            field=models.PositiveSmallIntegerField(blank=True, null=True, verbose_name="العمر النمائي من (شهر)"),
        ),
        migrations.AddField(
            model_name="skill",
            name="age_max_months",
            field=models.PositiveSmallIntegerField(blank=True, null=True, verbose_name="العمر النمائي إلى (شهر)"),
        ),
    ]
