from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0020_children_scope"),
    ]

    operations = [
        migrations.AlterField(
            model_name="center",
            name="phones",
            field=models.CharField(blank=True, max_length=200, verbose_name="رقم التواصل"),
        ),
        migrations.AddField(
            model_name="center",
            name="phone2",
            field=models.CharField(blank=True, max_length=40, verbose_name="رقم تواصل إضافي"),
        ),
        migrations.AddField(
            model_name="center",
            name="website",
            field=models.URLField(blank=True, help_text="اختياري، مثل https://www.example.com", verbose_name="الموقع الإلكتروني"),
        ),
    ]
