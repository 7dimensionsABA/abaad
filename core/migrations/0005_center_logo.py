from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0004_new_plans_and_features"),
    ]

    operations = [
        migrations.AddField(
            model_name="center",
            name="logo",
            field=models.TextField(blank=True, help_text="صورة الشعار (data URL) تظهر في رأس التقارير", verbose_name="الشعار"),
        ),
    ]
