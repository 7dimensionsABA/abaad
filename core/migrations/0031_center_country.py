from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0030_attendance"),
    ]

    operations = [
        migrations.AddField(
            model_name="center",
            name="country",
            field=models.CharField(default="SA", max_length=2, verbose_name="الدولة"),
        ),
        migrations.AlterField(
            model_name="center",
            name="phones",
            field=models.CharField(blank=True, help_text="بدون مفتاح الدولة، مثل 5XXXXXXXX", max_length=200, verbose_name="رقم التواصل"),
        ),
        migrations.AlterField(
            model_name="center",
            name="phone2",
            field=models.CharField(blank=True, help_text="بدون مفتاح الدولة", max_length=40, verbose_name="رقم تواصل إضافي"),
        ),
    ]
