import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0047_aba_credentials"),
    ]

    operations = [
        migrations.AddField(model_name="proprofile", name="degrees", field=models.JSONField(blank=True, default=list, verbose_name="المؤهل العلمي")),
        migrations.AddField(model_name="proprofile", name="major", field=models.CharField(blank=True, max_length=12, verbose_name="التخصص الأكاديمي")),
        migrations.AddField(model_name="proprofile", name="scopes", field=models.JSONField(blank=True, default=list, verbose_name="مجال العمل")),
        migrations.AddField(model_name="proprofile", name="interests", field=models.JSONField(blank=True, default=list, verbose_name="الاهتمامات المهنية")),
        migrations.AddField(model_name="proprofile", name="populations", field=models.JSONField(blank=True, default=list, verbose_name="الفئات التي أعمل معها")),
        migrations.AddField(model_name="proprofile", name="employers", field=models.CharField(blank=True, help_text="إن كنت تعمل في أكثر من جهة افصل بينها بفاصلة.", max_length=300, verbose_name="جهات العمل")),
        migrations.AddField(model_name="proprofile", name="links", field=models.CharField(blank=True, help_text="لينكد إن أو موقعك، رابط في كل سطر.", max_length=500, verbose_name="روابط مهنية")),
        migrations.AddField(model_name="proprofile", name="premium_until", field=models.DateField(blank=True, help_text="فارغ مع «ملف مميز» = بلا نهاية (مثل الأعضاء المؤسسين).", null=True, verbose_name="المميز حتى")),
        migrations.AddField(model_name="proprofile", name="premium_requested_at", field=models.DateTimeField(blank=True, null=True)),
        migrations.CreateModel(
            name="ProfileView",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("day", models.DateField()),
                ("center", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to="core.center")),
                ("profile", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="views", to="core.proprofile")),
            ],
            options={"unique_together": {("profile", "center", "day")}},
        ),
    ]
