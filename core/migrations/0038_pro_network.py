import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0037_user_guide_seen"),
    ]

    operations = [
        migrations.CreateModel(
            name="ProProfile",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("slug", models.SlugField(max_length=40, unique=True, verbose_name="رابط الملف")),
                ("headline", models.CharField(blank=True, help_text="مثل: أخصائي تحليل سلوك تطبيقي · مشرف سريري", max_length=150, verbose_name="المسمى المهني")),
                ("discipline", models.CharField(choices=[("aba", "تحليل السلوك التطبيقي"), ("slp", "التخاطب والنطق"), ("ot", "العلاج الوظيفي"), ("pt", "العلاج الطبيعي"), ("edu", "التربية الخاصة")], default="aba", max_length=5, verbose_name="التخصص")),
                ("bio", models.TextField(blank=True, max_length=1500, verbose_name="نبذة")),
                ("country", models.CharField(default="SA", max_length=2, verbose_name="الدولة")),
                ("city", models.CharField(blank=True, max_length=100, verbose_name="المدينة")),
                ("years", models.PositiveSmallIntegerField(blank=True, null=True, verbose_name="سنوات الخبرة")),
                ("languages", models.CharField(blank=True, default="العربية", max_length=100, verbose_name="اللغات")),
                ("visibility", models.CharField(choices=[("public", "عام: يظهر لأي زائر"), ("members", "للأعضاء المسجلين في أبعاد فقط"), ("hidden", "مخفي: لا يظهر لأحد")], default="members", max_length=8, verbose_name="من يرى ملفي")),
                ("show_stats", models.BooleanField(default=True, help_text="أرقام مجمّعة من عملك في أبعاد (جلسات، ساعات، أهداف متقنة) دون أي بيانات أطفال.", verbose_name="إظهار سجل الإنجاز للأعضاء")),
                ("show_contact", models.BooleanField(default=True, verbose_name="السماح للمراكز بمعرفة وسيلة التواصل")),
                ("open_to_work", models.BooleanField(default=False, verbose_name="متاح لفرص عمل")),
                ("offers_supervision", models.BooleanField(default=False, verbose_name="أقدّم إشرافاً مهنياً")),
                ("founder_no", models.PositiveIntegerField(blank=True, null=True, unique=True, verbose_name="رقم العضو المؤسس")),
                ("is_featured", models.BooleanField(default=False, verbose_name="ملف مميز")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("user", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="pro", to=settings.AUTH_USER_MODEL)),
            ],
            options={"verbose_name": "ملف مهني", "verbose_name_plural": "الملفات المهنية"},
        ),
        migrations.CreateModel(
            name="Credential",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("kind", models.CharField(choices=[("cert", "شهادة مهنية"), ("license", "ترخيص مزاولة"), ("degree", "مؤهل علمي"), ("course", "دورة تدريبية")], default="cert", max_length=8, verbose_name="النوع")),
                ("title", models.CharField(help_text="مثل: BCBA، RBT، بكالوريوس تربية خاصة", max_length=200, verbose_name="اسم الشهادة")),
                ("issuer", models.CharField(blank=True, max_length=200, verbose_name="الجهة المانحة")),
                ("year", models.PositiveSmallIntegerField(blank=True, null=True, verbose_name="سنة الحصول")),
                ("number", models.CharField(blank=True, max_length=100, verbose_name="رقم الشهادة")),
                ("verify_url", models.URLField(blank=True, help_text="رابط سجل الجهة المانحة أو صفحة الشهادة، يسرّع التوثيق.", verbose_name="رابط التحقق")),
                ("status", models.CharField(choices=[("pending", "قيد المراجعة"), ("verified", "موثّقة"), ("rejected", "لم تُوثَّق")], default="pending", max_length=9, verbose_name="الحالة")),
                ("review_note", models.CharField(blank=True, max_length=300, verbose_name="ملاحظة المراجعة")),
                ("reviewed_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("profile", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="credentials", to="core.proprofile")),
                ("reviewed_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={"verbose_name": "شهادة مهنية", "verbose_name_plural": "الشهادات المهنية", "ordering": ["-year", "-id"]},
        ),
    ]
