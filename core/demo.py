"""البيانات التجريبية في تجربة المحترف: خمسة أطفال وخمسة موظفين بأسماء واضحة «(مستفيد تجريبي)» و«(موظف تجريبي)»،
مع أهداف بتواريخ مختلفة وجلسات تكفي لرؤية الرسوم البيانية، وخطط خفض سلوك، وتدريبات للأسرة، وتقارير جاهزة،
وأدوات الإشراف وإدارة الأداء (OBM).

- الأطفال والموظفون التجريبيون لا يُحسبون في حدود الباقة، والموظف التجريبي لا يستطيع الدخول.
- تُنشأ تلقائياً عند التسجيل في تجربة المحترف، ويضيفها أو يحذفها مدير المركز من لوحة التحكم.
- كل شيء يُحذف بحذف الأطفال والموظفين التجريبيين (الحذف المتسلسل).
"""
import random
from datetime import datetime, time, timedelta

from django.db import transaction
from django.utils import timezone

from . import obm
from . import services as S

CHILD_TAG = "(مستفيد تجريبي)"
STAFF_TAG = "(موظف تجريبي)"
DEMO_MODULES = ("تطبيق المحاولات المنفصلة (DTT) — تجريبي", "التلقين وإخفاؤه — تجريبي")

STAFF = [  # المفتاح، الاسم، الدور، التخصص
    ("majed", "ماجد", "supervisor", "aba"),
    ("najat", "نجاة", "supervisor", "aba"),
    ("miteb", "متعب", "therapist", "aba"),
    ("abdulrahman", "عبدالرحمن", "therapist", "slp"),
    ("fatima", "فاطمة", "therapist", "ot"),
]

