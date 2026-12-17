"""مصطلحات الملف المهني والبحث المتقدم في الشبكة المهنية (ثابتة، والمخزّن رموزها)."""

DEGREES = [("highschool", "ثانوي"), ("diploma", "دبلوم"), ("bachelor", "بكالوريوس"), ("master", "ماجستير"), ("doctorate", "دكتوراه")]
MAJORS = [("special_ed", "التربية الخاصة"), ("aba", "تحليل السلوك التطبيقي"), ("psych", "علم النفس"),
          ("slp", "النطق واللغة"), ("ot", "العلاج الوظيفي"), ("pt", "العلاج الطبيعي"), ("social", "الخدمة الاجتماعية"),
          ("peds", "طب الأطفال"), ("other", "تخصص آخر")]
SCOPES = [("practice", "الممارسة العملية"), ("training", "التدريب المهني"), ("management", "الإدارة والقيادة"),
          ("academic", "العمل الأكاديمي"), ("research", "البحث العلمي")]
INTERESTS = [("early", "التدخل المبكر"), ("aba", "تحليل السلوك التطبيقي"), ("esdm", "نموذج دنفر للتدخل المبكر"),
             ("pecs", "نظام التواصل بتبادل الصور (PECS)"), ("sensory", "التكامل الحسي"), ("inclusion", "الدمج"),
             ("vocational", "التأهيل المهني"), ("rti", "الاستجابة للتدخل"), ("pbs", "دعم السلوك الإيجابي"),
             ("family", "الإرشاد الأسري"), ("training", "التدريب والتطوير"), ("awareness", "التوعية المجتمعية")]
POPULATIONS = [("autism", "اضطراب طيف التوحد"), ("adhd", "فرط الحركة وتشتت الانتباه"), ("id", "الإعاقة الذهنية"),
               ("down", "متلازمة داون"), ("ld", "صعوبات التعلم"), ("language", "اضطرابات اللغة والكلام"),
               ("ebd", "الاضطرابات السلوكية والانفعالية"), ("hearing", "الإعاقة السمعية"), ("visual", "الإعاقة البصرية"),
               ("physical", "الإعاقة الحركية"), ("multiple", "الإعاقات المتعددة")]

LABELS = {k: dict(v) for k, v in {"degrees": DEGREES, "majors": MAJORS, "scopes": SCOPES, "interests": INTERESTS,
                                    "populations": POPULATIONS}.items()}


def labels(kind, codes):
    d = LABELS[kind]
    return [d[c] for c in (codes or []) if c in d]
