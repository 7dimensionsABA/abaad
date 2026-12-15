import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0012_supervisor_tools"),
    ]

    operations = [
        migrations.AddField(
            model_name="competencyassessment",
            name="framework",
            field=models.JSONField(blank=True, default=dict, verbose_name="البنود والدرجات وقت التقييم"),
        ),
        migrations.CreateModel(
            name="CompetencyFramework",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("data", models.JSONField(default=dict)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("center", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="competency_framework", to="core.center")),
                ("updated_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
        ),
    ]