# شكل منحنى كل هدف: rise يتحسن، mastered أُتقن ونُقل للمحافظة، flat راكد، new بدأ حديثاً (خط أساس فقط)
CHILDREN = [
    {"name": "خالد", "gender": "m", "age": 5, "diagnosis": "اضطراب طيف التوحد", "start": 120, "therapists": ["miteb", "abdulrahman"],
     "sup": "majed", "guardian": "والد خالد",
     "goals": [
         {"title": "أن يطلب خالد الأشياء المرغوبة بكلمة واحدة بدقة 80% في 3 جلسات متتالية", "shape": "mastered", "from": 118,
          "targets": ["ماء", "لعبة", "بسكويت"]},
         {"title": "أن يسمّي خالد 15 صورة لأشياء مألوفة بدقة 80%", "shape": "rise", "from": 90, "targets": ["حيوانات", "فواكه", "أدوات المنزل"]},
         {"title": "أن يستجيب خالد لاسمه بالالتفات خلال 3 ثوانٍ", "shape": "rise", "from": 60},
         {"title": "أن ينطق خالد المقاطع (با، ما، دا) بوضوح", "shape": "flat", "from": 75, "discipline": "slp", "speech_level": "syllable"},
         {"title": "أن يقلّد خالد حركات اللعب بالأدوات (5 حركات)", "shape": "new", "from": 9},
     ],
     "behavior": {"name": "نوبة غضب", "measure": "freq", "base": 7, "fn": "tan", "days": 42, "start": 21, "approved": True,
                  "definition": "صراخ وبكاء مع رمي الأدوات أو الاستلقاء على الأرض لمدة تزيد عن 5 ثوانٍ.",
                  "goal": "خفض نوبات الغضب إلى مرة واحدة أو أقل يومياً لمدة أسبوعين متتاليين.", "goal_value": 1,
                  "replacement": "- تعليم طلب استراحة ببطاقة «استراحة» وتعزيزه فوراً"},
     "family": [("طلب الماء بكلمة «ماء» قبل إعطائه الكوب", "انتظر 3 ثوانٍ وأنت تمسك الكوب، فإن قال «ماء» أعطه فوراً مع المديح."),
                ("الالتفات عند مناداته باسمه", "ناده مرة واحدة من مسافة قريبة، وعزّز الالتفات بلعبته المفضلة.")]},
    {"name": "أحمد", "gender": "m", "age": 7, "diagnosis": "اضطراب فرط الحركة وتشتت الانتباه", "start": 95, "therapists": ["miteb"],
     "sup": "majed", "guardian": "والدة أحمد",
     "goals": [
         {"title": "أن يجلس أحمد على المقعد لأداء مهمة مكتبية دون مغادرة", "shape": "num_up", "from": 92, "unit": "min", "target_value": 10},
         {"title": "أن يتبع أحمد تعليمات من خطوتين بدقة 80%", "shape": "rise", "from": 80},
         {"title": "أن يرفع أحمد يده وينتظر دوره قبل الكلام في النشاط الجماعي", "shape": "mastered", "from": 70},
         {"title": "أن ينهي أحمد ورقة عمل من 5 مسائل بشكل مستقل", "shape": "assist", "from": 45},
     ],
     "behavior": {"name": "الهروب من المهمة", "measure": "freq", "base": 9, "fn": "esc", "days": 35, "start": 14, "approved": False,
                  "definition": "مغادرة مكان المهمة أو دفع الأدوات بعيداً خلال 10 ثوانٍ من تقديمها.",
                  "goal": "خفض الهروب من المهمة إلى مرتين أو أقل في الجلسة.", "goal_value": 2,
                  "replacement": "- تعليم طلب المساعدة أو استراحة قصيرة بعبارة «ساعدني» أو بطاقة"},
     "family": [("الجلوس لإكمال الواجب 10 دقائق", "استخدم مؤقتاً مرئياً وامنحه نجمة عند انتهاء الوقت دون مغادرة.")]},
    {"name": "نادر", "gender": "m", "age": 4, "diagnosis": "تأخر نمائي شامل", "start": 70, "therapists": ["fatima", "abdulrahman"],
     "sup": "najat", "guardian": "والد نادر",
     "goals": [
         {"title": "أن يلبس نادر قميصه بشكل مستقل", "shape": "assist", "from": 68, "discipline": "ot"},
         {"title": "أن يمسك نادر القلم بقبضة ثلاثية ويرسم خطاً مستقيماً", "shape": "rise", "from": 55, "discipline": "ot"},
         {"title": "أن يشير نادر إلى 10 أجزاء من جسمه عند السؤال", "shape": "rise", "from": 40, "targets": ["الرأس والوجه", "الأطراف"]},
         {"title": "أن يقول نادر عبارة من كلمتين للطلب", "shape": "new", "from": 7, "discipline": "slp", "speech_level": "phrase"},
     ],
     "behavior": {"name": "إيذاء الذات (عض اليد)", "measure": "freq", "base": 6, "fn": "sen", "days": 40, "start": 18, "approved": True,
                  "definition": "وضع اليد في الفم مع إطباق الأسنان عليها بقوة تترك أثراً أو احمراراً.",
                  "goal": "خفض عض اليد إلى مرة واحدة أو أقل يومياً.", "goal_value": 1, "severity": True,
                  "replacement": "- تعليم طلب الأداة الحسية (العضاضة) بالإشارة",
                  "crisis": "- عند العض بقوة: إبعاد اليد بلطف وتقديم العضاضة، ثم إبلاغ المشرف وتوثيق الشدة"},
     "family": [("لبس القميص بمساعدة متناقصة", "ابدأ بمساعدته في إدخال الرأس، واتركه يكمل إدخال اليدين بنفسه.")]},
    {"name": "نورة", "gender": "f", "age": 6, "diagnosis": "اضطراب طيف التوحد", "start": 100, "therapists": ["abdulrahman", "miteb"],
     "sup": "najat", "guardian": "والدة نورة",
     "goals": [
         {"title": "أن تجيب نورة عن أسئلة «ماذا/من/أين» بدقة 80%", "shape": "rise", "from": 98, "discipline": "slp",
          "targets": ["ماذا", "من", "أين"]},
         {"title": "أن تبادر نورة بالتحية عند دخول الجلسة", "shape": "mastered", "from": 85},
         {"title": "أن تتبادل نورة الأدوار في لعبة لمدة 5 دقائق", "shape": "flat", "from": 65},
         {"title": "أن تصف نورة صورة بجملة من 4 كلمات", "shape": "rise", "from": 35, "discipline": "slp", "speech_level": "sentence"},
     ],
     "behavior": {"name": "الصراخ", "measure": "int", "base": 55, "fn": "att", "days": 30, "start": 12, "approved": True,
                  "definition": "رفع الصوت بأصوات غير كلامية أعلى من مستوى الحديث في الغرفة لمدة ثانيتين أو أكثر.",
                  "goal": "خفض نسبة الفواصل التي يحدث فيها الصراخ إلى 10% أو أقل.", "goal_value": 10,
                  "replacement": "- تعليم عبارة «أبغى هدوء» أو استخدام سماعات عازلة"},
     "family": [("التحية عند دخول البيت أو استقبال الضيوف", "ذكّرها قبل فتح الباب بجملة «نقول السلام عليكم»، ثم امدحها عند المبادرة."),
                ("الإجابة عن سؤال «ماذا تريدين؟» بجملة", "اعرض خيارين واطلب جملة قصيرة قبل إعطائها ما تريد.")]},
    {"name": "عيسى", "gender": "m", "age": 8, "diagnosis": "اضطراب طيف التوحد", "start": 60, "therapists": ["fatima"],
     "sup": "majed", "guardian": "والد عيسى",
     "goals": [
         {"title": "أن يقلل عيسى زمن تنظيف أسنانه إلى دقيقتين بخطوات صحيحة", "shape": "num_down", "from": 58, "unit": "sec", "target_value": 120,
          "discipline": "ot"},
         {"title": "أن يكتب عيسى اسمه الأول دون نموذج", "shape": "rise", "from": 50, "discipline": "ot"},
         {"title": "أن يطلب عيسى اللعب مع زميل بعبارة مناسبة", "shape": "rise", "from": 30},
         {"title": "أن ينتقل عيسى بين الأنشطة باستخدام الجدول المصور دون اعتراض", "shape": "new", "from": 10},
     ],
     "behavior": {"name": "رمي الأدوات", "measure": "freq", "base": 5, "fn": "esc", "days": 28, "start": 10, "approved": False,
                  "definition": "رمي أي أداة لمسافة تزيد عن نصف متر خارج سطح الطاولة.",
                  "goal": "خفض رمي الأدوات إلى مرة واحدة أو أقل في الجلسة.", "goal_value": 1,
                  "replacement": "- تعليم وضع الأداة في سلة «انتهيت» عند الرغبة في إنهاء النشاط"},
     "family": [("استخدام الجدول المصور صباحاً", "راجعا الجدول معاً قبل الخروج، وانزع صورة كل نشاط عند انتهائه.")]},
]


