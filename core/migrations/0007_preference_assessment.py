import datetime

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0006_parent_invites"),
    ]

    operations = [
        migrations.CreateModel(
            name="PreferenceAssessment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("date", models.DateField(default=datetime.date.today, verbose_name="التاريخ")),
                ("items", models.JSONField(default=list, help_text='[{"name": "فقاعات", "img": "data:image/jpeg;base64,..."}]', verbose_name="العناصر")),
                ("trials", models.JSONField(default=list, help_text="[[رقم العنصر الأيمن, رقم العنصر الأيسر, رقم المختار أو null]]",
                                            verbose_name="المحاولات")),
                ("notes", models.TextField(blank=True, verbose_name="ملاحظات")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("child", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="preference_assessments",
                                            to="core.child")),
                ("created_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+",
                                                 to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-date", "-id"]},
        ),
    ]
