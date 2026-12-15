from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0022_initial_report"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="approver",
            field=models.BooleanField(blank=True, help_text="يحددها مدير المركز. «حسب الدور»: المشرف يعتمد والأخصائي لا.", null=True, verbose_name="صلاحية اعتماد التقارير والخطط"),
        ),
        migrations.AddField(
            model_name="staffinvite",
            name="approver",
            field=models.BooleanField(blank=True, null=True),
        ),
    ]
