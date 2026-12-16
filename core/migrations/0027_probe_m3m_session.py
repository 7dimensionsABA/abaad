import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0026_ref_codes"),
    ]

    operations = [
        migrations.AlterField(
            model_name="goalprobe",
            name="kind",
            field=models.CharField(choices=[("m2w", "احتفاظ بعد أسبوعين"), ("m1m", "احتفاظ بعد شهر"), ("m3m", "احتفاظ بعد 3 أشهر"), ("gen", "تعميم")], max_length=4, verbose_name="نوع الاختبار"),
        ),
        migrations.AddField(
            model_name="goalprobe",
            name="session",
            field=models.ForeignKey(blank=True, help_text="الجلسة الحية التي سُجّل فيها الاختبار، إن وُجدت", null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="probes", to="core.session"),
        ),
    ]
