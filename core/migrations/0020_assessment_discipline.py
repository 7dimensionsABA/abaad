from django.db import migrations, models

DISCIPLINES = [("aba", "تحليل السلوك التطبيقي"), ("slp", "التخاطب والنطق"), ("ot", "العلاج الوظيفي"), ("pt", "العلاج الطبيعي"),
               ("edu", "التربية الخاصة")]


class Migration(migrations.Migration):
    """تقييم مستقل لكل تخصص، وربط مجالات البنك بالمعايير."""

    dependencies = [("core", "0019_disciplines_measures")]

    operations = [
        migrations.AddField("assessment", "discipline", models.CharField("التخصص", max_length=5, choices=DISCIPLINES, default="aba")),
        migrations.AddField("skilldomain", "standard", models.CharField("المعيار المرتبط", max_length=150, blank=True,
                            help_text="مثل معيار من معايير التعلم المبكر النمائية")),
    ]