def has_demo(center):
    from .models import Child
    return center is not None and Child.objects.filter(center=center, is_demo=True).exists()


def _when(days_ago, hour=10, minute=0):
    d = timezone.localdate() - timedelta(days=days_ago)
    return timezone.make_aware(datetime.combine(d, time(hour, minute)))


def _clip(v, lo=0, hi=100):
    return max(lo, min(hi, v))


def _curve(shape, i, n, rnd):
    """النسبة المتوقعة للمحاولة رقم i من n حسب شكل الهدف."""
    f = i / max(1, n - 1)
    noise = rnd.randint(-6, 6)
    if i < 3:  # خط الأساس
        return _clip(15 + rnd.randint(0, 15))
    if shape == "mastered":
        return _clip(30 + 70 * min(1, f * 1.6) + noise, 0, 100)
    if shape == "rise":
        return _clip(25 + 57 * f * f + noise // 2, 0, 88)
    if shape == "flat":
        return _clip(38 + rnd.randint(-7, 7))
    return _clip(20 + noise)


def _dtt(pct, phase, rnd):
    n = 10
    cor = round(pct * n / 100)
    pc = min(n - cor, rnd.choice([1, 2, 2, 3])) if phase != "baseline" else 0
    inc = n - cor - pc
    seq = ["+"] * cor + ["P+"] * pc + ["-"] * inc
    rnd.shuffle(seq)
    return {"correct": cor, "prompted_correct": pc, "incorrect": inc, "sequence": " ".join(seq)}


def _assist(f, phase, rnd, target=5):
    base = 1 if phase == "baseline" else 1 + 4 * f
    lv = [int(_clip(round(base + rnd.uniform(-1, 1)), 0, 5)) for _ in range(5)]
    return {"correct": sum(1 for x in lv if x >= target), "incorrect": sum(1 for x in lv if x == 0),
            "prompted_correct": sum(1 for x in lv if 0 < x < target), "sequence": " ".join("A%d" % x for x in lv)}


def _num(goal, f, phase, rnd, shape):
    if shape == "num_up":  # دقائق الجلوس: من 2 إلى 11
        v = 2 + (0 if phase == "baseline" else 9 * f) + rnd.uniform(-0.8, 0.8)
    else:  # ثوانٍ: من 300 إلى 110
        v = 300 - (0 if phase == "baseline" else 190 * f) + rnd.uniform(-15, 15)
    v = round(max(0.5, v), 1)
    t = goal.target_value
    ok = (v >= t) if goal.direction == "up" else (v <= t)
    return {"value": v, "correct": int(ok), "incorrect": int(not ok), "sequence": "#%g" % v}


@transaction.atomic
def seed(center, by=None):
    """ينشئ البيانات التجريبية في المركز مرة واحدة. يعيد False إن كانت موجودة."""
    from .models import (IEP, Assessment, AssessmentItem, BehaviorPlan, BehaviorRecord, Child, ChildNote,
                         CompetencyAssessment, FamilyEngagement, FamilyGoal, FamilyPractice, FidelityCheck, Goal, GoalProbe,
                         IntegrityCheck, IOARecord, MonthlyReport, PerformanceFeedback, PlanEvent, Recognition, Session,
                         SessionNote, Skill, SupervisionLog, Target, TrainingAssignment, TrainingAttempt, TrainingModule,
                         TrialRecord, User)
    if has_demo(center):
        return False
    rnd = random.Random(center.pk or 7)
    today = timezone.localdate()

    # ---------------------------------------------------------------- الموظفون
    staff = {}
    for key, name, role, disc in STAFF:
        uname = f"demo{center.pk}_{key}"
        u = User.objects.filter(username=uname).first() or User(username=uname)
        u.center, u.role, u.discipline, u.is_demo, u.is_active = center, role, disc, True, True
        u.display_name = f"{name} {STAFF_TAG}"
        u.approver = True if role == "supervisor" else None
        u.all_children = False
        u.set_unusable_password()
        u.save()
        staff[key] = u
    sups = [staff["majed"], staff["najat"]]
    ths = [staff["miteb"], staff["abdulrahman"], staff["fatima"]]

    skills = list(Skill.objects.filter(domain__center__isnull=True).order_by("domain__order", "order")[:30])
    month = today.replace(day=1)
    prev_month = (month - timedelta(days=1)).replace(day=1)
    ants, cons = list(S.ANTECEDENTS), list(S.CONSEQUENCES)

    for n, spec in enumerate(CHILDREN):
        th_list = [staff[k] for k in spec["therapists"]]
        sup = staff[spec["sup"]]
        child = Child.objects.create(
            center=center, name=f"{spec['name']} {CHILD_TAG}", gender=spec["gender"], diagnosis=spec["diagnosis"], is_demo=True,
            birth_date=today - timedelta(days=365 * spec["age"] + 40 * n), guardian_name=spec["guardian"],
            notes="ملف تجريبي لاستكشاف أبعاد. يمكنك حذفه مع كل البيانات التجريبية من لوحة التحكم.")
        child.therapists.add(*th_list)
        Child.objects.filter(pk=child.pk).update(created_at=_when(spec["start"] + 3))

        # التقييم الأولي
        if skills:
            a = Assessment.objects.create(child=child, assessor=th_list[0], date=today - timedelta(days=spec["start"] + 2),
                                          notes="تقييم أولي تجريبي")
            AssessmentItem.objects.bulk_create([AssessmentItem(assessment=a, skill=s, status=rnd.choice(["known", "known", "unknown", "unknown", "na"]))
                                                for s in rnd.sample(skills, min(18, len(skills)))])

        iep = IEP.objects.create(child=child, start_date=today - timedelta(days=spec["start"]),
                                 end_date=(today - timedelta(days=spec["start"]) + timedelta(days=180)) if n % 2 == 0 else None,
                                 notes="خطة تجريبية")

        # الجلسات: كل 3 أيام تقريباً منذ بداية الخطة
        sess, d = [], spec["start"] - 1
        while d >= 1:
            th = th_list[len(sess) % len(th_list)]
            st = _when(d, rnd.choice([9, 10, 11, 16, 17]))
            sess.append(Session.objects.create(child=child, therapist=th, started_at=st, ended_at=st + timedelta(minutes=50),
                                               location=rnd.choice(["center", "center", "center", "home"])))
            d -= rnd.choice([2, 3, 3, 4])

        # الأهداف وبياناتها
        goals = []
        for g in spec["goals"]:
            shape = g["shape"]
            kind = "num" if shape.startswith("num") else ("assist" if shape == "assist" else "dtt")
            goal = Goal.objects.create(
                child=child, iep=iep, title=g["title"], kind=kind, discipline=g.get("discipline", "aba"), created_by=th_list[0],
                unit=g.get("unit", ""), direction="down" if shape == "num_down" else "up", target_value=g.get("target_value"),
                speech_level=g.get("speech_level", ""), trials_planned=5 if kind == "assist" else (None if kind == "num" else 10),
                phase="baseline" if shape == "new" else "training")
            Goal.objects.filter(pk=goal.pk).update(created_at=_when(g["from"]))
            tgs = [Target.objects.create(goal=goal, title=t, order=i) for i, t in enumerate(g.get("targets", []))]
            gs = [s for s in sess if s.started_at >= _when(g["from"], 0)]
            if shape == "new":
                gs = gs[:3]
            m = len(gs)
            mastered_at = None
            for i, s in enumerate(gs):
                f = i / max(1, m - 1)
                phase = "baseline" if i < 3 else "training"
                if kind == "num":
                    vals = _num(goal, f, phase, rnd, shape)
                elif kind == "assist":
                    vals = _assist(f, phase, rnd)
                else:
                    pct = _curve(shape, i, m, rnd)
                    if shape == "mastered" and mastered_at:
                        phase = "maintenance"
                    vals = _dtt(pct, phase, rnd)
                    if shape == "mastered" and not mastered_at and i >= 5 and pct >= 85:
                        recent = [r for r in goal.trials.all().order_by("-recorded_at")[:2]]
                        if len(recent) == 2 and all(r.pct >= 80 for r in recent):
                            mastered_at = timezone.localtime(s.started_at).date()
                tgt = tgs[min(len(tgs) - 1, i * len(tgs) // max(1, m))] if tgs else None
                TrialRecord.objects.create(session=s, goal=goal, target=tgt, phase=phase, recorded_by=s.therapist,
                                           recorded_at=s.started_at + timedelta(minutes=8 + 4 * len(goals)), **vals)
            if tgs and m:
                for t in tgs[:-1]:
                    t.status, t.mastered_at = "mastered", today - timedelta(days=rnd.randint(10, 40))
                    t.save(update_fields=["status", "mastered_at"])
            if shape == "mastered":
                goal.status, goal.phase = "mastered", "maintenance"
                goal.mastered_at = mastered_at or today - timedelta(days=20)
                goal.save(update_fields=["status", "phase", "mastered_at"])
                GoalProbe.objects.create(goal=goal, kind="m2w", date=goal.mastered_at + timedelta(days=14), correct=9, total=10, pct=90,
                                         passed=True, recorded_by=th_list[0], notes="احتفظ بالمهارة بعد أسبوعين")
                GoalProbe.objects.create(goal=goal, kind="gen", dimension="person", date=goal.mastered_at + timedelta(days=7), correct=8,
                                         total=10, pct=80, passed=True, recorded_by=th_list[-1], notes="عمّم المهارة مع أخصائي آخر")
            goals.append(goal)

        # ملاحظات الجلسات (المعتمدة تدخل في مؤشر «إنهاء الملاحظة في وقتها»)
        for s in sess:
            fin = s.started_at + timedelta(hours=rnd.choice([1, 2, 3, 5, 30]))
            sn = SessionNote.objects.create(session=s, text=f"جلسة تجريبية مع {child.name}: نُفذت الأهداف المخططة وسُجلت البيانات.",
                                            status="final", created_by=s.therapist, finalized_by=s.therapist, finalized_at=fin)
            SessionNote.objects.filter(pk=sn.pk).update(created_at=s.started_at + timedelta(minutes=55))

        # اتفاق المراقبين
        dg = next((g for g in goals if g.kind == "dtt" and g.trials.exists()), None)
        for k in range(3):
            if not dg:
                break
            p = " ".join(rnd.choice("+-") for _ in range(10))
            q = " ".join(x if rnd.random() > 0.12 else ("-" if x == "+" else "+") for x in p.split())
            IOARecord.objects.create(child=child, kind="trial", goal=dg, date=today - timedelta(days=5 + 12 * k), primary_observer=th_list[0],
                                     secondary_observer=sup, primary_data=p, secondary_data=q, agreement=S.compute_ioa("trial", p, q))

        # السلوك وخطة الخفض
        b = spec["behavior"]
        fa = [k for k, v in S.ANTECEDENTS.items() if v == b["fn"]]
        fc = [k for k, v in S.CONSEQUENCES.items() if v == b["fn"]]
        for d in range(b["days"], 0, -1):
            intv = d <= b["start"]
            day = _when(d, 12)
            if b["measure"] == "int":
                prog = (b["start"] - d) / max(1, b["start"]) if intv else 0
                val = _clip(b["base"] * (1 - 0.75 * prog) + rnd.randint(-8, 8))
                BehaviorRecord.objects.create(child=child, behavior=b["name"], measure="int", value=val, observation_minutes=10,
                                              intervals_total=20, intervals_yes=round(val / 5), recorded_by=th_list[0], recorded_at=day,
                                              phase="intervention" if intv else "baseline")
            else:
                prog = (b["start"] - d) / max(1, b["start"]) if intv else 0
                val = max(0, round(b["base"] * (1 - 0.8 * prog)) + rnd.choice([-1, 0, 0, 1]))
                BehaviorRecord.objects.create(child=child, behavior=b["name"], measure="freq", value=val, observation_minutes=120,
                                              recorded_by=th_list[0], recorded_at=day, phase="intervention" if intv else "baseline",
                                              severity=rnd.randint(2, 4) if b.get("severity") else None)
            if not intv and d % 2 == 0:
                BehaviorRecord.objects.create(child=child, behavior=b["name"], measure="abc", value=1,
                                              antecedent=rnd.choice(fa + fa + ants[:1]),
                                              consequence=rnd.choice(fc + fc + cons[:1]),
                                              setting=rnd.choice(["طاولة العمل", "الانتقال بين الأنشطة", "اللعب الحر"]),
                                              recorded_by=th_list[0], recorded_at=day + timedelta(minutes=5))
        start = today - timedelta(days=b["start"])
        txt, top = S.fba_text(child.behavior_records.all())
        plan = BehaviorPlan.objects.create(
            child=child, behavior=b["name"], definition=b["definition"], measure=b["measure"], intervention_start=start,
            baseline_summary=S.baseline_summary(child, b["name"], b["measure"], start), functions=",".join(top), fba_summary=txt,
            goal_text=b["goal"], goal_value=b["goal_value"], goal_date=today + timedelta(days=45),
            antecedent_strategies="- جدول بصري وتنبيه مسبق قبل الانتقال\n- تقسيم المهمة إلى خطوات قصيرة\n- خيارات متاحة للطفل",
            replacement_behavior=b["replacement"], consequence_strategies="- عدم تعزيز السلوك المستهدف مع توجيه متدرج لإكمال المطلوب",
            reinforcers="ألعاب ومعززات مفضلة من تقييم التفضيلات؛ تعزيز فوري لكل سلوك بديل", crisis_plan=b.get("crisis", ""),
            team=f"التنفيذ: {', '.join(t.name for t in th_list)} · الإشراف: {sup.name} · الأسرة: {spec['guardian']}",
            review_date=today + timedelta(days=30), updated_by=th_list[0],
            status="approved" if b["approved"] else "draft", approved_by=sup if b["approved"] else None,
            approved_at=_when(b["start"] + 1, 13) if b["approved"] else None)
        PlanEvent.objects.create(plan=plan, date=start, kind="phase", label="بدء التدخل", created_by=sup)
        if b["approved"]:
            for k, pct_items in enumerate([[1, 1, 0, 1, 1], [1, 1, 1, 1, 1]]):
                items = [{"label": t, "v": v} for t, v in zip(
                    ["طبّق الاستراتيجيات الوقائية", "علّم السلوك البديل وعززه", "استجاب للسلوك حسب الخطة", "حافظ على الهدوء", "سجّل السلوك"],
                    pct_items)]
                FidelityCheck.objects.create(plan=plan, date=start + timedelta(days=4 + 6 * k), observed=th_list[0], items=items,
                                             pct=round(sum(pct_items) * 100 / len(pct_items), 1), created_by=sup)

        # تدريبات الأسرة
        for title, how in spec["family"]:
            fg = FamilyGoal.objects.create(child=child, goal=goals[0], title=title, how_to=how, target_per_week=5, created_by=th_list[0])
            FamilyGoal.objects.filter(pk=fg.pk).update(created_at=_when(30))
            for d in range(28, 0, -1):
                if rnd.random() < 0.65:
                    p = min(1, (28 - d) / 20)
                    res = rnd.choices(["ind", "help", "no"], weights=[1 + 6 * p, 4, 3 - 2 * p])[0]
                    FamilyPractice.objects.create(family_goal=fg, date=today - timedelta(days=d), result=res)
        for s in sess[-8:]:
            FamilyEngagement.objects.create(child=child, session=s, date=timezone.localtime(s.started_at).date(),
                                            attended=rnd.random() < 0.6, participation=rnd.randint(3, 5), homework=rnd.randint(2, 5),
                                            recorded_by=s.therapist)

        # التوصيات والتقارير: الشهر السابق جاهز (معتمد أو بانتظار الاعتماد)، والشهر الحالي يولَّد من زر «توليد التقرير»
        ChildNote.objects.create(child=child, author=th_list[0],
                                 text=f"نوصي بتطبيق تدريبات الأسرة يومياً، وتعزيز {spec['name']} فوراً عند أداء المهارة في المنزل.")
        rep = MonthlyReport.objects.create(child=child, month=prev_month, content=S.draft_monthly_report(child, prev_month),
                                           created_by=th_list[0])
        if n % 2 == 0:
            rep.status, rep.approved_by, rep.approved_at = "approved", sup, timezone.now()
            rep.save(update_fields=["status", "approved_by", "approved_at"])

    # ---------------------------------------------------------------- الإشراف وإدارة الأداء (OBM)
    procs = list(obm.ensure_procedures(center))
    obm.settings_for(center)
    kids = list(Child.objects.filter(center=center, is_demo=True))
    for t_i, th in enumerate(ths):
        my_kids = [k for k in kids if th in k.therapists.all()] or kids
        # سلامة التطبيق: ملاحظات متتابعة تتحسن
        for k in range(4):
            proc = procs[(t_i + k) % min(3, len(procs))]
            p_ok = 0.6 + 0.12 * k
            items = [{"t": t, "v": 1 if rnd.random() < p_ok else 0} for t in proc.items]
            pct = obm.pct_of(items) or 0
            IntegrityCheck.objects.create(
                center=center, staff=th, observer=sups[(t_i + k) % 2], child=my_kids[k % len(my_kids)], procedure=proc,
                procedure_title=proc.title, date=today - timedelta(days=50 - 14 * k), items=items, pct=pct,
                praise="التزام واضح بتقديم المعزز فوراً وتسجيل المحاولات أولاً بأول.",
                corrective="" if pct >= 90 else "قدّم التعليمة مرة واحدة فقط، وانتظر 3 ثوانٍ قبل التلقين.",
                acknowledged_at=timezone.now() if k < 3 else None)
        # سجل الإشراف
        for k in range(6):
            SupervisionLog.objects.create(
                center=center, supervisee=th, supervisor=sups[t_i % 2], date=today - timedelta(days=55 - 9 * k),
                minutes=rnd.choice([30, 45, 60, 60, 90]), mode="group" if k == 2 else "individual",
                kind="direct" if k % 2 == 0 else "indirect", delivery="remote" if k == 4 else "in_person",
                child=my_kids[k % len(my_kids)] if k % 2 == 0 else None,
                topics=rnd.choice(["مراجعة بيانات الأهداف والرسوم البيانية", "ملاحظة جلسة وتطبيق التلقين", "مراجعة خطة خفض السلوك",
                                   "إخفاء التلقين وتعميم المهارات"]),
                actions="تطبيق ملاحظات الإشراف في الجلسات القادمة ومراجعتها في اللقاء التالي.",
                signed_at=timezone.now() if k < 5 else None)
        # تقييم الكفاءة
        fw = S.center_framework(center)
        scores = {i["k"]: rnd.choice([2, 3, 3]) for d in fw["domains"] for i in d["items"]}
        CompetencyAssessment.objects.create(
            center=center, staff=th, assessor=sups[t_i % 2], date=today - timedelta(days=20 + 5 * t_i), scores=scores, framework=fw,
            pct=S.competency_score(scores, fw), strengths="تواصل ممتاز مع الأسرة ودقة في تسجيل البيانات.",
            needs="تطوير إخفاء التلقين بالتدريج، ومتابعة وحدة التدريب المسندة.", next_date=today + timedelta(days=160),
            acknowledged_at=timezone.now() if t_i != 2 else None)
        # تغذية راجعة وشكر
        PerformanceFeedback.objects.create(center=center, staff=th, given_by=sups[t_i % 2], date=today - timedelta(days=6 + t_i),
                                           kind="both", source="manual",
                                           text="أحسنت في تنظيم الجلسة وتجهيز المواد. ركّز على تقليل التلقين اللفظي في أهداف الطلب.")
        Recognition.objects.create(center=center, from_user=sups[t_i % 2], to_user=th,
                                   value=["quality", "families", "teamwork"][t_i],
                                   message=["شكراً على دقة تطبيق المحاولات المنفصلة هذا الأسبوع!",
                                            "شكراً لتواصلك الرائع مع أسرة نورة وشرحك الواضح للتدريب المنزلي.",
                                            "شكراً لمساعدتك الفريق في تغطية جلسات الزميل أثناء غيابه."][t_i])
    Recognition.objects.create(center=center, from_user=staff["miteb"], to_user=staff["majed"], value="growth",
                               message="شكراً على الإشراف المفيد والتغذية الراجعة الواضحة.")

    # التدريب على المهارات السلوكية (BST)
    for m_i, title in enumerate(DEMO_MODULES):
        proc = procs[0] if m_i == 0 else next((p for p in procs if "التلقين" in p.title), procs[0])
        mod = TrainingModule.objects.create(center=center, title=title, procedure=proc, created_by=staff["majed"],
                                            instructions="اقرأ خطوات الإجراء، ثم شاهد النمذجة، ثم تمرّن بلعب الأدوار حتى تحقق المعيار.")
        for t_i, th in enumerate(ths):
            asg = TrainingAssignment.objects.create(module=mod, staff=th, assigned_by=staff["majed"],
                                                    due_date=today + timedelta(days=14 - 7 * m_i),
                                                    instructions_read_at=timezone.now() - timedelta(days=12),
                                                    modeled_at=timezone.now() - timedelta(days=11) if (t_i + m_i) < 3 else None)
            runs = [70, 85, 95, 100] if (t_i + m_i) == 0 else ([75, 90] if (t_i + m_i) == 1 else [])
            for r_i, p in enumerate(runs):
                items = [{"t": t, "v": 1 if r < round(len(proc.items) * p / 100) else 0} for r, t in enumerate(proc.items)]
                TrainingAttempt.objects.create(assignment=asg, kind="rehearsal" if r_i < 2 else "in_situ",
                                               date=today - timedelta(days=10 - 2 * r_i), items=items, pct=obm.pct_of(items) or 0,
                                               feedback="أداء جيد، انتبه لتوقيت المعزز." if p < 90 else "ممتاز، حقق المعيار.",
                                               assessor=staff["majed"])
            obm.evaluate_assignment(asg)
    from .models import AuditLog
    AuditLog.objects.create(center=center, user=by, action="demo_added", target=center.name[:200], detail="5 أطفال و5 موظفين تجريبيين")
    return True


def backfill():
    """لمراكز التجربة الجارية التي لم تُضف لها البيانات التجريبية من قبل (أُنشئت قبل الميزة).
    لا يعيدها لمن حذفها بنفسه. يعيد عدد المراكز التي أُضيفت لها."""
    from .models import AuditLog, Center
    done = 0
    for c in Center.objects.filter(plan="trial", is_active=True, subscription_ends__gte=timezone.localdate()):
        if has_demo(c) or AuditLog.objects.filter(center=c, action__in=("demo_added", "demo_removed")).exists():
            continue
        try:
            done += bool(seed(c))
        except Exception:  # لا يوقف التشغيل أبداً
            import logging
            logging.getLogger(__name__).exception("demo backfill failed for center %s", c.pk)
    return done


@transaction.atomic
def remove(center):
    """يحذف كل البيانات التجريبية من المركز. يعيد عدد الأطفال والموظفين المحذوفين."""
    from .models import Child, TrainingModule, User
    TrainingModule.objects.filter(center=center, title__in=DEMO_MODULES).delete()
    kids = Child.objects.filter(center=center, is_demo=True)
    users = User.objects.filter(center=center, is_demo=True)
    n = (kids.count(), users.count())
    kids.delete()
    users.delete()
    return n
