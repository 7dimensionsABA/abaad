"""بيانات تجريبية للعرض فقط — لا تُشغَّل على بيانات حقيقية.
ينشئ مركزاً تجريبياً وحسابات بكلمات مرور عشوائية تُطبع في الطرفية."""
import random
import secrets
from datetime import timedelta

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.utils import timezone

from core import services as S
from core.models import (IEP, Assessment, AssessmentItem, BehaviorPlan, BehaviorRecord, Center, Child, ChildNote,
                         Goal, MonthlyReport, Session, Skill, Target, TrialRecord, User)


class Command(BaseCommand):
    help = "إنشاء مركز تجريبي ببيانات للعرض"

    def add_arguments(self, p):
        p.add_argument("--password", help="كلمة مرور موحدة للحسابات التجريبية (وإلا تُولّد عشوائياً)")

    def handle(self, *a, password=None, **kw):
        random.seed(7)
        call_command("seed_skills")
        pw = password or secrets.token_urlsafe(9)
        c, _ = Center.objects.get_or_create(name="مركز تجريبي — أبعاد", defaults={"city": "الرياض", "phones": "0500000000", "rights_text": "جميع الحقوق محفوظة — مركز تجريبي", "plan": "center"})

        def user(username, role, name, center=c, su=False):
            u, created = User.objects.get_or_create(username=username, defaults={"role": role, "display_name": name, "center": center})
            u.set_password(pw)
            u.is_superuser = u.is_staff = su
            u.save()
            return u
        owner = user("owner", "platform", "مالك المنصة", center=None, su=True)
        admin = user("center_admin", "center_admin", "مدير المركز")
        sup = user("supervisor", "supervisor", "أ. سارة المشرفة")
        th = user("therapist", "therapist", "أ. عبدالرحمن")
        parent = user("parent", "parent", "ولي أمر فهد")

        if c.children.exists():
            self.stdout.write("المركز التجريبي موجود؛ تم تحديث كلمات المرور فقط.")
        else:
            now = timezone.now()
            kids = [Child.objects.create(center=c, name=n, code=f"C{i+1:03}", gender=g, diagnosis="اضطراب طيف التوحد", birth_date=(now - timedelta(days=365 * age)).date())
                    for i, (n, g, age) in enumerate([("فهد", "m", 5), ("ريم", "f", 4), ("سلمان", "m", 7)])]
            for k in kids:
                k.therapists.add(th)
            kids[0].parents.add(parent)
            fahd = kids[0]
            a = Assessment.objects.create(child=fahd, assessor=th, date=(now - timedelta(days=60)).date())
            for s in Skill.objects.filter(domain__center__isnull=True)[:20]:
                AssessmentItem.objects.create(assessment=a, skill=s, status=random.choice(["known", "unknown", "unknown", "na"]))
            iep = IEP.objects.create(child=fahd, start_date=(now - timedelta(days=60)).date())
            specs = [("أن يطلب فهد الأشياء المرغوبة بكلمة واحدة بنسبة 80% في 3 جلسات متتالية", [40, 45, 50, 55, 65, 70, 80, 85, 90], ["ماء", "لعبة", "حلوى"]),
                     ("أن يسمي فهد 20 عنصراً من بيئته بنسبة 80%", [20, 25, 30, 30, 35, 30, 32, 30], []),
                     ("أن ينتظر فهد دوره في لعبة جماعية لمدة دقيقتين", [10, 20, 30, 40, 50, 55], [])]
            sessions = [Session.objects.create(child=fahd, therapist=th, started_at=now - timedelta(days=40 - i * 4), ended_at=now - timedelta(days=40 - i * 4) + timedelta(minutes=50)) for i in range(10)]
            for title, curve, tg in specs:
                g = Goal.objects.create(child=fahd, iep=iep, title=title, created_by=th, phase="training")
                tgs = [Target.objects.create(goal=g, title=t, order=i) for i, t in enumerate(tg)]
                for i, pct in enumerate(curve):
                    n = 10
                    cor = round(pct * n / 100)
                    ph = "baseline" if i < 2 else "training"
                    pc = min(n - cor, 2) if ph == "training" else 0
                    TrialRecord.objects.create(session=sessions[i], goal=g, target=tgs[0] if tgs else None, phase=ph, correct=cor, prompted_correct=pc,
                                               incorrect=n - cor - pc, recorded_by=th, recorded_at=sessions[i].started_at + timedelta(minutes=10))
            ants, cons = list(S.ANTECEDENTS), list(S.CONSEQUENCES)
            for d in range(28):
                day = now - timedelta(days=28 - d)
                base = 7 if d < 14 else max(1, 7 - (d - 13) // 2)
                BehaviorRecord.objects.create(child=fahd, behavior="نوبة غضب", measure="freq", value=base + random.choice([-1, 0, 1]), observation_minutes=120, recorded_by=th, recorded_at=day,
                                              phase="baseline" if d < 14 else "intervention")
                if d % 2 == 0 and d < 14:
                    BehaviorRecord.objects.create(child=fahd, behavior="نوبة غضب", measure="abc", value=1, antecedent=random.choice([ants[0], ants[0], ants[1], ants[4]]),
                                                  consequence=random.choice([cons[2], cons[2], cons[3], cons[0]]), setting="الحصة", recorded_by=th, recorded_at=day + timedelta(minutes=5))
            txt, top = S.fba_text(fahd.behavior_records.all())
            start = (now - timedelta(days=14)).date()
            BehaviorPlan.objects.create(child=fahd, behavior="نوبة غضب", definition="صراخ وبكاء مع رمي الأدوات أو الاستلقاء على الأرض لمدة تزيد عن 5 ثوانٍ.",
                                        measure="freq", intervention_start=start, baseline_summary=S.baseline_summary(fahd, "نوبة غضب", "freq", start),
                                        functions=",".join(top), fba_summary=txt, goal_text="خفض نوبات الغضب إلى مرة واحدة أو أقل يومياً لمدة أسبوعين متتاليين.", goal_value=1,
                                        antecedent_strategies="- تقسيم المهمة إلى خطوات قصيرة\n- جدول بصري وإنذار مسبق قبل الانتقال",
                                        replacement_behavior="- تعليم طلب استراحة باستخدام بطاقة «استراحة»", consequence_strategies="- عدم إنهاء المهمة بسبب السلوك مع توجيه متدرج",
                                        reinforcers="ملصقات وألعاب مفضلة؛ تعزيز فوري لكل طلب استراحة مناسب", updated_by=th)
            ChildNote.objects.create(child=fahd, author=th, text="ننصح بالتدرب على طلب الأشياء بالكلمة في المنزل وتعزيزه فوراً.")
            month = timezone.localdate().replace(day=1)
            MonthlyReport.objects.create(child=fahd, month=month, content=S.draft_monthly_report(fahd, month), created_by=th)
        self.stdout.write(self.style.SUCCESS("تم إنشاء البيانات التجريبية"))
        self.stdout.write(f"الحسابات: owner (مالك المنصة)، center_admin، supervisor، therapist، parent — كلمة المرور: {pw}")
