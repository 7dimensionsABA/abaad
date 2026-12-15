from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0019_disciplines_measures"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="all_children",
            field=models.BooleanField(default=False, help_text="للأخصائي: بدونها يرى الأطفال المسندين إليه فقط. المشرف والمدير يريان الكل دائماً.", verbose_name="يرى كل أطفال المركز"),
        ),
        migrations.AddField(
            model_name="staffinvite",
            name="all_children",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="staffinvite",
            name="children",
            field=models.ManyToManyField(blank=True, related_name="+", to="core.child"),
        ),
    ]
