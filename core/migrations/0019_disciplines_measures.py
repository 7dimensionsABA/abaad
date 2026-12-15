from django.db import migrations, models

GOAL_KINDS = [("dtt", "محاولات منفصلة (نسبة الدقة)"), ("ta", "تحليل مهمة"), ("assist", "مستوى المساعدة"),
              ("num", "قياس رقمي (زمن، مسافة، تكرار، درجات)")]
DISCIPLINES = [("aba", "تحليل السلوك التطبيقي"), ("slp", "التخاطب والنطق"), ("ot", "العلاج الوظيفي"), ("pt", "العلاج الطبيعي"),
               ("edu", "التربية الخاصة")]
UNITS = [("sec", "ثانية"), ("min", "دقيقة"), ("m", "متر"), ("cm", "سم"), ("rep", "تكرار"), ("deg", "درجة"), ("count", "مرة"),
         ("pts", "نقطة")]
DIRECTIONS = [("up", "الأعلى أفضل"), ("down", "الأقل أفضل")]
SPEECH_LEVELS = [("sound", "صوت منفرد"), ("syllable", "مقطع"), ("word", "كلمة"), ("phrase", "عبارة"), ("sentence", "جملة"),
                 ("reading", "قراءة"), ("conv", "حديث تلقائي")]


class Migration(migrations.Migration):
    """تخصصات الخدمات المساندة، طرق قياس جديدة، والأهداف الفرعية المستقلة."""

    dependencies = [("core", "0018_staff_invite")]

    operations = [
        migrations.AddField("user", "discipline", models.CharField("التخصص", max_length=5, choices=DISCIPLINES, blank=True,
                            help_text="يحدد التخصص الافتراضي لأهدافه وبنك المهارات الذي يظهر له أولاً")),
        migrations.AddField("skilldomain", "discipline", models.CharField("التخصص", max_length=5, choices=DISCIPLINES, default="aba")),
        migrations.AddField("skill", "kind", models.CharField("طريقة القياس المقترحة", max_length=6, choices=GOAL_KINDS, blank=True)),
        migrations.AddField("skill", "unit", models.CharField("الوحدة", max_length=6, choices=UNITS, blank=True)),
        migrations.AddField("skill", "direction", models.CharField("الاتجاه", max_length=4, choices=DIRECTIONS, blank=True)),
        migrations.AddField("skill", "targets_hint", models.TextField("أهداف فرعية مقترحة", blank=True,
                            help_text="كل هدف فرعي في سطر، مثل العناصر التي يسميها الطفل")),
        migrations.AlterField("goal", "kind", models.CharField("نوع الهدف", max_length=6, choices=GOAL_KINDS, default="dtt")),
        migrations.AddField("goal", "discipline", models.CharField("التخصص", max_length=5, choices=DISCIPLINES, default="aba")),
        migrations.AddField("goal", "unit", models.CharField("الوحدة", max_length=6, choices=UNITS, blank=True)),
        migrations.AddField("goal", "direction", models.CharField("الاتجاه", max_length=4, choices=DIRECTIONS, default="up")),
        migrations.AddField("goal", "target_value", models.FloatField("القيمة المستهدفة", null=True, blank=True, help_text="للقياس الرقمي")),
        migrations.AddField("goal", "assist_target", models.PositiveSmallIntegerField("المستوى المستهدف", default=5,
                            help_text="لمستوى المساعدة: 5 = مستقل")),
        migrations.AddField("goal", "speech_level", models.CharField("مستوى التدريب (التخاطب)", max_length=10, choices=SPEECH_LEVELS, blank=True)),
        migrations.AddField("target", "status", models.CharField("الحالة", max_length=10, choices=[("active", "قيد التدريب"), ("mastered", "متقن")], default="active")),
        migrations.AddField("target", "mastered_at", models.DateField(null=True, blank=True)),
        migrations.AlterField("trialrecord", "sequence", models.CharField(max_length=500, blank=True,
                              help_text="تسلسل المحاولات مثل + - P+ P- أو مستويات المساعدة A5 A3 أو القيم")),
        migrations.AddField("trialrecord", "value", models.FloatField("القيمة", null=True, blank=True, help_text="للقياس الرقمي: أفضل قيمة في الجلسة")),
        migrations.AddField("trialrecord", "level", models.CharField("مستوى التدريب", max_length=10, choices=SPEECH_LEVELS, blank=True)),
    ]
