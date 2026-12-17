from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0046_home_challenge"),
    ]

    operations = [
        migrations.AddField(
            model_name="credential",
            name="aba_code",
            field=models.CharField(blank=True, choices=[("BCBA-D", "BCBA-D · محلل سلوك معتمد بدرجة الدكتوراه (BACB)"), ("BCBA", "BCBA · محلل سلوك معتمد (BACB)"), ("BCaBA", "BCaBA · مساعد محلل سلوك معتمد (BACB)"), ("RBT", "RBT · فني سلوك مسجّل (BACB)"), ("QBA", "QBA · محلل سلوك مؤهل (QABA)"), ("QASP-S", "QASP-S · ممارس مؤهل لخدمات التوحد - مشرف (QABA)"), ("ABAT", "ABAT · فني تحليل سلوك تطبيقي (QABA)"), ("IBA", "IBA · محلل سلوك دولي (IBAO)"), ("IBT", "IBT · فني سلوك دولي (IBAO)"), ("LOCAL", "تصنيف أو ترخيص محلي في تحليل السلوك")], help_text="اختره إن كانت الشهادة اعتماداً في تحليل السلوك، لتظهر في البحث المفلتر بالاعتمادات.", max_length=8, verbose_name="اعتماد في تحليل السلوك التطبيقي"),
        ),
        migrations.AddField(
            model_name="credential",
            name="expires_on",
            field=models.DateField(blank=True, null=True, verbose_name="تاريخ انتهاء الاعتماد"),
        ),
    ]
