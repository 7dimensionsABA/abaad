import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

U = settings.AUTH_USER_MODEL
CASCADE = django.db.models.deletion.CASCADE
SET_NULL = django.db.models.deletion.SET_NULL


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0048_pro_fields_tiers"),
    ]

    operations = [
        migrations.CreateModel(
            name="Organization",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=200, verbose_name="اسم الجهة")),
                ("slug", models.SlugField(max_length=40, unique=True)),
                ("kind", models.CharField(choices=[("center", "مركز تأهيل"), ("school", "مدرسة"), ("charity", "جمعية خيرية"), ("science", "جمعية علمية"), ("training", "مركز تدريب مهني"), ("hospital", "مستشفى أو عيادة"), ("platform", "منصة"), ("other", "أخرى")], default="center", max_length=10, verbose_name="نوع الجهة")),
                ("sector", models.CharField(choices=[("private", "خاص"), ("government", "حكومي"), ("nonprofit", "غير ربحي")], default="private", max_length=10, verbose_name="القطاع")),
                ("populations", models.JSONField(blank=True, default=list, verbose_name="الفئات المستهدفة")),
                ("country", models.CharField(default="SA", max_length=2, verbose_name="الدولة")),
                ("city", models.CharField(blank=True, max_length=100, verbose_name="المدينة")),
                ("address", models.CharField(blank=True, max_length=300, verbose_name="العنوان")),
                ("phone", models.CharField(blank=True, max_length=40, verbose_name="رقم التواصل")),
                ("email", models.EmailField(blank=True, max_length=254, verbose_name="البريد الإلكتروني")),
                ("website", models.URLField(blank=True, verbose_name="الموقع الإلكتروني")),
                ("founded", models.PositiveSmallIntegerField(blank=True, null=True, verbose_name="سنة التأسيس")),
                ("size", models.CharField(blank=True, choices=[("1-10", "1–10"), ("11-50", "11–50"), ("51-200", "51–200"), ("200+", "أكثر من 200")], max_length=8, verbose_name="حجم الجهة (عدد الموظفين)")),
                ("about", models.TextField(blank=True, max_length=2000, verbose_name="نبذة عن الجهة")),
                ("status", models.CharField(choices=[("pending", "قيد المراجعة"), ("approved", "معتمدة"), ("rejected", "مرفوضة")], default="pending", max_length=9, verbose_name="الحالة")),
                ("review_note", models.CharField(blank=True, max_length=300, verbose_name="ملاحظة المراجعة")),
                ("reviewed_at", models.DateTimeField(blank=True, null=True)),
                ("is_featured", models.BooleanField(default=False, verbose_name="صفحة مميزة")),
                ("premium_until", models.DateField(blank=True, null=True, verbose_name="المميزة حتى")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("owner", models.ForeignKey(on_delete=CASCADE, related_name="owned_orgs", to=U)),
                ("reviewed_by", models.ForeignKey(blank=True, null=True, on_delete=SET_NULL, related_name="+", to=U)),
            ],
            options={"verbose_name": "جهة", "verbose_name_plural": "الجهات", "ordering": ["-is_featured", "name"]},
        ),
        migrations.CreateModel(
            name="OrgDocument",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("title", models.CharField(max_length=150, verbose_name="اسم الوثيقة")),
                ("filename", models.CharField(max_length=200)),
                ("mime", models.CharField(max_length=60)),
                ("size", models.PositiveIntegerField(default=0)),
                ("data", models.BinaryField()),
                ("uploaded_at", models.DateTimeField(auto_now_add=True)),
                ("org", models.ForeignKey(on_delete=CASCADE, related_name="documents", to="core.organization")),
            ],
        ),
        migrations.CreateModel(
            name="OrgMember",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("title", models.CharField(blank=True, max_length=120, verbose_name="المسمى في الجهة")),
                ("status", models.CharField(choices=[("requested", "طلب انضمام"), ("approved", "عضو في الفريق")], default="requested", max_length=10)),
                ("is_admin", models.BooleanField(default=False, verbose_name="يدير الصفحة")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("org", models.ForeignKey(on_delete=CASCADE, related_name="members", to="core.organization")),
                ("user", models.ForeignKey(on_delete=CASCADE, related_name="org_memberships", to=U)),
            ],
            options={"unique_together": {("org", "user")}},
        ),
        migrations.CreateModel(
            name="Job",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("title", models.CharField(max_length=150, verbose_name="المسمى الوظيفي")),
                ("discipline", models.CharField(choices=[("aba", "تحليل السلوك التطبيقي"), ("slp", "التخاطب والنطق"), ("ot", "العلاج الوظيفي"), ("pt", "العلاج الطبيعي"), ("edu", "التربية الخاصة")], default="aba", max_length=5, verbose_name="التخصص")),
                ("employment", models.CharField(choices=[("full", "دوام كامل"), ("part", "دوام جزئي"), ("contract", "عقد مؤقت"), ("remote", "عن بُعد"), ("training", "تدريب ميداني")], default="full", max_length=10, verbose_name="نوع الوظيفة")),
                ("country", models.CharField(default="SA", max_length=2, verbose_name="الدولة")),
                ("city", models.CharField(blank=True, max_length=100, verbose_name="المدينة")),
                ("aba_required", models.CharField(blank=True, choices=[("BCBA-D", "BCBA-D · محلل سلوك معتمد بدرجة الدكتوراه (BACB)"), ("BCBA", "BCBA · محلل سلوك معتمد (BACB)"), ("BCaBA", "BCaBA · مساعد محلل سلوك معتمد (BACB)"), ("RBT", "RBT · فني سلوك مسجّل (BACB)"), ("QBA", "QBA · محلل سلوك مؤهل (QABA)"), ("QASP-S", "QASP-S · ممارس مؤهل لخدمات التوحد - مشرف (QABA)"), ("ABAT", "ABAT · فني تحليل سلوك تطبيقي (QABA)"), ("IBA", "IBA · محلل سلوك دولي (IBAO)"), ("IBT", "IBT · فني سلوك دولي (IBAO)"), ("LOCAL", "تصنيف أو ترخيص محلي في تحليل السلوك")], max_length=8, verbose_name="اعتماد تحليل السلوك المطلوب")),
                ("description", models.TextField(max_length=4000, verbose_name="الوصف والمهام")),
                ("requirements", models.TextField(blank=True, max_length=3000, verbose_name="المتطلبات")),
                ("is_open", models.BooleanField(default=True, verbose_name="مفتوحة للتقديم")),
                ("expires_on", models.DateField(blank=True, null=True, verbose_name="آخر موعد للتقديم")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("created_by", models.ForeignKey(null=True, on_delete=SET_NULL, related_name="+", to=U)),
                ("org", models.ForeignKey(on_delete=CASCADE, related_name="jobs", to="core.organization")),
            ],
            options={"verbose_name": "وظيفة", "verbose_name_plural": "الوظائف", "ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="JobApplication",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("note", models.TextField(blank=True, max_length=1500, verbose_name="رسالة للجهة")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("job", models.ForeignKey(on_delete=CASCADE, related_name="applications", to="core.job")),
                ("user", models.ForeignKey(on_delete=CASCADE, related_name="job_applications", to=U)),
            ],
            options={"ordering": ["-created_at"], "unique_together": {("job", "user")}},
        ),
        migrations.CreateModel(
            name="Event",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("title", models.CharField(max_length=200, verbose_name="عنوان الفعالية")),
                ("kind", models.CharField(choices=[("lecture", "محاضرة"), ("workshop", "ورشة عمل"), ("webinar", "لقاء عن بُعد"), ("course", "دورة"), ("conference", "مؤتمر أو ملتقى"), ("activity", "فعالية مجتمعية")], default="lecture", max_length=10, verbose_name="النوع")),
                ("starts_at", models.DateTimeField(verbose_name="الموعد")),
                ("online", models.BooleanField(default=False, verbose_name="عن بُعد")),
                ("country", models.CharField(default="SA", max_length=2, verbose_name="الدولة")),
                ("city", models.CharField(blank=True, max_length=100, verbose_name="المدينة")),
                ("location", models.CharField(blank=True, max_length=300, verbose_name="المكان")),
                ("link", models.URLField(blank=True, verbose_name="رابط التسجيل أو البث")),
                ("description", models.TextField(blank=True, max_length=3000, verbose_name="التفاصيل")),
                ("is_free", models.BooleanField(default=True, verbose_name="مجانية")),
                ("cancelled", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("org", models.ForeignKey(blank=True, null=True, on_delete=CASCADE, related_name="events", to="core.organization")),
                ("organizer", models.ForeignKey(on_delete=CASCADE, related_name="organized_events", to=U)),
            ],
            options={"verbose_name": "فعالية", "verbose_name_plural": "الفعاليات", "ordering": ["starts_at"]},
        ),
    ]
