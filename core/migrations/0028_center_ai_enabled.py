from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0027_probe_m3m_session"),
    ]

    operations = [
        migrations.AddField(
            model_name="center",
            name="ai_enabled",
            field=models.BooleanField(default=False, help_text="يقترح صياغة الملاحظات والتقارير وأهدافاً من التقييم. لا يُرسل اسم الطفل ولا بيانات الأسرة، ولا يُحفظ شيء إلا بعد مراجعة الأخصائي.", verbose_name="تفعيل المساعد الذكي"),
        ),
    ]
