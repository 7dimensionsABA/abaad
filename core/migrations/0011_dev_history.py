import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

YESNO = [("", "غير معروف"), ("yes", "نعم"), ("no", "لا")]
TESTS = [("", "لم يُجرَ / غير معروف"), ("normal", "طبيعي"), ("concern", "يوجد ضعف/ملاحظة")]


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0010_family_training"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="DevelopmentalHistory",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("gestation_weeks", models.PositiveSmallIntegerField(blank=True, null=True, verbose_name="مدة الحمل (أسابيع)")),
                ("birth_type", models.CharField(blank=True, choices=[("", "—"), ("natural", "طبيعية"), ("cesarean", "قيصرية"), ("assisted", "متعسرة/مساعدة")], max_length=20, verbose_name="نوع الولادة")),
                ("birth_weight_kg", models.DecimalField(blank=True, decimal_places=2, max_digits=3, null=True, verbose_name="وزن الولادة (كغ)")),
                ("nicu", models.CharField(blank=True, choices=YESNO, max_length=3, verbose_name="دخول العناية المركزة لحديثي الولادة")),
                ("pregnancy_notes", models.TextField(blank=True, verbose_name="مضاعفات الحمل أو الولادة")),
                ("m_sat", models.PositiveSmallIntegerField(blank=True, null=True, verbose_name="جلس دون مساندة (شهر)")),
                ("m_walked", models.PositiveSmallIntegerField(blank=True, null=True, verbose_name="مشى وحده (شهر)")),
                ("m_pointed", models.PositiveSmallIntegerField(blank=True, null=True, verbose_name="أشار ليطلب أو يُري (شهر)")),
                ("m_first_word", models.PositiveSmallIntegerField(blank=True, null=True, verbose_name="أول كلمة ذات معنى (شهر)")),
                ("m_two_words", models.PositiveSmallIntegerField(blank=True, null=True, verbose_name="جملة من كلمتين (شهر)")),
                ("m_toilet", models.PositiveSmallIntegerField(blank=True, null=True, verbose_name="استخدام الحمام نهاراً (شهر)")),
                ("regression", models.CharField(blank=True, choices=YESNO, max_length=3, verbose_name="فقد مهارات اكتسبها سابقاً (تراجع)")),
                ("regression_notes", models.TextField(blank=True, verbose_name="تفاصيل التراجع (العمر والمهارات)")),
                ("first_concern_months", models.PositiveSmallIntegerField(blank=True, null=True, verbose_name="عمر ملاحظة القلق لأول مرة (شهر)")),
                ("first_concern_by", models.CharField(blank=True, max_length=100, verbose_name="من لاحظ القلق")),
                ("hearing_test", models.CharField(blank=True, choices=TESTS, max_length=10, verbose_name="نتيجة فحص السمع")),
                ("hearing_test_date", models.DateField(blank=True, null=True, verbose_name="تاريخ فحص السمع")),
                ("vision_test", models.CharField(blank=True, choices=TESTS, max_length=10, verbose_name="نتيجة فحص النظر")),
                ("vision_test_date", models.DateField(blank=True, null=True, verbose_name="تاريخ فحص النظر")),
                ("seizures", models.CharField(blank=True, choices=YESNO, max_length=3, verbose_name="نوبات تشنج")),
                ("sleep_notes", models.TextField(blank=True, verbose_name="النوم")),
                ("feeding_notes", models.TextField(blank=True, verbose_name="الأكل والتغذية والجهاز الهضمي")),
                ("medical_notes", models.TextField(blank=True, verbose_name="حالات صحية وأدوية حالية")),
                ("home_languages", models.CharField(blank=True, max_length=100, verbose_name="لغات البيت")),
                ("family_history", models.TextField(blank=True, verbose_name="تاريخ عائلي لاضطرابات نمائية")),
                ("notes", models.TextField(blank=True, verbose_name="ملاحظات أخرى")),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("child", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="dev_history", to="core.child")),
                ("updated_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.CreateModel(
            name="Diagnosis",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(choices=[("asd", "اضطراب طيف التوحد"), ("adhd", "اضطراب فرط الحركة وتشتت الانتباه"), ("gdd", "تأخر نمائي شامل"), ("id", "إعاقة ذهنية"), ("language", "اضطراب لغة/نطق"), ("down", "متلازمة داون"), ("cp", "شلل دماغي"), ("hearing", "ضعف سمع"), ("other", "أخرى")], max_length=10, verbose_name="التشخيص")),
                ("other_name", models.CharField(blank=True, max_length=150, verbose_name="التشخيص (إن كان «أخرى»)")),
                ("date", models.DateField(blank=True, null=True, verbose_name="تاريخ التشخيص")),
                ("level", models.CharField(blank=True, help_text="مثال: المستوى 2 حسب DSM-5", max_length=60, verbose_name="المستوى/الشدة")),
                ("diagnosed_by", models.CharField(blank=True, help_text="طبيب أطفال نمائي، طبيب نفسي، أخصائي نفسي، طبيب أعصاب…", max_length=120, verbose_name="المشخِّص (التخصص)")),
                ("facility", models.CharField(blank=True, max_length=150, verbose_name="الجهة")),
                ("tools", models.CharField(blank=True, help_text="مثال: ADOS-2، ADI-R، CARS-2، معايير DSM-5", max_length=150, verbose_name="أدوات التشخيص")),
                ("notes", models.TextField(blank=True, verbose_name="ملاحظات")),
                ("child", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="diagnoses", to="core.child")),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["date", "id"]},
        ),
        migrations.CreateModel(
            name="ServiceRecord",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("kind", models.CharField(choices=[("aba", "تحليل السلوك التطبيقي (ABA)"), ("speech", "علاج النطق واللغة"), ("ot", "العلاج الوظيفي"), ("pt", "العلاج الطبيعي"), ("early", "تدخل مبكر"), ("special_ed", "تعليم خاص / مركز"), ("inclusion", "دمج في مدرسة عامة"), ("school", "مدرسة / روضة"), ("psych", "خدمات نفسية / إرشاد أسري"), ("feeding", "علاج تغذية / أكل"), ("other", "أخرى")], max_length=12, verbose_name="نوع الخدمة")),
                ("provider", models.CharField(blank=True, max_length=150, verbose_name="الجهة المقدّمة")),
                ("setting", models.CharField(blank=True, choices=[("center", "مركز"), ("home", "المنزل"), ("school", "مدرسة"), ("hospital", "مستشفى/عيادة"), ("online", "عن بعد")], max_length=10, verbose_name="مكان التقديم")),
                ("start_date", models.DateField(blank=True, null=True, verbose_name="تاريخ البدء")),
                ("end_date", models.DateField(blank=True, help_text="فارغ = الخدمة مستمرة حالياً", null=True, verbose_name="تاريخ الانتهاء")),
                ("hours_per_week", models.DecimalField(blank=True, decimal_places=1, max_digits=4, null=True, verbose_name="ساعات أسبوعياً")),
                ("end_reason", models.CharField(blank=True, max_length=150, verbose_name="سبب التوقف")),
                ("outcome", models.TextField(blank=True, verbose_name="النتائج والملاحظات")),
                ("child", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="services", to="core.child")),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-start_date", "-id"]},
        ),
    ]
