import json
from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone

from . import services as S
from . import permissions as P
from .models import (BehaviorPlan, BehaviorRecord, Branch, Center, Child, Goal, IOARecord, MonthlyReport, Skill, SkillDomain, Target,
                     ParentConsent, ParentInvite, TrialRecord, User, CommBoard, CommCard, CommEvent,
                     DevelopmentalHistory, Diagnosis, PreferenceAssessment)

PW = "Test-Pass-12345"


@override_settings(REQUIRE_2FA_ROLES=[])
class Base(TestCase):
    def setUp(self):
        self.c1 = Center.objects.create(name="مركز 1")
        self.c2 = Center.objects.create(name="مركز 2")
        mk = lambda u, r, c: User.objects.create_user(u, password=PW, role=r, center=c)
        self.th = mk("th", "therapist", self.c1)
        self.th2 = mk("th2", "therapist", self.c1)
        self.sup = mk("sup", "supervisor", self.c1)
        self.other = mk("other", "center_admin", self.c2)
        self.parent = mk("par", "parent", self.c1)
        self.owner = User.objects.create_superuser("owner", password=PW, role="platform")
        self.kid = Child.objects.create(center=self.c1, name="طفل")
        self.kid.therapists.add(self.th)
        self.kid.parents.add(self.parent)
        self.kid2 = Child.objects.create(center=self.c2, name="طفل آخر")
        self.goal = Goal.objects.create(child=self.kid, title="هدف", phase="training")

    def login(self, u):
        self.client.force_login(User.objects.get(username=u))


class IsolationTests(Base):
    def test_other_center_cannot_see_child(self):
        self.login("other")
        self.assertEqual(self.client.get(f"/children/{self.kid.pk}/").status_code, 404)

    def test_unassigned_therapist_cannot_see_child(self):
        self.login("th2")
        self.assertEqual(self.client.get(f"/children/{self.kid.pk}/").status_code, 404)

    def test_parent_sees_only_own_child_and_not_staff_pages(self):
        self.login("par")
        self.assertEqual(self.client.get(f"/parent/child/{self.kid.pk}/").status_code, 200)
        self.assertEqual(self.client.get(f"/parent/child/{self.kid2.pk}/").status_code, 404)
        self.assertRedirects(self.client.get(f"/children/{self.kid.pk}/"), "/parent/", fetch_redirect_response=False)

    def test_therapist_cannot_open_manager_pages(self):
        self.login("th")
        self.assertEqual(self.client.get("/staff/").status_code, 403)

    def test_suspended_center_blocked(self):
        self.c1.is_active = False
        self.c1.save()
        self.login("th")
        self.assertEqual(self.client.get("/dashboard/").status_code, 403)


class LiveSessionTests(Base):
    def test_save_session_and_phase_rules(self):
        self.login("th")
        r = self.client.post(f"/api/children/{self.kid.pk}/session/", json.dumps({"blocks": [
            {"goal": self.goal.pk, "phase": "training", "seq": ["+", "+", "-", "P+", "P-"]},
            {"goal": self.goal.pk, "phase": "baseline", "seq": ["+", "P+", "-"]}]}), content_type="application/json")
        self.assertTrue(r.json()["ok"])
        t = TrialRecord.objects.filter(phase="training").get()
        self.assertEqual((t.correct, t.incorrect, t.prompted_correct, t.prompted_incorrect), (2, 1, 1, 1))
        b = TrialRecord.objects.filter(phase="baseline").get()
        self.assertEqual(b.prompted_correct, 0)  # لا تلقين في خط الأساس

    def test_cannot_save_for_other_center(self):
        self.login("other")
        r = self.client.post(f"/api/children/{self.kid.pk}/session/", "{}", content_type="application/json")
        self.assertEqual(r.status_code, 404)


class SessionEditTests(Base):
    def save(self, blocks, session=None, user="th"):
        self.login(user)
        body = {"blocks": blocks, "notes": "ملاحظة"}
        if session:
            body["session"] = session
        return self.client.post(f"/api/children/{self.kid.pk}/session/", json.dumps(body), content_type="application/json")

    def test_continue_session_replaces_its_trials_without_new_session(self):
        sid = self.save([{"goal": self.goal.pk, "phase": "training", "seq": ["+", "-"]}]).json()["session"]
        first_time = TrialRecord.objects.get().recorded_at
        r = self.save([{"goal": self.goal.pk, "phase": "training", "seq": ["+", "-", "+", "+"]}], session=sid)
        self.assertTrue(r.json()["ok"])
        self.assertEqual(r.json()["session"], sid)
        t = TrialRecord.objects.get()
        self.assertEqual((t.correct, t.incorrect, t.session_id), (3, 1, sid))
        self.assertEqual(t.recorded_at, first_time)  # يبقى في موضعه الزمني في الرسم البياني
        self.assertEqual(self.kid.sessions.count(), 1)

    def test_live_page_loads_saved_session(self):
        sid = self.save([{"goal": self.goal.pk, "phase": "training", "seq": ["+", "P+"]}]).json()["session"]
        r = self.client.get(f"/children/{self.kid.pk}/live/?session={sid}")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context["session_data"]["blocks"][0]["seq"], ["+", "P+"])
        self.assertEqual(self.client.get(f"/children/{self.kid.pk}/live/?session=abc").status_code, 302)

    def test_other_center_cannot_edit_session(self):
        sid = self.save([{"goal": self.goal.pk, "phase": "training", "seq": ["+"]}]).json()["session"]
        self.assertEqual(self.save([], session=sid, user="other").status_code, 404)
        self.assertEqual(TrialRecord.objects.count(), 1)

    def test_unknown_session_id(self):
        self.assertEqual(self.save([{"goal": self.goal.pk, "seq": ["+"]}], session=999999).status_code, 404)


class AnalyticsTests(Base):
    def add(self, pct, phase="training", days=0):
        TrialRecord.objects.create(goal=self.goal, phase=phase, correct=pct // 10, incorrect=10 - pct // 10,
                                   recorded_at=timezone.now() - timedelta(days=days))

    def test_mastery_detected(self):
        for i, p in enumerate([50, 80, 90, 90]):
            self.add(p, days=10 - i)
        self.assertTrue(S.goal_status(self.goal)["mastery"])

    def test_stagnation_detected(self):
        for i, p in enumerate([30, 30, 30, 20, 30]):
            self.add(p, days=10 - i)
        st = S.goal_status(self.goal)
        self.assertTrue(st["stagnant"])
        self.assertFalse(st["mastery"])

    def test_baseline_split_and_fba(self):
        start = timezone.localdate() - timedelta(days=2)
        for d in range(8):
            BehaviorRecord.objects.create(child=self.kid, behavior="ضرب", measure="freq", value=5 if d < 5 else 1,
                                          phase="baseline" if d < 5 else "intervention",
                                          recorded_at=timezone.now() - timedelta(days=7 - d))
        BehaviorRecord.objects.create(child=self.kid, behavior="ضرب", measure="abc", antecedent=list(S.ANTECEDENTS)[0],
                                      consequence=list(S.CONSEQUENCES)[2])
        p = BehaviorPlan.objects.create(child=self.kid, behavior="ضرب", measure="freq", intervention_start=start)
        ch = S.plan_chart(p)
        self.assertEqual(ch["base_mean"], 5)
        self.assertEqual(ch["int_mean"], 1)
        self.assertIn("المتوسط 5", S.baseline_summary(self.kid, "ضرب", "freq", start))
        _, top = S.fba_text(self.kid.behavior_records.all())
        self.assertEqual(top[0], "esc")


class BehaviorPhaseTests(Base):
    def rec(self, **kw):
        self.login("th")
        body = {"behavior": "ضرب", "measure": "freq", "value": 2}
        body.update(kw)
        return self.client.post(f"/api/children/{self.kid.pk}/behavior/", json.dumps(body), content_type="application/json")

    def test_first_record_creates_the_behaviors_own_plan(self):
        r = self.rec()
        self.assertTrue(r.json()["ok"])
        self.rec(value=3)
        self.assertEqual(BehaviorPlan.objects.filter(child=self.kid, behavior="ضرب").count(), 1)
        self.assertEqual(BehaviorRecord.objects.filter(phase="baseline").count(), 2)

    def test_abc_only_before_intervention(self):
        self.assertTrue(self.rec(measure="abc", antecedent="طلب مهمة").json()["ok"])
        r = self.rec(measure="abc", antecedent="طلب مهمة", phase="intervention")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(BehaviorRecord.objects.filter(measure="abc").count(), 1)

    def test_intervention_record_sets_start_and_becomes_default(self):
        self.rec()
        self.rec(phase="intervention", value=1)
        plan = BehaviorPlan.objects.get(behavior="ضرب")
        self.assertEqual(plan.intervention_start, timezone.localdate())
        self.assertEqual(self.rec(value=1).json()["phase"], "intervention")
        ch = S.plan_chart(plan)
        self.assertEqual((ch["base_mean"], ch["int_mean"]), (2, 2))  # يوم واحد: 1+1 بعد التدخل

    def test_second_plan_for_same_behavior_goes_to_existing(self):
        self.rec()
        plan = BehaviorPlan.objects.get()
        self.login("th")
        r = self.client.post(f"/children/{self.kid.pk}/bip/new/", {"behavior": "ضرب", "measure": "freq", "action": "save"})
        self.assertRedirects(r, f"/children/{self.kid.pk}/bip/{plan.pk}/", fetch_redirect_response=False)
        self.assertEqual(BehaviorPlan.objects.count(), 1)


class WorkflowTests(Base):
    def test_behavior_record_and_plan_approval_lock(self):
        self.login("th")
        r = self.client.post(f"/api/children/{self.kid.pk}/behavior/", json.dumps({"behavior": "ضرب", "measure": "int", "int_total": 10, "int_yes": 4}), content_type="application/json")
        self.assertTrue(r.json()["ok"])
        self.assertEqual(BehaviorRecord.objects.get().value, 40)
        plan = BehaviorPlan.objects.get()  # أُنشئت خطة السلوك تلقائياً مع أول تسجيل
        self.client.post(f"/children/{self.kid.pk}/bip/{plan.pk}/", {"behavior": "ضرب", "measure": "int", "action": "pull_baseline"})
        plan.refresh_from_db()
        self.assertIn("خط الأساس", plan.baseline_summary)
        self.client.post(f"/children/{self.kid.pk}/bip/{plan.pk}/", {"behavior": "ضرب", "measure": "int", "action": "approve"})
        plan.refresh_from_db()
        self.assertEqual(plan.status, "draft")  # الأخصائي لا يعتمد
        self.client.logout()
        self.login("sup")
        self.client.post(f"/children/{self.kid.pk}/bip/{plan.pk}/", {"behavior": "ضرب", "measure": "int", "action": "approve"})
        plan.refresh_from_db()
        self.assertEqual(plan.status, "approved")
        self.client.logout()
        self.login("th")
        self.client.post(f"/children/{self.kid.pk}/bip/{plan.pk}/", {"behavior": "تغيير", "measure": "int", "action": "save"})
        plan.refresh_from_db()
        self.assertEqual(plan.behavior, "ضرب")  # مقفلة بعد الاعتماد

    def test_monthly_report_and_parent_visibility(self):
        self.login("th")
        m = timezone.localdate().strftime("%Y-%m")
        self.client.post(f"/children/{self.kid.pk}/report/", {"month": m, "content": "نص", "action": "save"})
        rep = MonthlyReport.objects.get()
        self.client.logout()
        self.login("par")
        self.assertEqual(self.client.get(f"/parent/child/{self.kid.pk}/report/{rep.pk}/").status_code, 404)
        self.client.logout()
        self.login("sup")
        self.client.post(f"/children/{self.kid.pk}/report/", {"month": m, "content": "نص معتمد", "action": "approve"})
        self.client.logout()
        self.login("par")
        self.assertContains(self.client.get(f"/parent/child/{self.kid.pk}/report/{rep.pk}/"), "نص معتمد")

    def test_assessment_partial_and_goal_from_unknown(self):
        d = SkillDomain.objects.create(name="تواصل")
        s1 = Skill.objects.create(domain=d, name="يطلب")
        s2 = Skill.objects.create(domain=d, name="يسمي")
        self.login("th")
        self.client.post(f"/children/{self.kid.pk}/assessment/new/", {f"s{s1.pk}": "unknown"})
        a = self.kid.assessments.get()
        self.assertEqual(a.items.count(), 1)  # غير مجبر على إكمال الكل
        self.client.post(f"/children/{self.kid.pk}/goals/new/", {"skill": s1.pk, "targets": "أ\nب"})
        g = Goal.objects.get(skill=s1)
        self.assertEqual(g.title, "يطلب")
        self.assertEqual(g.targets.count(), 2)

    def test_open_iep(self):
        self.login("th")
        self.client.post(f"/children/{self.kid.pk}/iep/", {"mode": "open", "start_date": "2026-01-01", "end_date": "2026-06-01"})
        self.assertIsNone(self.kid.ieps.get().end_date)

    def test_platform_creates_center_with_admin(self):
        self.login("owner")
        r = self.client.post("/platform/centers/new/", {"name": "مركز جديد", "plan": "center", "max_children": 20, "is_active": "on",
                                                       "adm-username": "newadmin", "adm-password": "Strong-Pass-998877", "adm-is_active": "on"})
        self.assertEqual(r.status_code, 302)
        u = User.objects.get(username="newadmin")
        self.assertEqual((u.role, u.center.name), ("center_admin", "مركز جديد"))


class PlanAndRoleTests(Base):
    def post_session(self):
        return self.client.post(f"/api/children/{self.kid.pk}/session/", json.dumps({"blocks": [{"goal": self.goal.pk, "phase": "training", "seq": ["+"]}]}), content_type="application/json")

    def test_pro_plan_limits_and_self_approval(self):
        self.c1.plan, self.c1.account_type = "pro", "solo"
        self.c1.save()
        admin = User.objects.create_user("solo", password=PW, role="center_admin", center=self.c1)
        User.objects.create_user("th3", password=PW, role="therapist", center=self.c1)  # أكثر من حسابين = فوق حد المستقل
        self.kid.therapists.add(admin)
        self.login("solo")
        # لا لوحة مركز ولا سجل عمليات في هذه الباقة
        self.assertRedirects(self.client.get("/dashboard/"), "/children/", fetch_redirect_response=False)
        self.assertEqual(self.client.get("/audit/").status_code, 402)
        # حساب فريق إضافي ممنوع (يوجد حسابات أكثر من الحد أصلاً)
        r = self.client.post("/staff/new/", {"username": "x2", "role": "therapist", "password": "Strong-Pass-998877", "is_active": "on"})
        self.assertFalse(User.objects.filter(username="x2").exists())
        # ولي أمر مسموح دائماً
        self.client.post("/staff/new/", {"username": "par2", "role": "parent", "password": "Strong-Pass-998877", "is_active": "on"})
        self.assertTrue(User.objects.filter(username="par2").exists())
        # بدون ميزة الاعتماد: من يعد التقرير يعتمده
        m = timezone.localdate().strftime("%Y-%m")
        self.client.post(f"/children/{self.kid.pk}/report/", {"month": m, "content": "نص", "action": "approve"})
        self.assertEqual(MonthlyReport.objects.get().status, "approved")

    def test_children_limit_from_plan(self):
        self.c1.plan = "free"
        self.c1.save()
        Child.objects.create(center=self.c1, name="ط2")  # انطلاقة: طفلان فقط
        self.login("sup")
        self.client.post("/children/new/", {"name": "زائد"})
        self.assertFalse(Child.objects.filter(name="زائد").exists())
        self.c1.max_children = 20  # استثناء من مدير المنصة
        self.c1.save()
        self.client.post("/children/new/", {"name": "زائد", "is_active": "on"})
        self.assertTrue(Child.objects.filter(name="زائد").exists())

    def test_feature_override_blocks_behavior(self):
        self.c1.plan = "center"
        self.c1.features_override = {"behavior": False}
        self.c1.save()
        self.login("th")
        r = self.client.post(f"/api/children/{self.kid.pk}/behavior/", json.dumps({"behavior": "ضرب", "measure": "freq", "value": 1}), content_type="application/json")
        self.assertEqual(r.status_code, 402)
        self.assertNotContains(self.client.get(f"/children/{self.kid.pk}/"), "تسجيل وتقييم المشاكل السلوكية")

    def test_custom_roles_only_in_center_plan(self):
        admin = User.objects.create_user("adm", password=PW, role="center_admin", center=self.c1)
        self.c1.plan = "pro"
        self.c1.save()
        self.login("adm")
        self.assertEqual(self.client.post("/permissions/", {"therapist:export": "on"}).status_code, 402)
        self.c1.plan = "center"
        self.c1.save()
        # إزالة صلاحية التسجيل من الأخصائي ومنحه رؤية كل الأطفال
        self.client.post("/permissions/", {"therapist:children_view_all": "on", "therapist:assessment_edit": "on", "therapist:settings_manage": "on"})
        self.c1.refresh_from_db()
        self.assertNotIn("settings_manage", self.c1.role_perms["therapist"])  # لا تُمنح لغير المدير
        self.client.logout()
        self.login("th2")  # غير مسند للطفل لكنه الآن يرى الكل
        self.assertEqual(self.client.get(f"/children/{self.kid.pk}/").status_code, 200)
        self.assertEqual(self.post_session().status_code, 403)

    def test_supervisor_cannot_manage_settings_or_admin(self):
        admin = User.objects.create_user("adm", password=PW, role="center_admin", center=self.c1)
        self.login("sup")
        self.assertEqual(self.client.get("/permissions/").status_code, 403)
        self.assertEqual(self.client.get(f"/staff/{admin.pk}/").status_code, 403)
        self.assertEqual(self.client.get("/staff/").status_code, 200)


class SecurityTests(TestCase):
    def setUp(self):
        self.c = Center.objects.create(name="م")
        self.sup = User.objects.create_user("sup", password=PW, role="supervisor", center=self.c)
        self.th = User.objects.create_user("th", password=PW, role="therapist", center=self.c)

    def do_login(self, u, pw=PW):
        return self.client.post("/login/", {"username": u, "password": pw})

    def test_lockout_after_failed_attempts(self):
        for _ in range(5):
            self.do_login("th", "wrong-password")
        r = self.do_login("th")  # حتى الصحيحة تُرفض أثناء القفل
        self.assertContains(r, "تم إيقاف الدخول مؤقتاً", status_code=429)

    def test_supervisor_must_set_up_2fa_then_verify(self):
        from django_otp.oath import totp
        from django_otp.plugins.otp_totp.models import TOTPDevice
        self.assertEqual(self.do_login("sup").status_code, 302)
        r = self.client.get("/children/")
        self.assertTrue(r["Location"].startswith("/2fa/setup/"))
        self.client.get("/2fa/setup/")
        dev = TOTPDevice.objects.get(user=self.sup)
        r = self.client.post("/2fa/setup/", {"code": f"{totp(dev.bin_key):06d}"})
        self.assertContains(r, "رموز الاستعادة")
        self.assertEqual(self.client.get("/children/").status_code, 200)
        # جلسة جديدة: يجب إدخال الرمز
        self.client.logout()
        self.do_login("sup")
        self.assertTrue(self.client.get("/children/")["Location"].startswith("/2fa/verify/"))

    def test_therapist_2fa_optional_and_reset_by_admin(self):
        self.do_login("th")
        self.assertEqual(self.client.get("/children/").status_code, 200)

    def test_wrong_code_rejected_and_backup_code_works(self):
        from django_otp.oath import totp
        from django_otp.plugins.otp_static.models import StaticToken
        from django_otp.plugins.otp_totp.models import TOTPDevice
        self.do_login("sup")
        self.client.get("/2fa/setup/")
        dev = TOTPDevice.objects.get(user=self.sup)
        good = f"{totp(dev.bin_key):06d}"
        bad = "123456" if good != "123456" else "654321"
        self.client.post("/2fa/setup/", {"code": bad})
        self.assertFalse(TOTPDevice.objects.get(pk=dev.pk).confirmed)
        dev.refresh_from_db(); dev.throttle_reset()
        self.client.post("/2fa/setup/", {"code": good})
        code = StaticToken.objects.filter(device__user=self.sup).first().token
        self.client.logout()
        self.do_login("sup")
        r = self.client.post("/2fa/verify/", {"code": code, "next": "/children/"})
        self.assertRedirects(r, "/children/", fetch_redirect_response=False)
        self.assertFalse(StaticToken.objects.filter(token=code, device__user=self.sup).exists())  # يُستخدم مرة واحدة


class PricingTests(TestCase):
    def test_yearly_totals(self):
        self.assertEqual(P.yearly_total("pro", 3), 597)
        self.assertEqual(P.yearly_total("pro", 12), 1490)  # سقف الأخصائي المستقل
        self.assertEqual(P.yearly_total("pro", 20), 3980)  # فوق 15 طفلاً لا ينطبق السقف
        self.assertEqual(P.yearly_total("center", 5), 15 * 179)  # الحد الأدنى 15 طفلاً
        self.assertEqual(P.yearly_total("center", 40), 40 * 159)
        self.assertEqual(P.yearly_total("center", 100), 100 * 139)


class NewFeatureTests(Base):
    def test_free_plan_hides_charts_and_assessment(self):
        self.c1.plan = "free"
        self.c1.save()
        self.login("sup")
        r = self.client.get(f"/children/{self.kid.pk}/")
        self.assertNotContains(r, "charts-all")
        self.assertNotContains(r, "?tab=assessment")
        self.assertEqual(self.client.get(f"/children/{self.kid.pk}/assessment/new/").status_code, 402)

    def test_trials_planned_per_goal(self):
        self.login("sup")
        base = f"/children/{self.kid.pk}/goals/new/"
        self.client.post(base, {"title": "تقليد حركي", "kind": "dtt", "trials_planned": "5"})
        self.client.post(base, {"title": "طلب بكلمة", "kind": "dtt", "trials_planned": "opp"})
        self.client.post(base, {"title": "تسمية", "kind": "dtt"})
        g5 = self.kid.goals.get(title="تقليد حركي")
        self.assertEqual(g5.trials_planned, 5)
        self.assertIsNone(self.kid.goals.get(title="طلب بكلمة").trials_planned)
        self.assertEqual(self.kid.goals.get(title="تسمية").trials_planned, 10)
        r = self.client.get(f"/children/{self.kid.pk}/?tab=skills")
        self.assertContains(r, "5 في كل جلسة")
        self.assertContains(r, "حسب الفرص")
        r = self.client.get(f"/children/{self.kid.pk}/live/")
        self.assertContains(r, '"trials": 5')
        self.client.post(f"/goals/{g5.pk}/", {"action": "trials", "trials_planned": "opp"})
        g5.refresh_from_db()
        self.assertIsNone(g5.trials_planned)
        self.client.post(f"/goals/{g5.pk}/", {"action": "trials", "trials_planned": "10"})
        g5.refresh_from_db()
        self.assertEqual(g5.trials_planned, 10)

    def test_task_analysis_goal_and_session(self):
        self.login("sup")
        self.client.post(f"/children/{self.kid.pk}/goals/new/", {"title": "غسل اليدين", "kind": "ta", "chaining": "forward",
                                                                 "targets": "يفتح الماء\nيبلل يديه\nيضع الصابون\nيشطف"})
        g = Goal.objects.get(title="غسل اليدين")
        self.assertEqual((g.kind, g.chaining, g.targets.count()), ("ta", "forward", 4))
        r = self.client.post(f"/api/children/{self.kid.pk}/session/", json.dumps(
            {"blocks": [{"goal": g.pk, "phase": "training", "seq": ["+", "P+", "+", "-"], "target": g.targets.first().pk}]}),
            content_type="application/json")
        self.assertEqual(r.status_code, 200)
        rec = TrialRecord.objects.get(goal=g)
        self.assertIsNone(rec.target)  # تحليل المهمة يُسجَّل كسلسلة كاملة
        self.assertEqual((rec.correct, rec.prompted_correct, rec.incorrect, rec.pct), (2, 1, 1, 50.0))

    def test_task_analysis_needs_steps(self):
        self.login("sup")
        self.client.post(f"/children/{self.kid.pk}/goals/new/", {"title": "مهمة", "kind": "ta", "targets": "خطوة واحدة"})
        self.assertFalse(Goal.objects.filter(title="مهمة").exists())

    def test_latency_and_whole_interval(self):
        self.login("th")
        url = f"/api/children/{self.kid.pk}/behavior/"
        self.client.post(url, json.dumps({"behavior": "الاستجابة للتعليمات", "measure": "lat", "latencies": [4, 6, 8]}), content_type="application/json")
        r = BehaviorRecord.objects.get(measure="lat")
        self.assertEqual((r.value, r.intervals_total), (6.0, 3))
        self.client.post(url, json.dumps({"behavior": "رفرفة", "measure": "wint", "int_total": 10, "int_yes": 3}), content_type="application/json")
        self.assertEqual(BehaviorRecord.objects.get(measure="wint").value, 30.0)
        self.assertEqual(S.behavior_daily(BehaviorRecord.objects.filter(measure="lat"), "lat")[0][1], 6.0)

    def test_ioa(self):
        self.assertEqual(S.compute_ioa("trial", "+ + - +", "+ - - +"), 75.0)
        self.assertEqual(S.compute_ioa("total", primary_value=8, secondary_value=10), 80.0)
        with self.assertRaises(ValueError):
            S.compute_ioa("trial", "+ +", "+")
        self.login("th")
        self.client.post(f"/children/{self.kid.pk}/ioa/", {"kind": "trial", "goal": self.goal.pk, "secondary": self.sup.pk,
                                                           "primary_data": "+ + - +", "secondary_data": "+ + - +"})
        self.assertEqual(IOARecord.objects.get().agreement, 100.0)

    def test_ioa_blocked_in_free_plan(self):
        self.c1.plan = "free"
        self.c1.save()
        self.login("th")
        r = self.client.post(f"/children/{self.kid.pk}/ioa/", {"kind": "total", "behavior": "ضرب", "secondary_name": "س",
                                                               "primary_value": 1, "secondary_value": 1})
        self.assertEqual(r.status_code, 402)

    def test_family_report_for_staff_and_parent(self):
        self.login("sup")
        self.assertEqual(self.client.get(f"/children/{self.kid.pk}/family-report/").status_code, 200)
        self.client.logout()
        self.login("par")
        self.assertEqual(self.client.get(f"/parent/child/{self.kid.pk}/family-report/").status_code, 200)
        self.assertEqual(self.client.get(f"/parent/child/{self.kid2.pk}/family-report/").status_code, 404)

    def test_branch_limits_visibility(self):
        self.c1.plan = "center"
        self.c1.save()
        b1 = Branch.objects.create(center=self.c1, name="الرياض")
        b2 = Branch.objects.create(center=self.c1, name="جدة")
        self.kid.branch = b1
        self.kid.save()
        self.sup.branch = b2
        self.sup.save()
        self.login("sup")
        self.assertEqual(self.client.get(f"/children/{self.kid.pk}/").status_code, 404)
        self.sup.branch = b1
        self.sup.save()
        self.assertEqual(self.client.get(f"/children/{self.kid.pk}/").status_code, 200)


class LogoTests(Base):
    def test_center_logo_upload_and_report_header(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        admin = User.objects.create_user("adm", password=PW, role="center_admin", center=self.c1)
        self.login("adm")
        png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40
        self.client.post("/settings/", {"name": "مركز 1", "logo_file": SimpleUploadedFile("l.png", png, "image/png")})
        self.c1.refresh_from_db()
        self.assertTrue(self.c1.logo.startswith("data:image/png;base64,"))
        self.assertContains(self.client.get(f"/children/{self.kid.pk}/progress/print/"), 'class="logo"')
        # ملف ليس صورة يُرفض
        self.client.post("/settings/", {"name": "مركز 1", "logo_file": SimpleUploadedFile("x.png", b"<svg></svg>", "image/png")})
        self.c1.refresh_from_db()
        self.assertTrue(self.c1.logo.startswith("data:image/png"))
        self.client.post("/settings/", {"name": "مركز 1", "remove_logo": "on"})
        self.c1.refresh_from_db()
        self.assertEqual(self.c1.logo, "")


class ParentInviteTests(Base):
    def invite(self, **kw):
        self.login("sup")
        data = {"name": "أم الطفل", "phone": "0551234567", "relation": "mother"}
        data.update(kw)
        self.client.post(f"/children/{self.kid.pk}/parents/invite/", data)
        return ParentInvite.objects.filter(child=self.kid).order_by("-pk").first()

    def send(self, inv, via="whatsapp"):
        r = self.client.post(f"/invites/{inv.pk}/send/", {"via": via})
        self.assertEqual(r.status_code, 200)
        import re
        return re.search(r"/invite/([\w-]+)/", r.content.decode()).group(1), r

    def accept(self, token, **kw):
        self.client.logout()
        data = {"digits": "4567", "password1": "Parent-Pass-2468", "password2": "Parent-Pass-2468", "consent": "1"}
        data.update(kw)
        return self.client.post(f"/invite/{token}/", data)

    def test_phone_is_normalized(self):
        from .invites import normalize_phone
        self.assertEqual(normalize_phone("055 123 4567"), "966551234567")
        self.assertEqual(normalize_phone("+966551234567"), "966551234567")
        self.assertEqual(normalize_phone("٠٥٥١٢٣٤٥٦٧"), "966551234567")
        self.assertEqual(normalize_phone("abc"), "")

    def test_full_flow_whatsapp_activation_consent_and_phone_login(self):
        inv = self.invite()
        self.assertEqual((inv.phone, inv.state), ("966551234567", "unsent"))
        token, r = self.send(inv)
        self.assertIn("https://wa.me/966551234567?text=", r.content.decode())
        inv.refresh_from_db()
        self.assertNotEqual(inv.token_hash, token)  # الرمز لا يُخزّن كما هو
        r = self.accept(token)
        self.assertRedirects(r, f"/parent/child/{self.kid.pk}/intake/?welcome=1", fetch_redirect_response=False)
        u = User.objects.get(phone="966551234567")
        self.assertEqual((u.role, u.center, u.display_name), ("parent", self.c1, "أم الطفل"))
        self.assertIn(self.kid, u.parent_children.all())
        self.assertEqual(ParentConsent.objects.get(user=u).child, self.kid)
        inv.refresh_from_db()
        self.assertEqual(inv.status, "accepted")
        self.assertEqual(self.client.get(f"/invite/{token}/").status_code, 404)  # لمرة واحدة
        self.client.logout()
        r = self.client.post("/login/", {"username": "0551234567", "password": "Parent-Pass-2468"})
        self.assertEqual(r.status_code, 302)  # الدخول برقم الجوال
        self.assertEqual(int(self.client.session["_auth_user_id"]), u.pk)

    def test_resend_invalidates_old_link(self):
        inv = self.invite()
        old, _ = self.send(inv)
        new, _ = self.send(inv)
        self.client.logout()
        self.assertEqual(self.client.get(f"/invite/{old}/").status_code, 404)
        self.assertEqual(self.client.get(f"/invite/{new}/").status_code, 200)

    def test_email_invite_sends_mail_when_smtp_configured(self):
        from django.core import mail
        inv = self.invite(phone="", email="mom@example.com")
        with self.settings(EMAIL_HOST="smtp.example.com", EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"):
            token, r = self.send(inv, via="email")
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(f"/invite/{token}/", mail.outbox[0].body)
        r = self.accept(token, digits="")
        self.assertEqual(r.status_code, 302)
        self.assertTrue(User.objects.filter(email="mom@example.com", role="parent").exists())

    def test_wrong_digits_locks_after_five_attempts(self):
        inv = self.invite()
        token, _ = self.send(inv)
        for _ in range(4):
            self.assertEqual(self.accept(token, digits="0000").status_code, 400)
        self.assertEqual(self.accept(token, digits="0000").status_code, 410)
        inv.refresh_from_db()
        self.assertEqual(inv.status, "revoked")
        self.assertFalse(User.objects.filter(phone="966551234567").exists())

    def test_expired_and_consent_required(self):
        inv = self.invite()
        token, _ = self.send(inv)
        self.assertEqual(self.accept(token, consent="").status_code, 400)
        ParentInvite.objects.filter(pk=inv.pk).update(expires_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(self.accept(token).status_code, 410)

    def test_sibling_links_existing_parent_without_invite(self):
        self.parent.phone = "0551234567"
        self.parent.save()
        sib = Child.objects.create(center=self.c1, name="أخ")
        self.login("sup")
        self.client.post(f"/children/{sib.pk}/parents/invite/", {"name": "ولي", "phone": "+966 55 123 4567"})
        self.assertIn(self.parent, sib.parents.all())
        self.assertFalse(ParentInvite.objects.filter(child=sib).exists())

    def test_unlink_deactivates_parent_without_children(self):
        self.login("sup")
        self.client.post(f"/children/{self.kid.pk}/parents/{self.parent.pk}/unlink/")
        self.parent.refresh_from_db()
        self.assertFalse(self.parent.is_active)
        self.assertNotIn(self.parent, self.kid.parents.all())

    def test_permissions_and_isolation(self):
        self.login("th")  # الأخصائي لا يملك صلاحية الدعوة افتراضياً
        self.assertEqual(self.client.post(f"/children/{self.kid.pk}/parents/invite/", {"name": "x", "phone": "0550000000"}).status_code, 403)
        inv = self.invite()
        self.client.logout()
        self.login("other")
        self.assertEqual(self.client.post(f"/invites/{inv.pk}/send/", {"via": "link"}).status_code, 404)
        self.assertEqual(self.client.post(f"/children/{self.kid.pk}/parents/invite/", {"name": "x", "phone": "0550000000"}).status_code, 404)


class SkillsBankSeedTests(TestCase):
    def test_seed_is_idempotent_and_complete(self):
        from django.core.management import call_command
        from .management.commands.seed_skills import BANK
        call_command("seed_skills", stdout=open("/dev/null", "w"))
        call_command("seed_skills", stdout=open("/dev/null", "w"))  # لا يكرر عند كل نشر
        from .skill_bank_extra import DISCIPLINE_BANK
        extra = [d for v in DISCIPLINE_BANK.values() for d in v.values()]
        self.assertEqual(SkillDomain.objects.filter(center=None).count(), len(BANK) + len(extra))
        self.assertEqual(Skill.objects.filter(domain__center=None).count(), sum(len(v) for v in BANK.values()) + sum(len(d) for d in extra))
        self.assertEqual(SkillDomain.objects.filter(center=None, discipline="slp").count(), len(DISCIPLINE_BANK["slp"]))
        naming = Skill.objects.get(domain__center=None, name="يسمي الأشياء المألوفة")
        self.assertIn("كرة", naming.target_list)
        self.assertGreaterEqual(len(BANK), 20)
        for d, skills in BANK.items():
            self.assertEqual(len(skills), len(set(skills)), d)


class SkillAgeTests(Base):
    def test_labels_and_below_age(self):
        d = SkillDomain.objects.create(name="مجال")
        s = Skill.objects.create(domain=d, name="مهارة", age_min_months=19, age_max_months=24)
        self.assertEqual(s.age_label, "19–24 شهراً")
        s.age_min_months, s.age_max_months = 36, 48
        self.assertEqual(s.age_label, "3–4 سنوات")
        self.assertTrue(s.below_age(60))
        self.assertFalse(s.below_age(40))
        self.assertFalse(s.below_age(None))

    def test_every_bank_skill_has_an_age_entry(self):
        from .management.commands.seed_skills import BANK
        from .skill_ages import SKILL_AGES
        names = {x for v in BANK.values() for x in v}
        self.assertEqual(names, set(SKILL_AGES))
        for n, a in SKILL_AGES.items():
            if a is not None:
                self.assertLess(a[0], a[1], n)

    def test_seed_sets_ages_without_overwriting_edits(self):
        from django.core.management import call_command
        call_command("seed_skills", stdout=open("/dev/null", "w"))
        s = Skill.objects.get(domain__center=None, name="يستخدم جملة من كلمتين")
        self.assertEqual((s.age_min_months, s.age_max_months), (19, 24))
        s.age_min_months, s.age_max_months = 20, 30
        s.save()
        call_command("seed_skills", stdout=open("/dev/null", "w"))
        s.refresh_from_db()
        self.assertEqual((s.age_min_months, s.age_max_months), (20, 30))

    def test_assessment_marks_skills_below_child_age(self):
        from datetime import date
        from django.core.management import call_command
        call_command("seed_skills", stdout=open("/dev/null", "w"))
        self.kid.birth_date = date.today().replace(year=date.today().year - 4)
        self.kid.save()
        self.c1.plan = "pro"
        self.c1.save()
        self.login("sup")
        r = self.client.get(f"/children/{self.kid.pk}/assessment/new/")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "أقل من عمره")
        self.assertGreater(r.context["below_todo"], 0)


class PreferenceTests(Base):
    def test_paired_preference_scoring_and_save(self):
        items = [{"name": "فقاعات", "icon": "🫧"}, {"name": "سيارة", "icon": "🚗"}, {"name": "كتاب", "icon": "📚"}]
        trials = [[0, 1, 0], [2, 0, 0], [1, 2, 1]]
        r = S.preference_results(items, trials)
        self.assertEqual([(x["name"], x["pct"]) for x in r["rows"]], [("فقاعات", 100), ("سيارة", 50), ("كتاب", 0)])
        self.assertEqual(r["rows"][0]["level"], "عالٍ")
        self.login("th")
        url = f"/api/children/{self.kid.pk}/preferences/"
        res = self.client.post(url, json.dumps({"items": items, "trials": trials + [[0, 0, 0], [5, 1, 1]]}), content_type="application/json")
        self.assertEqual(res.json()["top"], "فقاعات")
        a = self.kid.preference_assessments.get()
        self.assertEqual(len(a.trials), 3)  # المحاولات غير الصالحة تُستبعد
        page = self.client.get(f"/children/{self.kid.pk}/?tab=prefs")
        self.assertContains(page, "data-pref")
        self.assertEqual(self.client.get(f"/children/{self.kid.pk}/preferences/new/").status_code, 200)

    def test_preferences_need_assessment_feature(self):
        self.c1.plan = "free"
        self.c1.save()
        self.login("th")
        self.assertEqual(self.client.get(f"/children/{self.kid.pk}/preferences/new/").status_code, 402)

    def test_monthly_preference_reminder_and_photos(self):
        from datetime import timedelta
        from .models import PreferenceAssessment
        self.assertIn("لم يُجرَ", S.preference_due(self.kid))
        a = PreferenceAssessment.objects.create(child=self.kid, items=[{"name": "أ"}, {"name": "ب"}], trials=[[0, 1, 0]])
        self.assertIsNone(S.preference_due(self.kid))
        a.date = timezone.localdate() - timedelta(days=31)
        a.save()
        self.assertIn("31", S.preference_due(self.kid))
        self.login("sup")
        self.assertContains(self.client.get(f"/children/{self.kid.pk}/"), "يحتاج تقييماً جديداً")
        img = "data:image/jpeg;base64," + "A" * 100
        self.client.post(f"/api/children/{self.kid.pk}/preferences/", json.dumps(
            {"items": [{"name": "أ", "img": img}, {"name": "ب", "img": "javascript:x"}], "trials": [[0, 1, 1]]}), content_type="application/json")
        b = self.kid.preference_assessments.order_by("-id").first()
        self.assertEqual((b.items[0]["img"], b.items[1]["img"]), (img, ""))
        self.assertIsNone(S.preference_due(self.kid))


class CommBoardTests(Base):
    IMG = "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQ=="
    AUD = "data:audio/webm;codecs=opus;base64,GkXfo0AgQoaBAUL3gQFC8oEEQvOBCEKC"

    def setUp(self):
        super().setUp()
        self.c1.plan = "pro"
        self.c1.save()
        self.url = f"/api/children/{self.kid.pk}/board/"

    def post(self, data, user="th"):
        self.login(user)
        return self.client.post(self.url, json.dumps(data), content_type="application/json")

    def test_create_card_with_image_and_audio_then_audio_endpoint(self):
        r = self.post({"label": "ماء", "cat": "thing", "image": self.IMG, "audio": self.AUD})
        self.assertTrue(r.json()["ok"])
        card = CommCard.objects.get()
        self.assertEqual((card.label, card.board.child), ("ماء", self.kid))
        self.assertTrue(r.json()["card"]["audio"])
        self.assertEqual(self.client.get(f"/api/cards/{card.pk}/audio/").json()["audio"], self.AUD)
        self.assertEqual(self.client.get(f"/children/{self.kid.pk}/board/").status_code, 200)

    def test_rejects_non_image_data_and_scripts(self):
        self.assertEqual(self.post({"label": "x", "image": "data:text/html;base64,PHNjcmlwdD4="}).status_code, 400)
        self.assertEqual(self.post({"label": "x", "image": "javascript:alert(1)"}).status_code, 400)
        self.assertEqual(self.post({"label": "x", "audio": "data:audio/webm;base64," + "A" * 700_000}).status_code, 400)
        self.assertEqual(self.post({"label": ""}).status_code, 400)
        self.assertFalse(CommCard.objects.exists())

    def test_cols_order_hidden_and_delete(self):
        a = self.post({"label": "أريد", "cat": "action"}).json()["card"]["id"]
        b = self.post({"label": "كرة"}).json()["card"]["id"]
        self.post({"cols": 9})
        self.assertEqual(CommBoard.objects.get().cols, 6)
        self.post({"order": [b, a]})
        self.assertEqual(list(CommCard.objects.values_list("label", flat=True)), ["كرة", "أريد"])
        self.post({"id": a, "label": "أريد", "hidden": True})
        r = self.client.get(f"/children/{self.kid.pk}/live/")
        self.assertEqual([c["label"] for c in r.context["board_cards"]["cards"]], ["كرة"])
        self.client.post(f"/api/cards/{b}/delete/")
        self.assertEqual(CommCard.objects.count(), 1)

    def test_taps_saved_with_session_even_without_trials(self):
        cid = self.post({"label": "ماء"}).json()["card"]["id"]
        r = self.client.post(f"/api/children/{self.kid.pk}/session/", json.dumps({"blocks": [], "comm": [
            {"card": cid, "label": "ماء", "independent": True, "t": 1765760000000},
            {"card": cid, "label": "ماء", "independent": False},
            {"card": 999999, "label": "بطاقة محذوفة"}, "bad"]}), content_type="application/json")
        self.assertEqual(r.json()["comm"], 3)
        ev = CommEvent.objects.filter(session_id=r.json()["session"])
        self.assertEqual(ev.filter(independent=True).count(), 2)
        self.assertIsNone(ev.get(label="بطاقة محذوفة").card)

    def test_isolation_and_plan(self):
        cid = self.post({"label": "ماء"}).json()["card"]["id"]
        self.client.logout()
        self.login("other")
        self.assertEqual(self.client.get(f"/api/cards/{cid}/audio/").status_code, 404)
        self.assertEqual(self.client.post(f"/api/cards/{cid}/delete/").status_code, 404)
        self.c1.plan = "free"
        self.c1.save()
        self.assertEqual(self.post({"label": "x"}).status_code, 402)  # الميزة في المحترف

class ProgressWatchTests(Base):
    def test_children_without_progress(self):
        from datetime import timedelta
        now = timezone.now()
        for i in range(5):
            TrialRecord.objects.create(goal=self.goal, phase="training", correct=4, incorrect=6, recorded_at=now - timedelta(days=5 - i))
        plan = BehaviorPlan.objects.create(child=self.kid, behavior="ضرب", measure="freq", intervention_start=timezone.localdate() - timedelta(days=5))
        for d in (10, 9, 8):
            BehaviorRecord.objects.create(child=self.kid, behavior="ضرب", measure="freq", phase="baseline", value=5, recorded_at=now - timedelta(days=d))
        for d in (4, 3, 2):
            BehaviorRecord.objects.create(child=self.kid, behavior="ضرب", measure="freq", phase="intervention", value=5, recorded_at=now - timedelta(days=d))
        w = S.progress_watch(Child.objects.filter(pk=self.kid.pk))
        sk = {g["key"]: g["items"] for g in w["skills"]}
        bh = {g["key"]: g["items"] for g in w["behavior"]}
        self.assertEqual(sk["none"][0]["rows"][0][1], "راكد")
        self.assertEqual(bh["none"][0]["plan"], plan)
        self.assertFalse(sk["good"] or bh["good"])
        self.login("sup")
        r = self.client.get("/progress-watch/")
        self.assertContains(r, "لا يتقدمون")
        self.assertContains(r, "يتقدمون بشكل ملحوظ")
        self.assertContains(r, plan.behavior)

    def test_notable_progress_group(self):
        from datetime import timedelta
        now = timezone.now()
        for i, c in enumerate([2, 3, 6, 8, 9]):
            TrialRecord.objects.create(goal=self.goal, phase="training", correct=c, incorrect=10 - c, recorded_at=now - timedelta(days=5 - i))
        plan = BehaviorPlan.objects.create(child=self.kid, behavior="صراخ", measure="freq", intervention_start=timezone.localdate() - timedelta(days=5))
        for d in (10, 9, 8):
            BehaviorRecord.objects.create(child=self.kid, behavior="صراخ", measure="freq", phase="baseline", value=10, recorded_at=now - timedelta(days=d))
        for d in (4, 3, 2):
            BehaviorRecord.objects.create(child=self.kid, behavior="صراخ", measure="freq", phase="intervention", value=4, recorded_at=now - timedelta(days=d))
        w = S.progress_watch(Child.objects.filter(pk=self.kid.pk))
        self.assertEqual(len({g["key"]: g["items"] for g in w["skills"]}["good"]), 1)
        self.assertEqual({g["key"]: g["items"] for g in w["behavior"]}["good"][0]["change"], -60)

    def test_progress_watch_needs_charts(self):
        self.c1.plan = "free"
        self.c1.save()
        self.login("sup")
        self.assertEqual(self.client.get("/progress-watch/").status_code, 402)


class DevelopmentalHistoryTests(Base):
    def test_history_diagnosis_service_and_suggestions(self):
        from datetime import date as d
        from . import history as H
        self.kid.birth_date = d(2020, 1, 15)
        self.kid.save()
        self.login("sup")
        r = self.client.post(f"/children/{self.kid.pk}/history/", {"m_walked": 22, "m_first_word": 20, "regression": "yes",
                                                                  "first_concern_months": 18, "hearing_test": ""})
        self.assertEqual(r.status_code, 302)
        h = DevelopmentalHistory.objects.get(child=self.kid)
        self.assertEqual((h.m_walked, h.updated_by), (22, self.sup))
        self.client.post(f"/children/{self.kid.pk}/diagnoses/new/", {"name": "asd", "date": "2022-03-01", "facility": "مستشفى"})
        self.client.post(f"/children/{self.kid.pk}/services/new/", {"kind": "aba", "start_date": "2022-04-01", "hours_per_week": "10"})
        self.client.post(f"/children/{self.kid.pk}/services/new/", {"kind": "aba", "start_date": "2023-01-01", "hours_per_week": "5"})
        self.client.post(f"/children/{self.kid.pk}/services/new/", {"kind": "school", "start_date": "2021-01-01", "end_date": "2021-12-31"})
        r = self.client.post(f"/children/{self.kid.pk}/services/new/", {"kind": "ot", "start_date": "2024-01-01", "end_date": "2023-01-01"})
        self.assertEqual(r.status_code, 200)  # تاريخ الانتهاء قبل البدء
        sug = " ".join(t for _, t in H.suggestions(self.kid))
        levels = [lv for lv, _ in H.suggestions(self.kid)]
        self.assertIn("alert", levels)  # تراجع
        self.assertIn("المشي دون مساعدة في عمر 22", sug)
        self.assertIn("فحص سمع", sug)
        self.assertIn("أكثر من جهة", sug)  # ABA من جهتين
        self.assertIn("عمر أول تشخيص: 25 شهراً", sug)
        self.assertIn("الفجوة بين ملاحظة القلق والتشخيص: 7", sug)
        self.assertIn("دون سبب موثّق", sug)
        r = self.client.get(f"/children/{self.kid.pk}/?tab=history")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.context["services_now"]), 2)
        self.assertEqual(len(r.context["services_past"]), 1)
        self.assertEqual(r.context["timeline"][0]["text"][:4], "بدء ")

    def test_permissions_and_isolation(self):
        self.login("th")  # الأخصائي يرى ولا يعدّل افتراضياً
        self.assertEqual(self.client.get(f"/children/{self.kid.pk}/?tab=history").status_code, 200)
        self.assertEqual(self.client.post(f"/children/{self.kid.pk}/diagnoses/new/", {"name": "asd"}).status_code, 403)
        self.client.logout()
        self.login("other")
        self.assertEqual(self.client.get(f"/children/{self.kid.pk}/history/").status_code, 404)
        dx = Diagnosis.objects.create(child=self.kid, name="asd")
        self.assertEqual(self.client.post(f"/children/{self.kid.pk}/diagnoses/{dx.pk}/", {"delete": "1"}).status_code, 404)
        self.assertTrue(Diagnosis.objects.filter(pk=dx.pk).exists())


class FamilyTrainingTests(Base):
    def test_assign_goal_parent_practice_and_engagement(self):
        from .models import FamilyEngagement, FamilyGoal
        self.login("th")
        self.client.post(f"/children/{self.kid.pk}/family/goals/", {"action": "add", "title": "طلب الماء بكلمة", "how_to": "انتظر 5 ثوان",
                                                                     "target_per_week": "4", "goal": self.goal.pk})
        fg = FamilyGoal.objects.get()
        self.assertEqual((fg.target_per_week, fg.goal, fg.created_by), (4, self.goal, self.th))
        # تقييم تفاعل الأسرة من الجلسة الحية
        r = self.client.post(f"/api/children/{self.kid.pk}/session/", json.dumps({
            "blocks": [{"goal": self.goal.pk, "phase": "training", "seq": ["+"]}],
            "family": {"rated": True, "attended": True, "participation": 4, "homework": 9, "notes": "جيد"}}), content_type="application/json")
        self.assertTrue(r.json()["ok"])
        e = FamilyEngagement.objects.get()
        self.assertEqual((e.attended, e.participation, e.homework, e.session_id is not None), (True, 4, 5, True))
        # ولي الأمر يرى الهدف ويسجل الممارسة
        self.login("par")
        page = self.client.get(f"/parent/child/{self.kid.pk}/")
        self.assertContains(page, "طلب الماء بكلمة")
        for res in ["ind", "ind", "help"]:
            self.client.post(f"/parent/child/{self.kid.pk}/practice/", {"fg": fg.pk, "result": res})
        self.assertEqual(fg.practices.count(), 3)
        self.assertEqual(self.client.post(f"/parent/child/{self.kid2.pk}/practice/", {"fg": fg.pk}).status_code, 404)
        m = S.family_metrics(self.kid)
        self.assertEqual(m["goals"][0]["adherence"], 75)
        self.assertEqual(m["goals"][0]["independent"], 67)
        self.assertEqual(m["index"], round((80 + 100 + 75) / 3))
        self.login("th")
        self.assertContains(self.client.get(f"/children/{self.kid.pk}/?tab=family"), "مؤشر تفاعل الأسرة")
        # تقييم يدوي وإيقاف الهدف
        self.client.post(f"/children/{self.kid.pk}/family/engagement/", {"date": "2026-12-01", "participation": "2", "homework": "3"})
        self.assertEqual(FamilyEngagement.objects.count(), 2)
        self.client.post(f"/children/{self.kid.pk}/family/goals/", {"action": "toggle", "fg": fg.pk})
        fg.refresh_from_db()
        self.assertFalse(fg.is_active)

    def test_family_training_needs_pro(self):
        self.c1.plan = "free"
        self.c1.save()
        self.login("th")
        self.assertEqual(self.client.post(f"/children/{self.kid.pk}/family/goals/", {"action": "add", "title": "x"}).status_code, 402)
        self.client.post(f"/api/children/{self.kid.pk}/session/", json.dumps({
            "blocks": [], "family": {"rated": True, "participation": 4}}), content_type="application/json")
        from .models import FamilyEngagement
        self.assertFalse(FamilyEngagement.objects.exists())


class PreferenceMethodsTests(Base):
    ITEMS = [{"name": "فقاعات"}, {"name": "كرة"}, {"name": "سيارة"}]

    def setUp(self):
        super().setUp()
        self.c1.plan = "pro"
        self.c1.save()
        self.login("th")

    def save(self, method, data, items=None, **kw):
        body = {"method": method, "items": items or self.ITEMS, "data": data, "category": "leisure"}
        body.update(kw)
        return self.client.post(f"/api/children/{self.kid.pk}/preferences/", json.dumps(body), content_type="application/json")

    def test_mswo_scoring_with_stop(self):
        from . import preferences as PF
        r = self.save("mswo", {"rounds": [{"order": [0, 1, 2]}, {"order": [0, 2, 1]}, {"order": [1], "stopped": True}]})
        self.assertEqual(r.json()["top"], "فقاعات")
        a = PreferenceAssessment.objects.get()
        self.assertEqual((a.method, a.category), ("mswo", "leisure"))
        rows = {x["name"]: x for x in PF.results(a)["rows"]}
        # فقاعات: أُتيحت 4 مرات (مرة في كل جولة + مرة عند التوقف) واختيرت مرتين = 50%
        self.assertEqual(rows["فقاعات"]["pct"], 50)
        self.assertEqual(rows["كرة"]["score"], "3 / 6")
        self.assertEqual(rows["سيارة"]["pct"], 29)

    def test_free_single_and_pr(self):
        from . import preferences as PF
        self.assertTrue(self.save("free", {"secs": [150, 30, 0], "duration": 300}).json()["ok"])
        self.assertTrue(self.save("single", {"trials": [[0, True], [0, True], [1, False], [2, True], [2, False]]}).json()["ok"])
        self.assertTrue(self.save("pr", {"runs": [{"item": 0, "breakpoint": 8}, {"item": 1, "breakpoint": 2}], "task": "قطع"}).json()["ok"])
        res = {a.method: PF.results(a) for a in PreferenceAssessment.objects.all()}
        self.assertEqual(res["free"]["rows"][0]["pct"], 50)
        self.assertEqual(res["single"]["rows"][0]["name"], "فقاعات")
        self.assertEqual(res["pr"]["rows"][0]["score"], "نقطة التوقف 8")
        self.assertEqual(res["pr"]["rows"][1]["pct"], 25)

    def test_invalid_data_rejected(self):
        self.assertEqual(self.save("mswo", {"rounds": []}).status_code, 400)
        self.assertEqual(self.save("free", {"secs": [1], "duration": 0}).status_code, 400)
        self.assertEqual(self.save("raisd", {}).status_code, 400)
        self.assertEqual(self.save("mswo", {"rounds": [{"order": [9, 9]}]}).status_code, 400)
        self.assertFalse(PreferenceAssessment.objects.exists())

    def test_paired_still_works_and_pages_render(self):
        r = self.client.post(f"/api/children/{self.kid.pk}/preferences/", json.dumps(
            {"items": self.ITEMS, "trials": [[0, 1, 0], [1, 2, 2], [0, 2, 0]]}), content_type="application/json")
        self.assertTrue(r.json()["ok"])
        self.assertEqual(PreferenceAssessment.objects.get().method, "paired")
        for m in ("", "?method=mswo", "?method=brief", "?method=free", "?method=single", "?method=pr", "?method=paired", "?method=raisd"):
            self.assertEqual(self.client.get(f"/children/{self.kid.pk}/preferences/new/{m}").status_code, 200, m)
        self.assertEqual(self.client.get(f"/children/{self.kid.pk}/?tab=prefs").status_code, 200)

    def test_raisd_by_staff_then_mswo_prefill_and_by_parent(self):
        r = self.client.post(f"/children/{self.kid.pk}/preferences/new/?method=raisd", {"edible": "تمر", "toys": "سيارات", "top1": "سيارة", "top2": "فقاعات"})
        self.assertEqual(r.status_code, 302)
        a = PreferenceAssessment.objects.get(method="raisd")
        self.assertEqual(a.data["top"], ["سيارة", "فقاعات"])
        r = self.client.get(f"/children/{self.kid.pk}/preferences/new/?method=mswo&from={a.pk}")
        self.assertEqual([i["name"] for i in r.context["last_items"]], ["سيارة", "فقاعات"])
        self.assertIsNotNone(S.preference_due(self.kid))  # المقابلة لا تُحسب تقييماً مباشراً
        self.client.logout()
        self.login("par")
        r = self.client.post(f"/parent/child/{self.kid.pk}/preferences/", {"activities": "الحديقة", "top1": "مرجيحة"})
        self.assertEqual(r.status_code, 302)
        p = PreferenceAssessment.objects.filter(method="raisd", created_by=self.parent).get()
        self.assertTrue(p.data["by_parent"])
        self.assertEqual(self.client.post(f"/parent/child/{self.kid2.pk}/preferences/", {"top1": "x"}).status_code, 404)

    def test_arabic_counts(self):
        from .arabic import months, years
        self.assertEqual([months(9), months(12), months(2), years(5)], ["9 أشهر", "12 شهراً", "شهران", "5 سنوات"])


class SupervisorToolsTests(Base):
    def test_ioa_overview_page_and_menu(self):
        from .models import IOARecord, Session
        for _ in range(4):
            Session.objects.create(child=self.kid, therapist=self.th)
        IOARecord.objects.create(child=self.kid, kind="total", behavior="صراخ", primary_observer=self.th, secondary_observer=self.sup, agreement=70)
        o = S.ioa_overview([self.kid], 30)
        row = o["rows"][0]
        self.assertEqual((row["sessions"], row["n"], row["coverage"], row["status"]), (4, 1, 25, "اتفاق منخفض"))
        self.assertEqual(o["below_n"], 1)
        self.login("sup")
        page = self.client.get("/supervision/ioa/?days=90")
        self.assertContains(page, "أدوات المشرف")
        self.assertContains(page, "اتفاق منخفض")
        # الأخصائي لا يرى أدوات المشرف
        self.login("th")
        self.assertEqual(self.client.get("/supervision/ioa/").status_code, 403)
        self.assertNotContains(self.client.get("/children/"), "أدوات المشرف")


class SupervisorReviewTests(Base):
    def test_reviews_approve_and_return_with_notification(self):
        from .models import Notification
        rep = MonthlyReport.objects.create(child=self.kid, month=timezone.localdate().replace(day=1), content="نص", created_by=self.th)
        plan = BehaviorPlan.objects.create(child=self.kid, behavior="الصراخ", updated_by=self.th)
        self.login("th")
        self.assertEqual(self.client.get("/supervision/reviews/").status_code, 403)
        self.login("sup")
        page = self.client.get("/supervision/reviews/")
        self.assertContains(page, "الصراخ")
        self.assertContains(page, "بانتظار الاعتماد")
        self.client.post("/supervision/reviews/", {"kind": "report", "id": rep.pk, "action": "approve"})
        rep.refresh_from_db()
        self.assertEqual((rep.status, rep.approved_by), ("approved", self.sup))
        self.client.post("/supervision/reviews/", {"kind": "bip", "id": plan.pk, "action": "return", "note": "أضف خطة الأزمات"})
        plan.refresh_from_db()
        self.assertEqual(plan.status, "draft")
        n = Notification.objects.filter(user=self.th)
        self.assertEqual(n.count(), 2)
        self.assertTrue(any("أضف خطة الأزمات" in x.text for x in n))
        self.login("th")
        self.assertContains(self.client.get("/children/"), "nbadge")
        self.client.get("/notifications/")
        self.assertFalse(Notification.objects.filter(user=self.th, read_at__isnull=True).exists())


class MaintenanceProbeTests(Base):
    def test_due_probes_and_failed_probe_reopens_goal(self):
        from .models import GoalProbe
        today = timezone.localdate()
        self.goal.status, self.goal.mastered_at, self.goal.phase = "mastered", today - timedelta(days=15), "maintenance"
        self.goal.save()
        d = S.probes_due([self.kid])
        self.assertEqual([x["kind"] for x in d["due"]], ["m2w"])
        self.assertEqual(d["gen_missing"], [self.goal])
        self.login("th")
        self.assertContains(self.client.get("/supervision/maintenance/"), "احتفاظ بعد أسبوعين")
        self.client.post(f"/goals/{self.goal.pk}/probe/", {"kind": "m2w", "correct": "9", "total": "10"})
        self.assertTrue(GoalProbe.objects.get().passed)
        self.assertEqual(S.probes_due([self.kid])["due"], [])
        self.client.post(f"/goals/{self.goal.pk}/probe/", {"kind": "gen", "correct": "3", "total": "10", "dimension": "person", "reopen": "on"})
        self.goal.refresh_from_db()
        self.assertEqual((self.goal.status, self.goal.phase), ("active", "training"))
        self.assertEqual(self.client.post(f"/goals/{self.goal.pk}/probe/", {"kind": "m1m", "correct": "5", "total": "3"}).status_code, 302)
        self.assertEqual(GoalProbe.objects.count(), 2)


    def test_live_session_records_probe_and_alerts(self):
        from django.core.cache import cache
        from .models import GoalProbe, Notification
        cache.clear()
        today = timezone.localdate()
        self.goal.status, self.goal.mastered_at, self.goal.phase = "mastered", today - timedelta(days=31), "maintenance"
        self.goal.save()
        self.login("th")
        self.client.get("/children/")
        n = Notification.objects.filter(user=self.th, url__contains="probe=m2w")
        self.assertEqual(n.count(), 1)
        self.client.get("/children/")
        self.assertEqual(Notification.objects.filter(user=self.th, url__contains="probe=").count(), 1)
        r = self.client.get(f"/children/{self.kid.pk}/live/")
        self.assertContains(r, '"due": "m2w"')
        url = f"/api/children/{self.kid.pk}/session/"
        body = {"location": "center", "blocks": [{"goal": self.goal.pk, "phase": "maintenance", "seq": ["+"] * 9 + ["-"], "probe": "m2w"}]}
        j = self.client.post(url, json.dumps(body), content_type="application/json").json()
        self.assertTrue(j["ok"])
        p = GoalProbe.objects.get()
        self.assertEqual((p.kind, p.total, p.passed, p.session_id), ("m2w", 10, True, j["session"]))
        body = {"location": "center", "blocks": [{"goal": self.goal.pk, "phase": "maintenance", "seq": ["+", "-", "-", "-"], "probe": "gen:place"}]}
        j = self.client.post(url, json.dumps(body), content_type="application/json").json()
        self.assertFalse(j["probes"][0]["passed"])
        self.assertTrue(Notification.objects.filter(user=self.sup, text__startswith="تراجع").exists())
        # تعديل الجلسة لا يكرر الاختبار
        body["session"] = j["session"]
        self.client.post(url, json.dumps(body), content_type="application/json")
        self.assertEqual(GoalProbe.objects.filter(kind="gen").count(), 1)
        st = S.probe_status(self.goal)
        self.assertEqual([d["state"] for d in st["dims"]][:2], ["", "failed"])
        self.assertEqual(st["due"]["kind"], "m1m")
        # هدف غير متقن: لا يُسجَّل اختبار
        g2 = Goal.objects.create(child=self.kid, title="هدف 2", phase="training")
        self.client.post(url, json.dumps({"blocks": [{"goal": g2.pk, "seq": ["+"], "probe": "m2w"}]}), content_type="application/json")
        self.assertFalse(GoalProbe.objects.filter(goal=g2).exists())


class CompetencyTests(Base):
    def test_assessment_notifies_and_staff_acknowledges(self):
        from .models import CompetencyAssessment, Notification
        self.assertEqual(S.competency_score({"m1": 3, "m2": 2, "m3": 0, "s1": 1}), round(6 * 100 / 9, 1))
        self.login("sup")
        self.assertContains(self.client.get("/supervision/competency/"), self.th.name)
        r = self.client.post(f"/supervision/competency/{self.th.pk}/new/", {"m1": "3", "m2": "3", "s1": "2", "needs": "التلقين"})
        a = CompetencyAssessment.objects.get()
        self.assertEqual((a.staff, a.assessor, a.pct), (self.th, self.sup, round(8 * 100 / 9, 1)))
        self.assertRedirects(r, f"/competency/{a.pk}/", fetch_redirect_response=False)
        self.assertTrue(Notification.objects.filter(user=self.th, url=f"/competency/{a.pk}/").exists())
        # زميل آخر لا يرى التقييم
        self.login("th2")
        self.assertEqual(self.client.get(f"/competency/{a.pk}/").status_code, 403)
        self.login("th")
        self.assertEqual(self.client.get("/supervision/competency/").status_code, 403)
        self.assertContains(self.client.get("/my/competency/"), "اطّلع الآن")
        self.client.post(f"/competency/{a.pk}/", {"comment": "شكراً"})
        a.refresh_from_db()
        self.assertIsNotNone(a.acknowledged_at)
        self.assertTrue(Notification.objects.filter(user=self.sup).exists())


class CompetencyFrameworkTests(Base):
    def test_custom_items_and_levels_keep_old_assessments(self):
        from .models import CompetencyAssessment
        self.login("sup")
        self.client.post(f"/supervision/competency/{self.th.pk}/new/", {"m1": "3", "m2": "1"})
        old = CompetencyAssessment.objects.get()
        first_text = S.COMPETENCIES[0][1][0][1]
        # مركز يغيّر البنود إلى مجالين ودرجات من 1 إلى 4
        r = self.client.post("/supervision/competency/settings/", {
            "dname": ["القياس", "التواصل", ""], "ditems": [first_text + "\nبند قياس جديد", "يشرح للأسرة الواجب المنزلي", ""],
            "lval": ["4", "3", "2", "1", "0", ""], "llabel": ["ممتاز", "جيد", "مقبول", "ضعيف", "لم يُلاحظ", ""], "high": "85", "mid": "70"})
        self.assertRedirects(r, "/supervision/competency/settings/", fetch_redirect_response=False)
        fw = S.center_framework(self.c1)
        self.assertEqual(len(fw["domains"]), 2)
        self.assertEqual(fw["domains"][0]["items"][0]["k"], "m1")  # البند الذي لم يتغير نصه يحتفظ بمفتاحه
        self.assertEqual(S.fw_max(fw), 4)
        page = self.client.get(f"/supervision/competency/{self.th.pk}/new/")
        self.assertContains(page, "ممتاز")
        self.assertContains(page, "يشرح للأسرة الواجب المنزلي")
        keys = S.fw_items(fw)
        new_key = [k for k, t in keys.items() if t == "يشرح للأسرة الواجب المنزلي"][0]
        self.client.post(f"/supervision/competency/{self.th.pk}/new/", {"m1": "4", new_key: "2", "date": "2026-12-20"})
        a = CompetencyAssessment.objects.exclude(pk=old.pk).get()
        self.assertEqual(a.pct, round(6 * 100 / 8, 1))
        self.assertEqual(S.competency_level(a.pct, a.framework), ("كفء", "p"))
        det = self.client.get(f"/competency/{a.pk}/")
        self.assertContains(det, "comp-data")
        self.assertContains(det, "↑")  # m1 تحسن من 3 إلى 4
        # التقييم القديم يبقى ببنوده الافتراضية
        self.assertContains(self.client.get(f"/competency/{old.pk}/"), S.COMPETENCIES[4][1][0][1])
        self.assertContains(self.client.get("/supervision/competency/"), "team-data")
        self.client.post("/supervision/competency/settings/", {"action": "reset"})
        self.assertEqual(len(S.center_framework(self.c1)["domains"]), 5)
        bad = self.client.post("/supervision/competency/settings/", {"dname": ["x"], "ditems": ["y"], "lval": ["0"], "llabel": ["لا"]})
        self.assertEqual(bad.status_code, 200)


class PasswordResetTests(Base):
    def setUp(self):
        super().setUp()
        from django.core.cache import cache
        cache.clear()
        self.th.email = "th@example.com"
        self.th.phone = "0501234567"
        self.th.save()

    def _link(self):
        import re
        from django.core import mail
        self.assertEqual(len(mail.outbox), 1)
        m = re.search(r"https?://[^/]+(/password-reset/[^\s]+/)", mail.outbox[0].body)
        self.assertIsNotNone(m)
        return m.group(1)

    def test_login_page_links_to_reset(self):
        r = self.client.get("/login/")
        self.assertContains(r, "/password-reset/")

    def test_request_by_email_phone_or_username_sends_link(self):
        from django.core import mail
        for ident in ["TH@example.com", "966501234567", "th"]:
            mail.outbox.clear()
            r = self.client.post("/password-reset/", {"ident": ident})
            self.assertRedirects(r, "/password-reset/sent/")
            self.assertEqual(len(mail.outbox), 1, ident)
            self.assertEqual(mail.outbox[0].to, ["th@example.com"])

    def test_unknown_or_no_email_gives_same_answer(self):
        from django.core import mail
        r = self.client.post("/password-reset/", {"ident": "nobody@example.com"})
        self.assertRedirects(r, "/password-reset/sent/")
        r = self.client.post("/password-reset/", {"ident": "th2"})  # بلا بريد
        self.assertRedirects(r, "/password-reset/sent/")
        self.assertEqual(len(mail.outbox), 0)

    def test_inactive_user_gets_nothing(self):
        from django.core import mail
        self.th.is_active = False
        self.th.save()
        self.client.post("/password-reset/", {"ident": "th@example.com"})
        self.assertEqual(len(mail.outbox), 0)

    def test_full_reset_flow_and_link_single_use(self):
        self.client.post("/password-reset/", {"ident": "th@example.com"})
        link = self._link()
        r = self.client.get(link)
        self.assertEqual(r.status_code, 302)  # يحوّل إلى set-password
        set_url = r["Location"]
        new = "Brand-New-Pass-987"
        r = self.client.post(set_url, {"new_password1": new, "new_password2": new})
        self.assertRedirects(r, "/password-reset/complete/")
        self.th.refresh_from_db()
        self.assertTrue(self.th.check_password(new))
        self.assertFalse(self.client.session.get("_auth_user_id"))  # لا دخول تلقائي
        r = self.client.get(link, follow=True)
        self.assertContains(r, "الرابط غير صالح")
        from .models import AuditLog
        self.assertTrue(AuditLog.objects.filter(user=self.th, action="password_reset").exists())

    def test_weak_password_rejected(self):
        self.client.post("/password-reset/", {"ident": "th"})
        r = self.client.get(self._link())
        r = self.client.post(r["Location"], {"new_password1": "123", "new_password2": "123"})
        self.assertEqual(r.status_code, 200)
        self.th.refresh_from_db()
        self.assertTrue(self.th.check_password(PW))

    def test_rate_limit(self):
        from django.core import mail
        for _ in range(8):
            self.client.post("/password-reset/", {"ident": "th"})
        self.assertEqual(len(mail.outbox), 5)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.console.EmailBackend", EMAIL_HOST="")
    def test_no_mail_server_sends_nothing(self):
        r = self.client.post("/password-reset/", {"ident": "th"})
        self.assertRedirects(r, "/password-reset/sent/")
        from .models import AuditLog
        self.assertFalse(AuditLog.objects.filter(action="password_reset_request").exists())

    def test_logged_in_user_goes_to_change(self):
        self.client.force_login(self.th)
        r = self.client.get("/password-reset/")
        self.assertRedirects(r, "/password/", fetch_redirect_response=False)


class ResponsiveLayoutTests(Base):
    def test_base_has_mobile_nav_and_table_wrapper(self):
        self.client.force_login(self.th)
        r = self.client.get("/children/")
        self.assertContains(r, 'id="navbtn"')
        self.assertContains(r, 'id="navback"')
        self.assertContains(r, "wrapTables")
        self.assertContains(r, "viewport-fit=cover")


class ChildTransferTests(Base):
    def setUp(self):
        super().setUp()
        from datetime import date as _d
        from .models import Assessment, BehaviorPlan, Diagnosis, IEP, Session
        self.kid.birth_date = _d(2020, 5, 1)
        self.kid.guardian_phone = "0551112222"
        self.kid.save()
        self.iep = IEP.objects.create(child=self.kid)
        self.goal = Goal.objects.create(child=self.kid, iep=self.iep, title="يطلب بالإشارة")
        s = Session.objects.create(child=self.kid, therapist=self.th)
        TrialRecord.objects.create(session=s, goal=self.goal, phase="training", correct=3, incorrect=1)
        BehaviorPlan.objects.create(child=self.kid, behavior="ضرب", status="approved")
        Diagnosis.objects.create(child=self.kid, name="asd")
        self.new_admin = self.other  # مدير المركز 2

    def _request(self):
        self.client.force_login(self.new_admin)
        r = self.client.post("/children/transfers/", {"phone": "966551112222", "birth_date": "2020-05-01"})
        from .models import ChildTransfer
        tr = ChildTransfer.objects.get(from_child=self.kid)
        self.assertRedirects(r, f"/children/transfers/{tr.pk}/send/")
        r = self.client.post(f"/children/transfers/{tr.pk}/send/", {"via": "link"})
        import re
        token = re.search(r"/transfer/([^/\"']+)/", r.content.decode()).group(1)
        self.client.logout()
        return tr, token

    def test_no_match_reveals_nothing(self):
        self.client.force_login(self.new_admin)
        r = self.client.post("/children/transfers/", {"phone": "0551112222", "birth_date": "2019-01-01"}, follow=True)
        self.assertContains(r, "لم نجد ملفاً مطابقاً")
        from .models import ChildTransfer
        self.assertFalse(ChildTransfer.objects.exists())

    def test_same_center_cannot_request(self):
        self.client.force_login(User.objects.create_user("adm1", password=PW, role="center_admin", center=self.c1))
        r = self.client.post("/children/transfers/", {"phone": "0551112222", "birth_date": "2020-05-01"}, follow=True)
        self.assertContains(r, "لم نجد ملفاً مطابقاً")

    def test_accept_copies_chosen_sections_and_archives_old(self):
        tr, token = self._request()
        r = self.client.post(f"/transfer/{token}/", {"digits": "2222", "consent": "1", "decision": "accept",
                                                    "sections": ["history", "goals", "sessions", "behavior"]})
        self.assertContains(r, "تم نقل الملف")
        tr.refresh_from_db()
        new = tr.new_child
        self.assertEqual(new.center, self.c2)
        self.assertEqual(new.goals.count(), self.kid.goals.count())
        self.assertEqual(TrialRecord.objects.filter(goal__child=new).count(), TrialRecord.objects.filter(goal__child=self.kid).count())
        self.assertTrue(new.goals.filter(title="يطلب بالإشارة").exists())
        self.assertEqual(new.diagnoses.count(), 1)
        self.assertEqual(new.behavior_plans.get().status, "draft")
        self.assertEqual(new.assessments.count(), 0)  # لم يُختر
        self.assertIn(self.parent, new.parents.all())
        self.kid.refresh_from_db()
        self.assertFalse(self.kid.is_active)
        self.assertEqual(self.kid.transferred_to, self.c2)
        self.assertTrue(self.kid.goals.filter(title="يطلب بالإشارة").exists())  # الأصل باقٍ
        self.parent.refresh_from_db()
        self.assertEqual(self.parent.center, self.c2)
        # المركز القديم: قراءة فقط
        self.client.force_login(self.sup)
        self.assertEqual(self.client.get(f"/children/{self.kid.pk}/").status_code, 200)
        r = self.client.post(f"/children/{self.kid.pk}/edit/", {"name": "x"})
        self.assertEqual(r.status_code, 404)
        # الرابط لا يُستخدم مرتين
        self.client.logout()
        self.assertIn(self.client.get(f"/transfer/{token}/").status_code, (404, 410))

    def test_wrong_digits_then_lock(self):
        tr, token = self._request()
        for _ in range(5):
            self.client.post(f"/transfer/{token}/", {"digits": "0000", "consent": "1", "decision": "accept"})
        tr.refresh_from_db()
        self.assertEqual(tr.status, "locked")
        self.kid.refresh_from_db()
        self.assertTrue(self.kid.is_active)

    def test_decline(self):
        tr, token = self._request()
        r = self.client.post(f"/transfer/{token}/", {"digits": "2222", "decision": "decline"})
        self.assertContains(r, "رُفض الطلب")
        tr.refresh_from_db()
        self.assertEqual(tr.status, "declined")
        self.assertIsNone(tr.new_child)

    def test_other_center_cannot_see_requests(self):
        tr, _ = self._request()
        self.client.force_login(self.sup)  # من المركز القديم
        self.assertEqual(self.client.get(f"/children/transfers/{tr.pk}/send/").status_code, 404)


class ChildShareTests(ChildTransferTests):
    """المشاركة: ملف واحد يعمل عليه مركزان، يبدؤها المركز أو ولي الأمر برمز المركز."""

    def _share_via_link(self):
        self.client.force_login(self.new_admin)
        self.client.post("/children/transfers/", {"phone": "0551112222", "birth_date": "2020-05-01", "mode": "share"})
        from .models import ChildTransfer
        tr = ChildTransfer.objects.get(from_child=self.kid, mode="share")
        r = self.client.post(f"/children/transfers/{tr.pk}/send/", {"via": "link"})
        import re
        token = re.search(r"/transfer/([^/\"']+)/", r.content.decode()).group(1)
        self.client.logout()
        r = self.client.post(f"/transfer/{token}/", {"digits": "2222", "consent": "1", "decision": "accept"})
        self.assertContains(r, "تمت المشاركة")
        return tr

    def test_center_share_gives_partner_same_file(self):
        self._share_via_link()
        from .models import ChildShare
        self.assertTrue(ChildShare.objects.filter(child=self.kid, center=self.c2, is_active=True).exists())
        self.kid.refresh_from_db()
        self.assertTrue(self.kid.is_active)
        self.assertEqual(self.kid.center, self.c1)  # يبقى في مركزه
        self.client.force_login(self.new_admin)
        r = self.client.get("/children/")
        self.assertContains(r, "مشترك من")
        self.assertEqual(self.client.get(f"/children/{self.kid.pk}/").status_code, 200)
        # الشريك يسجل على نفس الملف
        r = self.client.post(f"/children/{self.kid.pk}/share/therapists/", {"therapists": [self.new_admin.pk]})
        self.assertIn(self.new_admin, self.kid.therapists.all())
        # لكن لا يعدّل البيانات الأساسية
        self.assertEqual(self.client.post(f"/children/{self.kid.pk}/edit/", {"name": "x"}).status_code, 403)
        # تعديل المركز الأصلي لا يحذف أخصائيي الشريك
        self.client.force_login(User.objects.create_user("adm1", password=PW, role="center_admin", center=self.c1))
        self.client.post(f"/children/{self.kid.pk}/edit/", {"name": "طفل", "therapists": [self.th.pk], "is_active": "on"})
        self.assertIn(self.new_admin, self.kid.therapists.all())

    def test_partner_ends_share(self):
        self._share_via_link()
        self.client.force_login(self.new_admin)
        self.client.post(f"/children/{self.kid.pk}/share/end/")
        self.assertEqual(self.client.get(f"/children/{self.kid.pk}/").status_code, 404)

    def test_parent_shares_with_code_and_center_accepts(self):
        from . import transfer as T
        from .models import ChildTransfer
        code = T.center_code(self.c2)
        self.client.force_login(self.parent)
        r = self.client.post(f"/parent/child/{self.kid.pk}/move/", {"code": code.lower(), "mode": "share", "consent": "1"})
        self.assertEqual(r.status_code, 302)
        tr = ChildTransfer.objects.get(from_child=self.kid, by_parent=True)
        self.assertEqual(tr.status, "awaiting")
        self.client.force_login(self.new_admin)
        self.assertContains(self.client.get("/children/transfers/"), "بانتظار قبولكم")
        self.client.post(f"/children/transfers/{tr.pk}/decide/", {"decision": "accept"})
        self.assertEqual(self.client.get(f"/children/{self.kid.pk}/").status_code, 200)
        # ولي الأمر يوقف المشاركة
        sh = self.kid.shares.get()
        self.client.force_login(self.parent)
        self.client.post(f"/parent/child/{self.kid.pk}/share/{sh.pk}/end/")
        self.client.force_login(self.new_admin)
        self.assertEqual(self.client.get(f"/children/{self.kid.pk}/").status_code, 404)

    def test_parent_transfer_with_code(self):
        from . import transfer as T
        from .models import ChildTransfer
        code = T.center_code(self.c2)
        self.client.force_login(self.parent)
        self.client.post(f"/parent/child/{self.kid.pk}/move/", {"code": code, "mode": "transfer", "consent": "1", "sections": ["goals"]})
        tr = ChildTransfer.objects.get(from_child=self.kid, by_parent=True)
        self.client.force_login(self.new_admin)
        r = self.client.post(f"/children/transfers/{tr.pk}/decide/", {"decision": "accept"})
        tr.refresh_from_db()
        self.assertEqual(tr.status, "accepted")
        self.assertEqual(tr.new_child.center, self.c2)
        self.assertTrue(tr.new_child.goals.exists())
        self.assertFalse(tr.new_child.diagnoses.exists())

    def test_wrong_code_and_other_parent(self):
        self.client.force_login(self.parent)
        r = self.client.post(f"/parent/child/{self.kid.pk}/move/", {"code": "AB-ZZZZZ", "mode": "share", "consent": "1"})
        self.assertContains(r, "رمز المركز غير صحيح", status_code=400)
        other = User.objects.create_user("par2", password=PW, role="parent", center=self.c1)
        self.client.force_login(other)
        self.assertEqual(self.client.get(f"/parent/child/{self.kid.pk}/move/").status_code, 404)

    def test_shared_child_counts_in_partner_limit(self):
        from .access import active_children_count
        before = active_children_count(self.c2)
        self._share_via_link()
        self.assertEqual(active_children_count(self.c2), before + 1)


class DecisionRulesTests(Base):
    def pts(self, goal, rows, phase="training", start_days=None):
        """rows: [(correct, incorrect, prompted_correct, prompted_incorrect), ...] جلسة لكل صف."""
        from .models import Session
        n = len(rows)
        base = timezone.now() - timedelta(days=start_days if start_days is not None else n)
        for i, (c, inc, pc, pi) in enumerate(rows):
            at = base + timedelta(days=i)
            s = Session.objects.create(child=goal.child, therapist=self.th, started_at=at, ended_at=at + timedelta(minutes=45))
            TrialRecord.objects.create(session=s, goal=goal, phase=phase, correct=c, incorrect=inc, prompted_correct=pc,
                                       prompted_incorrect=pi, recorded_at=at)

    def codes(self, goal):
        from . import decisions as D
        goal.refresh_from_db()
        return [d["code"] for d in D.goal_decisions(goal)]

    def test_stable_baseline_suggests_training(self):
        g = Goal.objects.create(child=self.kid, title="خط أساس", phase="baseline")
        self.pts(g, [(2, 8, 0, 0), (3, 7, 0, 0), (2, 8, 0, 0)], phase="baseline")
        from . import decisions as D
        d = D.goal_decisions(g)[0]
        self.assertEqual(d["code"], "start_training")
        self.assertEqual(d["action"]["phase"], "training")

    def test_baseline_already_known(self):
        g = Goal.objects.create(child=self.kid, title="يعرفها", phase="baseline")
        self.pts(g, [(9, 1, 0, 0)] * 3, phase="baseline")
        self.assertIn("baseline_known", self.codes(g))

    def test_mastery_suggests_maintenance(self):
        self.pts(self.goal, [(5, 5, 0, 0), (9, 1, 0, 0), (9, 1, 0, 0), (10, 0, 0, 0)])
        self.assertEqual(self.codes(self.goal)[0], "mastered")

    def test_prompt_dependence(self):
        self.pts(self.goal, [(2, 1, 7, 0)] * 3)
        self.assertIn("prompt_dependence", self.codes(self.goal))

    def test_weak_prompt(self):
        self.pts(self.goal, [(2, 2, 3, 3)] * 3)
        self.assertIn("prompt_weak", self.codes(self.goal))

    def test_no_progress(self):
        self.pts(self.goal, [(3, 7, 0, 0), (3, 7, 0, 0), (4, 6, 0, 0), (3, 7, 0, 0), (3, 7, 0, 0)])
        self.assertIn("no_progress", self.codes(self.goal))

    def test_declining(self):
        self.pts(self.goal, [(7, 3, 0, 0), (7, 3, 0, 0), (7, 3, 0, 0), (4, 6, 0, 0), (4, 6, 0, 0), (4, 6, 0, 0)])
        self.assertIn("declining", self.codes(self.goal))

    def test_improving(self):
        self.pts(self.goal, [(2, 8, 0, 0), (4, 6, 0, 0), (5, 5, 0, 0), (6, 4, 0, 0)])
        self.assertEqual(self.codes(self.goal), ["improving"])

    def test_stale_goal(self):
        self.pts(self.goal, [(5, 5, 0, 0)], start_days=20)
        self.assertIn("stale", self.codes(self.goal))

    def test_mastered_goal_has_no_suggestions(self):
        self.goal.status = "mastered"
        self.goal.save()
        self.pts(self.goal, [(2, 8, 0, 0)] * 5)
        self.assertEqual(self.codes(self.goal), [])

    def test_maintenance_drop_suggests_retraining(self):
        g = Goal.objects.create(child=self.kid, title="محافظة", phase="maintenance")
        self.pts(g, [(4, 6, 0, 0)], phase="maintenance")
        self.assertEqual(self.codes(g), ["maintenance_drop"])

    def test_decisions_page_and_apply_action(self):
        self.pts(self.goal, [(9, 1, 0, 0)] * 3)
        self.login("th")
        r = self.client.get("/supervision/decisions/")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "حقق معيار الإتقان")
        r = self.client.post(f"/goals/{self.goal.pk}/", {"action": "master", "next": "/supervision/decisions/"})
        self.assertRedirects(r, "/supervision/decisions/", fetch_redirect_response=False)
        self.goal.refresh_from_db()
        self.assertEqual((self.goal.status, self.goal.phase), ("mastered", "maintenance"))

    def test_goal_update_ignores_external_next(self):
        self.login("th")
        r = self.client.post(f"/goals/{self.goal.pk}/", {"action": "pause", "next": "//evil.example/"})
        self.assertTrue(r["Location"].startswith(f"/children/{self.kid.pk}/"))

    def test_skills_tab_shows_decision(self):
        self.pts(self.goal, [(2, 1, 7, 0)] * 3)
        self.login("th")
        r = self.client.get(f"/children/{self.kid.pk}/?tab=skills")
        self.assertContains(r, "يعتمد على التلقين")


class SessionNoteTests(Base):
    def make_session(self):
        from .models import Session
        s = Session.objects.create(child=self.kid, therapist=self.th, notes="تعاون جيد", ended_at=timezone.now())
        TrialRecord.objects.create(session=s, goal=self.goal, phase="training", correct=6, incorrect=2, prompted_correct=2)
        BehaviorRecord.objects.create(child=self.kid, behavior="صراخ", measure="freq", value=3, session=s, recorded_by=self.th)
        return s

    def test_draft_contains_session_data(self):
        from . import session_notes as N
        s = self.make_session()
        txt = N.draft_note(s)
        for part in ("هدف", "صحيح مستقل 6 (60%)", "صحيح بتلقين 2", "صراخ", "تعاون جيد", "توصيات للجلسة القادمة"):
            self.assertIn(part, txt)

    def test_note_flow_save_final_and_reopen(self):
        from .models import SessionNote
        s = self.make_session()
        url = f"/children/{self.kid.pk}/sessions/{s.pk}/note/"
        self.login("th")
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "صحيح مستقل 6")
        self.client.post(url, {"action": "save", "text": "نص معدّل"})
        self.assertEqual(SessionNote.objects.get(session=s).text, "نص معدّل")
        self.client.post(url, {"action": "final", "text": "نص نهائي"})
        n = SessionNote.objects.get(session=s)
        self.assertEqual((n.status, n.text, n.finalized_by_id), ("final", "نص نهائي", self.th.pk))
        self.assertEqual(self.client.post(url, {"action": "save", "text": "تغيير"}).status_code, 403)
        self.login("sup")
        self.client.post(url, {"action": "reopen"})
        self.assertEqual(SessionNote.objects.get(session=s).status, "draft")
        self.assertEqual(self.client.get(url + "print/").status_code, 200)

    def test_regen_replaces_text(self):
        from .models import SessionNote
        s = self.make_session()
        url = f"/children/{self.kid.pk}/sessions/{s.pk}/note/"
        self.login("th")
        self.client.post(url, {"action": "save", "text": "قديم"})
        self.client.post(url, {"action": "regen"})
        self.assertIn("صحيح مستقل 6", SessionNote.objects.get(session=s).text)

    def test_other_center_and_unassigned_blocked(self):
        s = self.make_session()
        url = f"/children/{self.kid.pk}/sessions/{s.pk}/note/"
        self.login("other")
        self.assertEqual(self.client.get(url).status_code, 404)
        self.login("th2")
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_free_plan_has_no_notes(self):
        self.c1.plan = "free"
        self.c1.save()
        s = self.make_session()
        self.login("th")
        r = self.client.get(f"/children/{self.kid.pk}/sessions/{s.pk}/note/")
        self.assertNotContains(r, "صحيح مستقل 6", status_code=r.status_code)


class StaffInviteTests(Base):
    def setUp(self):
        super().setUp()
        self.admin = User.objects.create_user("adm", password=PW, role="center_admin", center=self.c1)

    def invite(self, **kw):
        data = {"name": "سارة", "email": "sara@example.com", "role": "therapist", "via": "link"}
        data.update(kw)
        self.login("adm")
        r = self.client.post("/staff/invites/", data)
        self.assertEqual(r.status_code, 200)
        from .models import StaffInvite
        return StaffInvite.objects.latest("id"), r.context["link"]

    def test_invite_and_accept_creates_staff_account(self):
        from .models import Notification
        inv, link = self.invite()
        path = link.split("testserver")[-1]
        self.client.logout()
        self.assertContains(self.client.get(path), "سارة")
        r = self.client.post(path, {"username": "sara1", "password1": PW, "password2": PW})
        self.assertRedirects(r, "/", fetch_redirect_response=False)
        u = User.objects.get(username="sara1")
        self.assertEqual((u.role, u.center_id, u.email, u.display_name), ("therapist", self.c1.pk, "sara@example.com", "سارة"))
        inv.refresh_from_db()
        self.assertEqual((inv.status, inv.user_id, inv.token_hash), ("accepted", u.pk, ""))
        self.assertTrue(Notification.objects.filter(user=self.admin, text__contains="سارة").exists())
        self.client.logout()
        self.assertEqual(self.client.get(path).status_code, 404)  # الرابط لمرة واحدة

    def test_phone_digits_required_and_lock(self):
        inv, link = self.invite(email="", phone="0551234567", via="whatsapp")
        path = link.split("testserver")[-1]
        self.client.logout()
        r = self.client.post(path, {"digits": "0000", "username": "x_user", "password1": PW, "password2": PW})
        self.assertEqual(r.status_code, 400)
        self.assertFalse(User.objects.filter(username="x_user").exists())
        for _ in range(4):
            self.client.post(path, {"digits": "0000", "username": "x_user", "password1": PW, "password2": PW})
        inv.refresh_from_db()
        self.assertEqual(inv.status, "revoked")
        inv2, link2 = self.invite(email="", phone="0551234567", via="whatsapp")
        self.client.logout()
        self.client.post(link2.split("testserver")[-1], {"digits": "4567", "username": "x_user", "password1": PW, "password2": PW})
        self.assertEqual(User.objects.get(username="x_user").phone, "966551234567")

    def test_resend_invalidates_old_link(self):
        inv, link = self.invite()
        r = self.client.post(f"/staff/invites/{inv.pk}/send/", {"via": "link"})
        new = r.context["link"]
        self.assertNotEqual(link, new)
        self.client.logout()
        self.assertEqual(self.client.get(link.split("testserver")[-1]).status_code, 404)
        self.assertEqual(self.client.get(new.split("testserver")[-1]).status_code, 200)

    def test_revoke(self):
        inv, link = self.invite()
        self.client.post(f"/staff/invites/{inv.pk}/revoke/")
        self.client.logout()
        self.assertEqual(self.client.get(link.split("testserver")[-1]).status_code, 410)

    def test_duplicate_username_and_weak_password(self):
        inv, link = self.invite()
        path = link.split("testserver")[-1]
        self.client.logout()
        r = self.client.post(path, {"username": "SUP", "password1": PW, "password2": PW})
        self.assertContains(r, "مستخدم من قبل", status_code=400)
        r = self.client.post(path, {"username": "newone", "password1": "123", "password2": "123"})
        self.assertEqual(r.status_code, 400)
        self.assertFalse(User.objects.filter(username="newone").exists())

    def test_seat_limit_counts_pending_invites(self):
        self.c1.max_staff = User.objects.filter(center=self.c1, is_active=True).exclude(role="parent").count() + 1
        self.c1.save()
        self.invite()
        self.login("adm")
        r = self.client.post("/staff/invites/", {"name": "علي", "email": "ali@example.com", "role": "therapist", "via": "link"})
        self.assertRedirects(r, "/staff/", fetch_redirect_response=False)
        from .models import StaffInvite
        self.assertFalse(StaffInvite.objects.filter(email="ali@example.com").exists())

    def test_therapist_cannot_invite_and_other_center_cannot_touch(self):
        self.login("th")
        self.assertEqual(self.client.post("/staff/invites/", {"name": "x", "email": "x@example.com"}).status_code, 403)
        inv, _ = self.invite()
        self.login("other")
        self.assertEqual(self.client.post(f"/staff/invites/{inv.pk}/revoke/").status_code, 404)

    def test_logged_in_user_sees_logout_notice(self):
        inv, link = self.invite()
        self.login("th")
        r = self.client.get(link.split("testserver")[-1])
        self.assertContains(r, "سجّل الخروج أولاً")

    def test_staff_page_lists_invites(self):
        self.invite()
        r = self.client.get("/staff/")
        self.assertContains(r, "sara@example.com")
        self.assertContains(r, "دعوة أخصائي أو مشرف")


class BulkImportTests(Base):
    def setUp(self):
        super().setUp()
        self.admin = User.objects.create_user("adm", password=PW, role="center_admin", center=self.c1)

    def xlsx(self, header, rows):
        import io
        from django.core.files.uploadedfile import SimpleUploadedFile
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        ws.append(header)
        for r in rows:
            ws.append(r)
        buf = io.BytesIO()
        wb.save(buf)
        return SimpleUploadedFile("f.xlsx", buf.getvalue())

    def test_templates_download(self):
        from openpyxl import load_workbook
        import io
        self.login("adm")
        for url in ("/staff/import/template/", "/children/import/template/"):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200)
            wb = load_workbook(io.BytesIO(r.content))
            self.assertIn("تعليمات", wb.sheetnames)

    def test_staff_import_review_then_confirm(self):
        from .models import StaffInvite
        self.c1.max_staff = 20
        self.c1.save()
        self.login("adm")
        f = self.xlsx(["الاسم *", "البريد الإلكتروني", "الجوال", "الدور"], [
            ["نورة", "noura@example.com", "", "مشرف"],
            ["خالد", "", 551112222, "أخصائي"],          # Excel حذف الصفر
            ["", "x@example.com", "", ""],                # بلا اسم
            ["مكرر", "noura@example.com", "", ""],       # مكرر في الملف
            ["سيء", "bad-email", "", "مدير"]])
        r = self.client.post("/staff/import/", {"file": f})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context["sum"]["ok"], 2)
        self.assertEqual(StaffInvite.objects.count(), 0)  # لا شيء قبل الاعتماد
        r = self.client.post("/staff/import/", {"confirm": "1"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(StaffInvite.objects.filter(status="pending").exclude(sent_at=None).count(), 2)
        self.assertEqual(StaffInvite.objects.get(name="نورة").role, "supervisor")
        self.assertEqual(StaffInvite.objects.get(name="خالد").phone, "966551112222")
        self.assertContains(r, "wa.me/966551112222")
        # الاعتماد مرة ثانية بلا رفع لا يكرر
        r = self.client.post("/staff/import/", {"confirm": "1"}, follow=True)
        self.assertEqual(StaffInvite.objects.count(), 2)

    def test_staff_import_respects_seat_limit(self):
        from .models import StaffInvite
        self.c1.max_staff = User.objects.filter(center=self.c1, is_active=True).exclude(role="parent").count() + 1
        self.c1.save()
        self.login("adm")
        f = self.xlsx(["الاسم", "البريد الإلكتروني"], [["أ", "a@example.com"], ["ب", "b@example.com"]])
        r = self.client.post("/staff/import/", {"file": f})
        self.assertEqual(r.context["sum"]["ok"], 1)
        self.client.post("/staff/import/", {"confirm": "1"})
        self.assertEqual(StaffInvite.objects.count(), 1)

    def test_missing_required_column(self):
        self.login("adm")
        f = self.xlsx(["البريد الإلكتروني"], [["a@example.com"]])
        r = self.client.post("/staff/import/", {"file": f}, follow=True)
        self.assertContains(r, "عمود إلزامي غير موجود")

    def test_children_import(self):
        from datetime import date as d
        self.child_parent = User.objects.create_user("p2", password=PW, role="parent", center=self.c1, phone="966500000001")
        self.login("adm")
        f = self.xlsx(["اسم الطفل", "رقم الطفل", "تاريخ الميلاد", "الجنس", "جوال ولي الأمر", "اسم ولي الأمر", "صلة ولي الأمر", "الأخصائي", "الفرع"], [
            ["ريم", "A1", "2020-03-15", "أنثى", "0551234567", "أم ريم", "الأم", "th", ""],
            ["فهد", "A2", "15/04/2019", "ذكر", "0500000001", "", "", "غير موجود", ""],
            ["طفل", "", "2050-01-01", "", "", "", "", "", ""],      # تاريخ غير منطقي
            ["مكرر", "A1", "", "", "", "", "", "", ""],               # رقم مكرر في الملف
        ])
        r = self.client.post("/children/import/", {"file": f})
        self.assertEqual(r.context["sum"], {"ok": 2, "bad": 2, "warn": 1, "total": 4})
        self.assertFalse(Child.objects.filter(name="ريم").exists())
        r = self.client.post("/children/import/", {"confirm": "1"})
        self.assertEqual(r.status_code, 200)
        reem = Child.objects.get(name="ريم")
        self.assertEqual((reem.code, reem.birth_date, reem.gender, reem.center_id), ("A1", d(2020, 3, 15), "f", self.c1.pk))
        self.assertTrue(reem.therapists.filter(pk=self.th.pk).exists())
        inv = ParentInvite.objects.get(child=reem)
        self.assertEqual((inv.phone, inv.relation, inv.name), ("966551234567", "mother", "أم ريم"))
        fahd = Child.objects.get(name="فهد")
        self.assertEqual(fahd.birth_date, d(2019, 4, 15))
        self.assertTrue(fahd.parents.filter(pk=self.child_parent.pk).exists())  # ولي أمر موجود: ربط مباشر
        self.assertFalse(fahd.therapists.exists())
        # رفع نفس الملف مرة أخرى لا يكرر
        f2 = self.xlsx(["اسم الطفل", "رقم الطفل"], [["ريم", "A1"]])
        r = self.client.post("/children/import/", {"file": f2})
        self.assertEqual(r.context["sum"]["ok"], 0)

    def test_children_limit_and_permissions(self):
        self.c1.max_children = Child.objects.filter(center=self.c1, is_active=True).count() + 1
        self.c1.save()
        self.login("adm")
        f = self.xlsx(["اسم الطفل"], [["أ"], ["ب"]])
        r = self.client.post("/children/import/", {"file": f})
        self.assertEqual(r.context["sum"]["ok"], 1)
        self.login("th")
        self.assertEqual(self.client.get("/children/import/").status_code, 403)
        self.assertEqual(self.client.get("/staff/import/").status_code, 403)


class DisciplineMeasureTests(Base):
    def save(self, goal, seq, target=None, phase="training"):
        self.login("th")
        r = self.client.post(f"/api/children/{self.kid.pk}/session/", json.dumps({"blocks": [
            {"goal": goal.pk, "phase": phase, "seq": seq, "target": target}]}), content_type="application/json")
        self.assertTrue(r.json()["ok"])
        return TrialRecord.objects.filter(goal=goal).latest("id")

    def test_assist_goal_scoring(self):
        g = Goal.objects.create(child=self.kid, title="يلبس القميص", kind="assist", assist_target=4, discipline="ot", phase="training")
        t = self.save(g, ["A5", "A4", "A3", "A0", "A9", "+"])
        self.assertEqual((t.correct, t.prompted_correct, t.incorrect, t.sequence), (2, 1, 1, "A5 A4 A3 A0"))
        self.assertEqual(t.pct, 50.0)

    def test_numeric_goal_lower_is_better(self):
        g = Goal.objects.create(child=self.kid, title="زمن المشي 10 أمتار", kind="num", unit="sec", direction="down",
                                target_value=20, mastery_pct=100, discipline="pt", phase="training")
        t = self.save(g, ["#30", "#25.5", "#19", "x"])
        self.assertEqual((t.value, t.correct, t.incorrect), (19.0, 1, 2))
        self.assertEqual(t.pct, 100.0)
        t2 = self.save(g, ["#40"])
        self.assertEqual(t2.pct, 50.0)
        from . import services as S
        ch = S.goal_chart(g)
        self.assertEqual((ch["values"], ch["criterion"], ch["unit"]), ([19.0, 40.0], 20, "ثانية"))

    def test_numeric_goal_mastery_decision(self):
        from . import decisions as D
        from .models import Session
        g = Goal.objects.create(child=self.kid, title="يقف على قدم واحدة", kind="num", unit="sec", direction="up",
                                target_value=10, mastery_pct=100, mastery_sessions=2, phase="training")
        for i, v in enumerate([6, 11, 12]):
            at = timezone.now() - timedelta(days=3 - i)
            s = Session.objects.create(child=self.kid, therapist=self.th, started_at=at)
            TrialRecord.objects.create(session=s, goal=g, phase="training", value=v, correct=1 if v >= 10 else 0,
                                       incorrect=0 if v >= 10 else 1, recorded_at=at)
        self.assertEqual(D.goal_decisions(g)[0]["code"], "mastered")

    def test_create_goals_with_new_kinds(self):
        dom = SkillDomain.objects.create(name="المهارات الحركية الكبرى", discipline="pt")
        sk = Skill.objects.create(domain=dom, name="زمن المشي 10 أمتار", kind="num", unit="sec", direction="down")
        self.login("th")
        self.client.post(f"/children/{self.kid.pk}/goals/new/", {"title": "زمن المشي 10 أمتار", "kind": "num", "bank_skill": sk.pk,
                                                                "target_value": "15", "unit": "sec", "direction": "down", "discipline": ""})
        g = Goal.objects.get(title="زمن المشي 10 أمتار")
        self.assertEqual((g.kind, g.discipline, g.target_value, g.direction, g.mastery_pct, g.skill_id), ("num", "pt", 15.0, "down", 100, sk.pk))
        r = self.client.post(f"/children/{self.kid.pk}/goals/new/", {"title": "بلا قيمة", "kind": "num"})
        self.assertFalse(Goal.objects.filter(title="بلا قيمة").exists())
        self.client.post(f"/children/{self.kid.pk}/goals/new/", {"title": "ينطق /ر/", "kind": "dtt", "discipline": "slp",
                                                                "speech_level": "word", "targets": "أول الكلمة\nآخر الكلمة"})
        g2 = Goal.objects.get(title="ينطق /ر/")
        self.assertEqual((g2.discipline, g2.speech_level, g2.targets.count()), ("slp", "word", 2))
        t = self.save(g2, ["+", "+"])
        self.assertEqual(t.level, "word")
        r = self.client.get(f"/children/{self.kid.pk}/?tab=skills")
        self.assertContains(r, "التخاطب والنطق")
        self.assertContains(r, "قياس رقمي")

    def test_sub_targets_independent(self):
        from . import services as S, decisions as D
        from .models import Session
        g = Goal.objects.create(child=self.kid, title="يسمي الأشياء", phase="training", mastery_sessions=2)
        self.login("th")
        self.client.post(f"/goals/{g.pk}/", {"action": "add_targets", "targets": "كرة\nسيارة\nكرة"})
        ball, car = g.targets.order_by("order")
        self.assertEqual(g.targets.count(), 2)
        for i in range(2):
            at = timezone.now() - timedelta(days=2 - i)
            s = Session.objects.create(child=self.kid, therapist=self.th, started_at=at)
            TrialRecord.objects.create(session=s, goal=g, target=ball, phase="training", correct=9, incorrect=1, recorded_at=at)
            TrialRecord.objects.create(session=s, goal=g, target=car, phase="training", correct=3, incorrect=7, recorded_at=at)
        rows = {r["t"].title: r for r in S.target_rows(g)}
        self.assertTrue(rows["كرة"]["met"])
        self.assertFalse(rows["سيارة"]["met"])
        codes = [d for d in D.goal_decisions(g) if d["code"] == "target_mastered"]
        self.assertEqual(len(codes), 1)
        self.assertEqual(codes[0]["action"]["target"], ball.pk)
        self.client.post(f"/goals/{g.pk}/", {"action": "target_master", "target": ball.pk})
        ball.refresh_from_db()
        self.assertEqual(ball.status, "mastered")
        r = self.client.get(f"/children/{self.kid.pk}/live/")
        goals = r.context["goals"]
        tg = [x for x in goals if x["id"] == g.pk][0]["targets"]
        self.assertEqual([t["title"] for t in tg], ["سيارة"])  # المتقن يختفي من الجلسة الحية
        self.client.post(f"/goals/{g.pk}/", {"action": "target_activate", "target": ball.pk})
        ball.refresh_from_db()
        self.assertEqual(ball.status, "active")

    def test_session_note_describes_new_kinds(self):
        from . import session_notes as N
        from .models import Session
        g = Goal.objects.create(child=self.kid, title="يمشي مسافة", kind="num", unit="m", target_value=10, mastery_pct=100, phase="training")
        a = Goal.objects.create(child=self.kid, title="يزرر الأزرار", kind="assist", phase="training")
        s = Session.objects.create(child=self.kid, therapist=self.th, ended_at=timezone.now())
        TrialRecord.objects.create(session=s, goal=g, phase="training", value=8, correct=0, incorrect=2, sequence="#6 #8")
        TrialRecord.objects.create(session=s, goal=a, phase="training", correct=1, prompted_correct=2, sequence="A5 A3 A3")
        txt = N.draft_note(s)
        self.assertIn("أفضل قيمة 8 متر", txt)
        self.assertIn("المستوى الأكثر: مساعدة خفيفة", txt)

    def test_assessment_discipline_tabs(self):
        SkillDomain.objects.create(name="النطق والأصوات", discipline="slp")
        SkillDomain.objects.create(name="مجال سلوكي", discipline="aba")
        self.login("th")
        r = self.client.get(f"/children/{self.kid.pk}/assessment/new/?d=slp")
        self.assertContains(r, "النطق والأصوات")
        self.assertNotContains(r, "مجال سلوكي")


class MailBackendTests(TestCase):
    @override_settings(BREVO_API_KEY="k", DEFAULT_FROM_EMAIL="أبعاد <info@abadc.com.sa>", EMAIL_TIMEOUT=5)
    def test_brevo_payload(self):
        from unittest import mock
        from django.core.mail import EmailMessage
        from .mail_backends import BrevoBackend
        captured = {}

        class R:
            status = 201
            def __enter__(self): return self
            def __exit__(self, *a): return False

        def fake(req, timeout):
            captured["data"] = req.data
            captured["key"] = req.headers.get("Api-key")
            return R()
        with mock.patch("urllib.request.urlopen", fake):
            n = BrevoBackend().send_messages([EmailMessage("موضوع", "نص", None, ["a@b.com"])])
        import json
        d = json.loads(captured["data"])
        self.assertEqual(n, 1)
        self.assertEqual(d["sender"], {"email": "info@abadc.com.sa", "name": "أبعاد"})
        self.assertEqual(d["to"], [{"email": "a@b.com"}])
        self.assertEqual(captured["key"], "k")

class GoalFormPickerTests(Base):
    def test_single_picker_with_assessment_group_first(self):
        from .models import Assessment, AssessmentItem
        dom = SkillDomain.objects.create(name="التواصل التعبيري")
        sk = Skill.objects.create(domain=dom, name="يسمي الأشياء المألوفة", targets_hint="كرة\nسيارة")
        a = Assessment.objects.create(child=self.kid)
        AssessmentItem.objects.create(assessment=a, skill=sk, status="unknown")
        self.login("th")
        r = self.client.get(f"/children/{self.kid.pk}/?tab=skills")
        html = r.content.decode()
        self.assertNotIn('name="skill"', html)
        self.assertEqual(html.count('name="bank_skill"'), 1)
        self.assertLess(html.index("لا يعرفها حسب آخر تقييم"), html.index("التواصل التعبيري\""))


class GoalUnitsTests(Base):
    def make(self):
        g1 = Goal.objects.create(child=self.kid, title="التسمية", phase="training")
        for i, t in enumerate(["كرة", "سيارة", "كوب"]):
            Target.objects.create(goal=g1, title=t, order=i, status="mastered" if t == "كرة" else "active",
                                  mastered_at=timezone.localdate() if t == "كرة" else None)
        g2 = Goal.objects.create(child=self.kid, title="ألوان", kind="ta", phase="training")
        for i in range(4):
            Target.objects.create(goal=g2, title=f"خطوة {i}", order=i)
        g3 = Goal.objects.create(child=self.kid, title="أشكال", status="mastered", mastered_at=timezone.localdate())
        Target.objects.create(goal=g3, title="دائرة")
        Target.objects.create(goal=g3, title="مربع")
        return g1

    def test_units_count_sub_targets_as_goals(self):
        from . import services as S
        self.make()
        u = S.goal_units(self.kid.goals.prefetch_related("targets"), since=timezone.localdate())
        # self.goal (1) + التسمية 3 + تحليل مهمة 1 + أشكال 2
        self.assertEqual((u["total"], u["active"], u["mastered"], u["main"], u["sub"], u["mastered_since"]), (7, 4, 3, 4, 5, 3))

    def test_children_list_and_skills_tab(self):
        self.make()
        self.login("th")
        r = self.client.get("/children/")
        self.assertEqual([c.n_goals for c in r.context["children"] if c.pk == self.kid.pk], [4])
        r = self.client.get(f"/children/{self.kid.pk}/?tab=skills")
        self.assertContains(r, "إجمالي الأهداف (شاملة الفرعية)")
        self.assertEqual(r.context["gunits"]["total"], 7)

    def test_master_goal_masters_its_targets(self):
        g = self.make()
        self.login("th")
        self.client.post(f"/goals/{g.pk}/", {"action": "master"})
        self.assertFalse(g.targets.filter(status="active").exists())

    def test_monthly_report_counts(self):
        from . import services as S
        self.make()
        txt = S.draft_monthly_report(self.kid, timezone.localdate().replace(day=1))
        self.assertIn("عدد الأهداف: 7 (شاملة 5 هدفاً فرعياً)", txt)
        self.assertIn("كرة (التسمية)", txt)

    def test_bank_suggestions_prefill_for_existing_goal(self):
        dom = SkillDomain.objects.create(name="التعبيري")
        sk = Skill.objects.create(domain=dom, name="يسمي", targets_hint="كرة\nسيارة")
        Goal.objects.create(child=self.kid, title="يسمي", skill=sk, phase="training")
        self.login("th")
        r = self.client.get(f"/children/{self.kid.pk}/?tab=skills")
        self.assertContains(r, "مقترحة من البنك")

    def test_bank_has_many_sub_targets(self):
        from django.core.management import call_command
        call_command("seed_skills", stdout=open("/dev/null", "w"))
        self.assertGreaterEqual(Skill.objects.filter(domain__center=None).exclude(targets_hint="").count(), 150)


class InviteChildrenScopeTests(StaffInviteTests):
    def _accept(self, link, username):
        path = link.split("testserver")[-1]
        self.client.logout()
        self.client.post(path, {"username": username, "password1": PW, "password2": PW})
        return User.objects.get(username=username)

    def test_specific_children_assigned_on_accept(self):
        other = Child.objects.create(center=self.c1, name="طفل ثالث")
        _, link = self.invite(scope="some", children=[self.kid.pk, self.kid2.pk])  # kid2 من مركز آخر يُتجاهل
        u = self._accept(link, "sara1")
        self.assertFalse(u.all_children)
        self.assertIn(u, self.kid.therapists.all())
        self.assertNotIn(u, self.kid2.therapists.all())
        self.client.force_login(u)
        self.assertEqual(self.client.get(f"/children/{self.kid.pk}/").status_code, 200)
        self.assertEqual(self.client.get(f"/children/{other.pk}/").status_code, 404)

    def test_all_children_scope(self):
        other = Child.objects.create(center=self.c1, name="طفل ثالث")
        _, link = self.invite(scope="all")
        u = self._accept(link, "sara2")
        self.assertTrue(u.all_children)
        self.client.force_login(u)
        self.assertEqual(self.client.get(f"/children/{other.pk}/").status_code, 200)
        self.assertEqual(self.client.get(f"/children/{self.kid2.pk}/").status_code, 404)  # لا يتجاوز مركزه

    def test_admin_edits_assignment_later(self):
        self.login("adm")
        other = Child.objects.create(center=self.c1, name="طفل ثالث")
        r = self.client.post(f"/staff/{self.th.pk}/", {"username": "th", "display_name": "أخصائي", "email": "", "phone": "",
                                                     "role": "therapist", "discipline": "", "is_active": "on",
                                                     "children": [other.pk]})
        self.assertIn(r.status_code, (302,))
        self.assertIn(self.th, other.therapists.all())
        self.assertNotIn(self.th, self.kid.therapists.all())
class BrandedEmailTests(TestCase):
    def test_arabic_email_is_rtl_html_with_button(self):
        from django.core import mail
        from . import mailer
        mailer.send("دعوة", "مرحباً سارة،\nيدعوك مركز النور للانضمام.\nأنشئ حسابك من هذا الرابط:\nhttps://app.example.com/invite/abc/",
                    "s@example.com", button="إنشاء حسابي", center="مركز النور")
        m = mail.outbox[0]
        self.assertIn("https://app.example.com/invite/abc/", m.body)  # النص العادي باقٍ
        html, mime = m.alternatives[0]
        self.assertEqual(mime, "text/html")
        self.assertIn('dir="rtl"', html)
        self.assertIn("إنشاء حسابي", html)
        self.assertIn('href="https://app.example.com/invite/abc/"', html)
        self.assertIn("سارة", html)
        self.assertIn("مركز النور", html)
        self.assertIn("أبعاد", m.from_email)

    def test_english_email_is_ltr(self):
        from . import mailer
        html = mailer.render_html("Hi", "Hello there\nhttps://x.com/a")
        self.assertIn('dir="ltr"', html)


class ReportFooterTests(Base):
    def test_print_has_back_button_and_two_phones_and_website(self):
        self.c1.phones, self.c1.phone2, self.c1.website = "0112223333", "0554445555", "https://www.example.com/"
        self.c1.save()
        self.client.force_login(self.sup)
        r = self.client.get(f"/children/{self.kid.pk}/progress/print/")
        self.assertContains(r, "رجوع")
        self.assertContains(r, f'href="/children/{self.kid.pk}/"')
        self.assertContains(r, "0112223333")
        self.assertContains(r, "0554445555")
        self.assertContains(r, ">www.example.com<")

    def test_settings_form_has_new_fields(self):
        from .forms import CenterSettingsForm
        f = CenterSettingsForm()
        self.assertIn("phone2", f.fields)
        self.assertIn("website", f.fields)


class InitialReportTests(Base):
    def setUp(self):
        super().setUp()
        from datetime import date as _d
        from .models import Assessment, AssessmentItem, ServiceRecord, Skill, SkillDomain
        self.kid.birth_date = _d(2021, 1, 1)
        self.kid.save()
        dom = SkillDomain.objects.create(name="التواصل", order=1)
        s1 = Skill.objects.create(domain=dom, name="يستجيب لاسمه", age_min_months=6, age_max_months=9)
        s2 = Skill.objects.create(domain=dom, name="يطلب بكلمة", age_min_months=12, age_max_months=18)
        a = Assessment.objects.create(child=self.kid, assessor=self.sup)
        AssessmentItem.objects.create(assessment=a, skill=s1, status="known")
        AssessmentItem.objects.create(assessment=a, skill=s2, status="unknown")
        ServiceRecord.objects.create(child=self.kid, kind="speech", provider="عيادة النطق", start_date=_d(2023, 1, 1),
                                     end_date=_d(2024, 1, 1), sessions_per_week=2, session_minutes=45, end_reason="انتقال")
        ServiceRecord.objects.create(child=self.kid, kind="aba", start_date=_d(2024, 3, 1), hours_per_week=10)
        self.client.force_login(self.sup)

    def test_generate_edit_approve_print_and_parent(self):
        r = self.client.post(f"/children/{self.kid.pk}/initial-report/new/")
        rep = self.kid.initial_reports.get()
        self.assertRedirects(r, f"/children/{self.kid.pk}/initial-report/{rep.pk}/")
        sv = rep.data["services"]
        self.assertEqual(len(sv["rows"]), 2)
        self.assertEqual(sv["rows"][0]["weekly_hours"], 1.5)  # 2 × 45 دقيقة
        self.assertEqual(sv["current_weekly"], 10)
        self.assertIn("يطلب بكلمة", rep.sections["recommendations"])  # هدف مقترح من غير المتقن
        self.assertIn("أقل من عمره", rep.sections["recommendations"])
        self.assertIn("10 ساعة أسبوعياً", rep.sections["services"])
        r = self.client.get(f"/children/{self.kid.pk}/initial-report/{rep.pk}/")
        self.assertContains(r, "ساعة أسبوعياً حالياً")
        data = {k: f"نص {k}" for k in ["reason", "services", "assessment", "behavior", "recommendations", "family"]}
        data.update(title="التقرير الأولي", action="approve")
        self.client.post(f"/children/{self.kid.pk}/initial-report/{rep.pk}/", data)
        rep.refresh_from_db()
        self.assertEqual((rep.status, rep.sections["reason"]), ("approved", "نص reason"))
        r = self.client.get(f"/children/{self.kid.pk}/initial-report/{rep.pk}/print/")
        self.assertContains(r, "نص services")
        self.assertContains(r, "عيادة النطق")
        self.assertContains(r, "رجوع")
        self.client.force_login(self.parent)
        self.assertEqual(self.client.get(f"/parent/child/{self.kid.pk}/initial-report/{rep.pk}/").status_code, 200)

    def test_parent_cannot_see_draft_and_therapist_cannot_approve(self):
        self.client.post(f"/children/{self.kid.pk}/initial-report/new/")
        rep = self.kid.initial_reports.get()
        self.client.force_login(self.parent)
        self.assertEqual(self.client.get(f"/parent/child/{self.kid.pk}/initial-report/{rep.pk}/").status_code, 404)

    def test_no_data_still_generates(self):
        k = Child.objects.create(center=self.c1, name="جديد")
        self.client.post(f"/children/{k.pk}/initial-report/new/")
        rep = k.initial_reports.get()
        self.assertIn("لم يُسجل تقييم", rep.sections["assessment"])
        self.assertEqual(self.client.get(f"/children/{k.pk}/initial-report/{rep.pk}/print/").status_code, 200)


class ApproverControlTests(Base):
    def setUp(self):
        super().setUp()
        self.admin = User.objects.create_user("adm", password=PW, role="center_admin", center=self.c1)

    def test_per_user_override(self):
        from . import permissions as P
        self.assertIn("approve", P.user_perms(self.sup, self.c1))
        self.assertNotIn("approve", P.user_perms(self.th, self.c1))
        self.sup.approver, self.th.approver = False, True
        self.assertNotIn("approve", P.user_perms(self.sup, self.c1))
        self.assertIn("approve", P.user_perms(self.th, self.c1))
        self.admin.approver = False  # مدير المركز يعتمد دائماً
        self.assertIn("approve", P.user_perms(self.admin, self.c1))

    def test_admin_sets_it_supervisor_cannot(self):
        data = {"username": "sup", "display_name": "مشرف", "email": "", "phone": "", "role": "supervisor",
                "discipline": "", "is_active": "on", "approver": "0"}
        self.client.force_login(self.sup)
        self.assertNotContains(self.client.get(f"/staff/{self.sup.pk}/"), 'name="approver"')
        self.client.post(f"/staff/{self.sup.pk}/", data)
        self.sup.refresh_from_db()
        self.assertIsNone(self.sup.approver)
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(f"/staff/{self.sup.pk}/"), 'name="approver"')
        self.client.post(f"/staff/{self.sup.pk}/", data)
        self.sup.refresh_from_db()
        self.assertIs(self.sup.approver, False)
        self.assertContains(self.client.get("/staff/"), "لا يعتمد")

    def test_non_approver_supervisor_cannot_open_reviews(self):
        self.sup.approver = False
        self.sup.save()
        self.client.force_login(self.sup)
        r = self.client.get("/supervision/reviews/")
        self.assertNotEqual(r.status_code, 200)

    def test_invite_supervisor_without_approval(self):
        self.client.force_login(self.admin)
        self.client.post("/staff/invites/", {"name": "م", "email": "m@example.com", "role": "supervisor", "via": "link"})
        from .models import StaffInvite
        self.assertIs(StaffInvite.objects.latest("id").approver, False)


class FamilyIntakeTests(ParentInviteTests):
    def _parent(self):
        inv = self.invite()
        token, _ = self.send(inv)
        self.accept(token)
        return User.objects.get(phone="966551234567")

    def test_quick_add_with_whatsapp_invite(self):
        self.login("sup")
        r = self.client.post("/children/new/", {"name": "سريع", "birth_date": "2021-03-01", "guardian_name": "أبو سريع",
                                                "guardian_phone": "0559998888", "relation": "father", "via": "whatsapp"})
        self.assertEqual(r.status_code, 200)
        c = Child.objects.get(name="سريع")
        self.assertTrue(c.is_active)
        self.assertEqual(c.guardian_name, "أبو سريع")
        self.assertContains(r, "https://wa.me/966559998888")
        self.assertTrue(ParentInvite.objects.filter(child=c, relation="father", phone="966559998888").exists())

    def test_quick_add_only(self):
        self.login("sup")
        r = self.client.post("/children/new/", {"name": "بلا دعوة", "via": ""})
        c = Child.objects.get(name="بلا دعوة")
        self.assertRedirects(r, f"/children/{c.pk}/", fetch_redirect_response=False)

    def test_full_form_still_available(self):
        self.login("sup")
        self.assertContains(self.client.get("/children/new/?full=1"), 'name="notes"')

    def test_family_fills_center_reviews_and_applies(self):
        from .models import ChildNote, FamilyIntake, Notification
        p = self._parent()
        self.client.force_login(p)
        data = {"gender": "m", "school": "روضة الأمل", "lives_with": "both", "dx": ["asd"], "dx_date_asd": "2023-05-01",
                "sv_kind": ["speech", "bad"], "sv_provider": ["عيادة", "x"], "sv_start": ["2023-06-01", ""], "sv_current": ["0", "1"],
                "sv_end": ["2024-01-01", ""], "sv_end_reason": ["السفر", ""], "sv_sessions": ["2", ""], "sv_minutes": ["45", ""],
                "concerns": "لا يتكلم", "priorities": "يطلب ما يريد", "action": "submit"}
        r = self.client.post(f"/parent/child/{self.kid.pk}/intake/", data)
        self.assertRedirects(r, f"/parent/child/{self.kid.pk}/", fetch_redirect_response=False)
        it = FamilyIntake.objects.get(child=self.kid)
        self.assertEqual(it.status, "submitted")
        self.assertEqual(len(it.data["services"]), 1)  # النوع غير الصحيح يُتجاهل
        # الإشعار: من أرسل الدعوة (المشرف) + الأخصائي المسند
        self.assertTrue(Notification.objects.filter(user=self.sup, text__contains="استمارة").exists())
        self.assertTrue(Notification.objects.filter(user=self.th, text__contains="استمارة").exists())
        # المراجعة: الأخصائي المسند يقدر يعتمد
        self.client.force_login(self.th)
        r = self.client.get(f"/children/{self.kid.pk}/intake/")
        self.assertContains(r, "روضة الأمل")
        self.client.post(f"/children/{self.kid.pk}/intake/", {"use_gender": "1", "use_school": "1", "use_dx_0": "1", "use_sv_0": "1", "use_notes": "1"})
        self.kid.refresh_from_db()
        self.assertEqual((self.kid.gender, self.kid.school), ("m", "روضة الأمل"))
        dx = self.kid.diagnoses.get()
        self.assertEqual((dx.name, dx.source), ("asd", "family"))
        sv = self.kid.services.get()
        self.assertEqual((sv.sessions_per_week, sv.session_minutes, sv.source, sv.weekly_hours), (2, 45, "family", 1.5))
        self.assertTrue(ChildNote.objects.filter(child=self.kid, visible_to_parent=False, text__contains="لا يتكلم").exists())
        it.refresh_from_db()
        self.assertEqual((it.status, it.reviewed_by), ("reviewed", self.th))

    def test_unassigned_therapist_cannot_review_and_other_parent_blocked(self):
        self._parent()
        self.client.force_login(self.th2)
        self.assertEqual(self.client.get(f"/children/{self.kid.pk}/intake/").status_code, 404)
        other = User.objects.create_user("par9", password=PW, role="parent", center=self.c1)
        self.client.force_login(other)
        self.assertEqual(self.client.get(f"/parent/child/{self.kid.pk}/intake/").status_code, 404)

    def test_save_draft_no_notification(self):
        from .models import FamilyIntake, Notification
        p = self._parent()
        self.client.force_login(p)
        self.client.post(f"/parent/child/{self.kid.pk}/intake/", {"school": "x", "action": "save"})
        self.assertEqual(FamilyIntake.objects.get(child=self.kid).status, "draft")
        self.assertFalse(Notification.objects.filter(text__contains="استمارة").exists())


class RefCodeTests(Base):
    def test_child_and_staff_codes(self):
        self.assertEqual((self.kid.seq, self.kid2.seq), (1, 1))
        k3 = Child.objects.create(center=self.c1, name="ثالث")
        self.assertEqual(k3.ref, "C-0002")
        self.assertEqual((self.th.seq, self.th2.seq, self.sup.seq), (1, 2, 3))
        self.assertIsNone(self.parent.seq)
        self.assertEqual(self.parent.ref, "")
        self.c1.prefix = "7D"
        self.c1.save()
        k3.refresh_from_db()
        self.sup.refresh_from_db()
        self.assertEqual(k3.ref, "7D-C-0002")
        self.assertEqual(self.sup.ref, "7D-S-003")

    def test_settings_prefix_validation_and_search(self):
        adm = User.objects.create_user("adm", password=PW, role="center_admin", center=self.c1)
        self.client.force_login(adm)
        r = self.client.post("/settings/", {"name": "مركز 1", "prefix": "7-d"})
        self.c1.refresh_from_db()
        self.assertIsNone(self.c1.prefix)
        self.client.post("/settings/", {"name": "مركز 1", "prefix": "7d"})
        self.c1.refresh_from_db()
        self.assertEqual(self.c1.prefix, "7D")
        self.c2.prefix = "NA"
        self.c2.save()
        self.client.force_login(self.c2.users.get(username="other"))
        self.client.post("/settings/", {"name": "مركز 2", "prefix": "7D"})
        self.c2.refresh_from_db()
        self.assertEqual(self.c2.prefix, "NA")
        self.client.force_login(adm)
        Child.objects.create(center=self.c1, name="زياد")
        r = self.client.get("/children/?q=7D-C-0001")
        self.assertContains(r, "7D-C-0001")
        self.assertNotContains(r, "زياد")
        self.assertContains(self.client.get("/staff/"), "7D-S-")


class AIAssistantTests(Base):
    def test_disabled_without_key(self):
        from . import ai
        self.assertFalse(ai.enabled(self.c1))
        self.login("sup")
        r = self.client.post("/ai/polish/", json.dumps({"kind": "monthly", "child": self.kid.pk, "text": "x" * 30}),
                             content_type="application/json")
        self.assertEqual(r.status_code, 403)
        self.assertNotContains(self.client.get(f"/children/{self.kid.pk}/?tab=skills"), "اقترح أهدافاً")

    def test_polish_masks_name_and_goals_from_assessment(self):
        from unittest import mock
        from django.test import override_settings
        from . import ai
        from .models import Assessment, AssessmentItem, Skill, SkillDomain
        self.kid.name = "أحمد الخالدي"
        self.kid.save()
        self.c1.ai_enabled = True
        self.c1.save()
        sent = {}

        def fake(system, user, max_tokens=2000):
            sent["user"] = user
            if "JSON" in system:
                return '{"goals":[{"skill":%d,"title":"أن يسمي {{الطفل}} 10 صور","why":"أساسية"},{"skill":999,"title":"x"}]}' % sk.pk
            return "تحسّن أداء {{الطفل}} إلى 80% هذا الشهر."
        d = SkillDomain.objects.create(name="اللغة")
        sk = Skill.objects.create(domain=d, name="التسمية")
        a = Assessment.objects.create(child=self.kid)
        AssessmentItem.objects.create(assessment=a, skill=sk, status="unknown")
        with override_settings(ANTHROPIC_API_KEY="k"), mock.patch.object(ai, "_call", side_effect=fake):
            self.login("sup")
            j = self.client.post("/ai/polish/", json.dumps({"kind": "monthly", "child": self.kid.pk,
                                                             "text": "أحمد الخالدي تحسن أداء أحمد إلى 80%"}),
                                 content_type="application/json").json()
            self.assertTrue(j["ok"])
            self.assertNotIn("أحمد", sent["user"])
            self.assertNotIn("الخالدي", sent["user"])
            self.assertEqual(j["text"], "تحسّن أداء أحمد إلى 80% هذا الشهر.")
            self.assertContains(self.client.get(f"/children/{self.kid.pk}/?tab=skills"), "اقترح أهدافاً")
            j = self.client.post("/ai/goals/", json.dumps({"child": self.kid.pk}), content_type="application/json").json()
            self.assertEqual([(g["skill"], g["title"]) for g in j["goals"]], [(sk.pk, "أن يسمي الطفل 10 صور")])
            self.assertNotIn("أحمد", sent["user"])
            # مركز آخر لا يصل لطفل غير مركزه
            self.login("other")
            self.assertEqual(self.client.post("/ai/goals/", json.dumps({"child": self.kid.pk}),
                                              content_type="application/json").status_code, 403)

    def test_family_explanation_in_parent_portal(self):
        TrialRecord.objects.create(goal=self.goal, phase="training", correct=3, incorrect=7)
        TrialRecord.objects.create(goal=self.goal, phase="training", correct=8, incorrect=2)
        st, ch = S.goal_status(self.goal), S.goal_chart(self.goal)
        txt = S.family_explain(self.goal, st, ch, "طفل")
        self.assertIn("80%", txt)
        self.assertIn("تقدّم جيد", txt)
        self.login("par")
        self.assertContains(self.client.get(f"/parent/child/{self.kid.pk}/"), "تقدّم جيد")


class SurveyTests(Base):
    def _age(self, u, days):
        u.date_joined = timezone.now() - timedelta(days=days)
        u.save()

    def test_waits_an_hour_after_joining(self):
        self.th.date_joined = timezone.now() - timedelta(minutes=50)
        self.th.save()
        self.login("th")
        self.assertNotContains(self.client.get("/children/"), 'id="svcard"')
        self.th.date_joined = timezone.now() - timedelta(minutes=61)
        self.th.save()
        self.assertContains(self.client.get("/children/"), 'id="svcard"')

    def test_shows_once_after_a_week_and_respects_later_never(self):
        from .models import SurveyResponse
        self._age(self.th, 1)
        self.login("th")
        self.assertContains(self.client.get("/children/"), 'id="svcard"')
        self.assertNotContains(self.client.get(f"/children/{self.kid.pk}/live/"), 'id="svcard"')
        self.client.post("/survey/action/", {"action": "later"})
        self.assertNotContains(self.client.get("/children/"), 'id="svcard"')
        r = SurveyResponse.objects.get(user=self.th)
        r.snooze_until = timezone.now() - timedelta(minutes=1)
        r.save()
        self.assertContains(self.client.get("/children/"), 'id="svcard"')
        self.client.post("/survey/action/", {"action": "later"})
        r.refresh_from_db()
        r.snooze_until = timezone.now() - timedelta(minutes=1)
        r.save()
        self.assertNotContains(self.client.get("/children/"), 'id="svcard"')  # بعد تأجيلين لا يعود
        self._age(self.sup, 8)
        self.login("sup")
        self.client.post("/survey/action/", {"action": "never"})
        self.assertNotContains(self.client.get("/children/"), 'id="svcard"')

    def test_role_questions_submit_and_platform_results(self):
        from .models import SurveyResponse
        self._age(self.th, 8)
        self.login("th")
        r = self.client.get("/survey/")
        self.assertContains(r, "العمل السريري")
        self.assertNotContains(r, "قيمة البرنامج مقابل سعره")
        self.assertNotContains(r, "تجربتك كولي أمر")
        self.client.post("/survey/", {"ease": "5", "measure": "4", "value": "1", "time": "أقل بكثير",
                                      "missing": "تطبيق جوال", "nps": "9", "next": "/children/"})
        s = SurveyResponse.objects.get(user=self.th)
        self.assertEqual((s.status, s.nps, s.answers.get("ease"), s.answers.get("time")), ("submitted", 9, 5, "أقل بكثير"))
        self.assertNotIn("value", s.answers)  # سؤال لا يخص دوره
        self.assertNotContains(self.client.get("/children/"), 'id="svcard"')
        self.assertContains(self.client.get("/survey/"), "وصلنا تقييمك")
        self.login("par")
        self.assertContains(self.client.get("/survey/"), "تجربتك كولي أمر")
        plat = User.objects.create_user("plat", password=PW, role="platform")
        self.client.force_login(plat)
        r = self.client.get("/platform/survey/")
        self.assertContains(r, "تطبيق جوال")
        self.assertContains(r, "100")  # NPS
        self.assertContains(self.client.get("/platform/survey/?csv=1"), "أقل بكثير")
        self.client.force_login(self.th)
        self.assertNotEqual(self.client.get("/platform/survey/").status_code, 200)


class SurveyAdminTests(Base):
    def test_admin_reference(self):
        from .models import SurveyResponse
        SurveyResponse.objects.create(user=self.th, center=self.c1, role="therapist", status="submitted",
                                      answers={"ease": 4, "measure": 2, "missing": "تقويم"}, nps=8, submitted_at=timezone.now())
        su = User.objects.create_superuser("root", "r@x.sa", PW)
        self.client.force_login(su)
        r = self.client.get("/admin/core/surveyresponse/")
        self.assertContains(r, "3.0")
        pk = SurveyResponse.objects.get().pk
        r = self.client.get(f"/admin/core/surveyresponse/{pk}/change/")
        self.assertContains(r, "سهولة استخدام البرنامج")
        self.assertContains(r, "تقويم")
        r = self.client.post("/admin/core/surveyresponse/", {"action": "export_csv", "_selected_action": [pk]})
        self.assertContains(r, "تقويم")


class AttendanceTests(Base):
    def setUp(self):
        super().setUp()
        self.c1.features_override = {**(self.c1.features_override or {}), "attendance": True}
        self.c1.save()

    def test_hidden_without_feature(self):
        self.c1.features_override = {}
        self.c1.save()
        self.login("sup")
        self.assertNotContains(self.client.get("/children/"), "حضور اليوم")
        self.assertEqual(self.client.get("/attendance/").status_code, 402)
        self.assertNotContains(self.client.get(f"/children/{self.kid.pk}/"), "الحضور والباقات")

    def test_package_generate_and_balance(self):
        from . import attendance as A
        from .models import Appointment, SessionPackage
        self.login("sup")
        start = timezone.localdate()
        r = self.client.post(f"/children/{self.kid.pk}/packages/new/", {"size": "12", "start": f"{start:%Y-%m-%d}",
                                                                        "days": ["6", "1"], "time": "16:00"})
        p = SessionPackage.objects.get()
        appts = list(p.appointments.all())
        self.assertEqual(len(appts), 12)
        self.assertTrue(all(a.date.weekday() in (6, 1) for a in appts))
        self.assertContains(self.client.get(f"/children/{self.kid.pk}/?tab=attendance"), "باقة 12 جلسة")
        a1, a2, a3, a4 = appts[:4]
        self.client.post(f"/appointments/{a1.pk}/", {"action": "attend"})
        self.client.post(f"/appointments/{a2.pk}/", {"action": "absent", "reason": "family", "terms": "ok"})
        self.client.post(f"/appointments/{a3.pk}/", {"action": "absent", "reason": "family", "terms": "breach"})
        self.client.post(f"/appointments/{a4.pk}/", {"action": "absent", "reason": "therapist"})
        a2.refresh_from_db(); a3.refresh_from_db(); a4.refresh_from_db()
        self.assertEqual((a2.counts, a3.counts, a4.counts), (False, True, False))
        b = A.balance(p)
        self.assertEqual((b["used"], b["scheduled"], b["to_schedule"], b["absent_free"]), (2, 8, 2, 2))
        # تعويض: موعد جديد من الرصيد
        self.client.post(f"/packages/{p.pk}/", {"action": "add", "date": f"{start + timedelta(days=60):%Y-%m-%d}", "time": "10:00"})
        self.assertEqual(A.balance(p)["to_schedule"], 1)
        # المشرف يغيّر قرار الاحتساب
        self.client.post(f"/appointments/{a3.pk}/", {"action": "absent", "reason": "family", "terms": "breach", "counts": "0"})
        a3.refresh_from_db()
        self.assertFalse(a3.counts)
        r = self.client.get(f"/attendance/?d={a1.date:%Y-%m-%d}")
        self.assertContains(r, self.kid.name)

    def test_therapist_limits_and_auto_attend_and_parent_apology(self):
        from .models import Appointment, SessionPackage
        today = timezone.localdate()
        p = SessionPackage.objects.create(child=self.kid, size=12, start_date=today)
        a = Appointment.objects.create(package=p, child=self.kid, date=today, therapist=self.th)
        fut = Appointment.objects.create(package=p, child=self.kid, date=today + timedelta(days=5),
                                         time=timezone.localtime().time().replace(microsecond=0))
        self.login("th")
        # الأخصائي لا يغيّر قرار الاحتساب المقترح
        self.client.post(f"/appointments/{a.pk}/", {"action": "absent", "reason": "family", "terms": "breach", "counts": "0"})
        a.refresh_from_db()
        self.assertEqual(a.status, "scheduled")
        self.assertEqual(self.client.post(f"/packages/{p.pk}/", {"action": "close"}).status_code, 403)
        # الجلسة الحية تسجّل الحضور تلقائياً
        body = {"location": "center", "blocks": [{"goal": self.goal.pk, "phase": "training", "seq": ["+", "-"]}]}
        j = self.client.post(f"/api/children/{self.kid.pk}/session/", json.dumps(body), content_type="application/json").json()
        a.refresh_from_db()
        self.assertEqual((a.status, a.counts, a.session_id), ("attended", True, j["session"]))
        # اعتذار الأسرة قبل المهلة: متوافق ولا يُحسب
        self.login("par")
        self.assertContains(self.client.get(f"/parent/child/{self.kid.pk}/"), "أعتذر عن الموعد")
        self.client.post(f"/parent/appointments/{fut.pk}/apologize/", {"note": "سفر"})
        fut.refresh_from_db()
        self.assertEqual((fut.status, fut.reason, fut.terms, fut.counts, fut.by_parent), ("absent", "family", "ok", False, True))
        self.assertTrue(self.th.notifications.filter(text__contains="اعتذرت").exists())
        # اعتذار متأخر: غير متوافق ويُحسب
        late = Appointment.objects.create(package=p, child=self.kid, date=today + timedelta(days=1), time=timezone.localtime().time().replace(microsecond=0))
        self.client.post(f"/parent/appointments/{late.pk}/apologize/")
        late.refresh_from_db()
        self.assertEqual((late.terms, late.counts), ("breach", True))
        # ولي أمر آخر لا يصل لموعد ليس لطفله
        other = Appointment.objects.create(child=self.kid2, date=today + timedelta(days=9))
        self.assertEqual(self.client.post(f"/parent/appointments/{other.pk}/apologize/").status_code, 404)


class GeoPhoneTests(Base):
    def test_normalize(self):
        from . import geo
        self.assertEqual(geo.normalize("0501234567", "SA"), "+966501234567")
        self.assertEqual(geo.normalize("501234567", "SA"), "+966501234567")
        self.assertEqual(geo.normalize("00966 50 123 4567", "SA"), "+966501234567")
        self.assertEqual(geo.normalize("+966 0501234567", "SA"), "+966501234567")
        self.assertEqual(geo.normalize("٠٥٠١٢٣٤٥٦٧", "SA"), "+966501234567")
        self.assertEqual(geo.normalize("501234567", "AE"), "+971501234567")
        self.assertEqual(geo.normalize("0112345678 / 0501234567", "SA", multi=True), "+966112345678 · +966501234567")
        with self.assertRaises(ValueError):
            geo.normalize("12", "SA")

    def test_settings_country_city_phone(self):
        adm = User.objects.create_user("adm2", password=PW, role="center_admin", center=self.c1)
        self.client.force_login(adm)
        r = self.client.get("/settings/")
        self.assertContains(r, "+966")
        self.assertContains(r, "الرياض")
        self.client.post("/settings/", {"name": "مركز 1", "country": "AE", "city": "دبي", "phones": "0501234567"})
        self.c1.refresh_from_db()
        self.assertEqual((self.c1.country, self.c1.city, self.c1.phones), ("AE", "دبي", "+971501234567"))
        r = self.client.get("/settings/")
        self.assertContains(r, "+971")
        self.assertContains(r, 'value="501234567"')
        self.client.post("/settings/", {"name": "مركز 1", "country": "SA", "city": "__other", "city_other": "ضرما", "phones": "12"})
        self.c1.refresh_from_db()
        self.assertEqual(self.c1.country, "AE")  # الرقم غير صحيح فلم يُحفظ
        self.client.post("/settings/", {"name": "مركز 1", "country": "SA", "city": "__other", "city_other": "ضرما", "phones": "0551234567"})
        self.c1.refresh_from_db()
        self.assertEqual((self.c1.country, self.c1.city, self.c1.phones), ("SA", "ضرما", "+966551234567"))

    def test_platform_new_center_admin_phone_uses_country(self):
        from .models import Center
        plat = User.objects.create_user("plat2", password=PW, role="platform")
        self.client.force_login(plat)
        r = self.client.get("/platform/centers/new/")
        self.assertContains(r, 'data-country')
        self.client.post("/platform/centers/new/", {"name": "مركز الكويت", "country": "KW", "city": "حولي", "plan": "trial",
                                                    "is_active": "on", "adm-username": "kwadmin", "adm-display_name": "مدير",
                                                    "adm-phone": "51234567", "adm-password": "Abaad-Strong-2026!", "adm-is_active": "on"})
        c = Center.objects.get(name="مركز الكويت")
        self.assertEqual((c.country, c.city), ("KW", "حولي"))
        self.assertEqual(User.objects.get(username="kwadmin").phone, "+96551234567")



class PlanPreviewTests(Base):
    def test_admin_previews_free_plan(self):
        adm = User.objects.create_user("adm3", password=PW, role="center_admin", center=self.c1)
        self.client.force_login(adm)
        self.assertEqual(self.client.get("/attendance/").status_code, 402)  # ميزة غير مفعلة لهذا المركز
        self.c1.features_override = {"attendance": True}
        self.c1.save()
        self.assertEqual(self.client.get("/attendance/").status_code, 200)
        self.assertContains(self.client.get("/permissions/"), "عاين كما تظهر")
        self.client.post("/plan-preview/", {"plan": "free"})
        r = self.client.get("/children/")
        self.assertContains(r, "أنت تعاين المنصة")
        self.assertNotContains(r, "حضور اليوم")
        self.assertEqual(self.client.get(f"/children/{self.kid.pk}/?tab=assessment").status_code, 200)
        self.c1.refresh_from_db()
        self.assertNotEqual(self.c1.plan, "free")
        self.client.post("/plan-preview/", {"plan": ""})
        self.assertNotContains(self.client.get("/children/"), "أنت تعاين المنصة")
        self.client.force_login(self.th)
        self.assertEqual(self.client.post("/plan-preview/", {"plan": "free"}).status_code, 403)


class ReferralTests(Base):
    def setUp(self):
        super().setUp()
        from datetime import timedelta
        from django.utils import timezone
        self.today = timezone.localdate()
        self.td = timedelta
        self.c1.plan, self.c1.subscription_ends = "pro", self.today + timedelta(days=100)
        self.c1.save()
        self.admin1 = User.objects.create_user("adm1", password=PW, role="center_admin", center=self.c1, email="a@x.sa")

    def test_codes_assigned(self):
        self.assertTrue(self.c1.referral_code and self.c2.referral_code)
        self.assertNotEqual(self.c1.referral_code, self.c2.referral_code)

    def test_reward_both_once(self):
        from core import referrals as R
        new = Center.objects.create(name="جديد", plan="trial", subscription_ends=self.today + self.td(days=14), referred_by=self.c1)
        self.assertEqual(R.apply_rewards(new), [])  # التجربة لا تكافأ
        new.plan, new.subscription_ends = "pro", self.today + self.td(days=365)
        new.save()
        R.apply_rewards(new)
        new.refresh_from_db(); self.c1.refresh_from_db()
        self.assertEqual(new.subscription_ends, self.today + self.td(days=365 + 60))
        self.assertEqual(self.c1.subscription_ends, self.today + self.td(days=160))
        R.apply_rewards(new)  # مرة واحدة فقط
        self.c1.refresh_from_db()
        self.assertEqual(self.c1.subscription_ends, self.today + self.td(days=160))

    def test_unpaid_referrer_gets_credit(self):
        from core import referrals as R
        self.c2.plan = "free"; self.c2.save()
        new = Center.objects.create(name="جديد", plan="center", subscription_ends=self.today + self.td(days=365), referred_by=self.c2)
        R.apply_rewards(new)
        self.c2.refresh_from_db()
        self.assertEqual(self.c2.referral_credit_days, 60)
        self.c2.plan, self.c2.subscription_ends = "pro", self.today + self.td(days=365)
        self.c2.save()
        R.apply_rewards(self.c2)
        self.c2.refresh_from_db()
        self.assertEqual(self.c2.referral_credit_days, 0)
        self.assertEqual(self.c2.subscription_ends, self.today + self.td(days=425))

    def test_platform_creates_center_from_lead(self):
        from core.models import ReferralLead
        lead = ReferralLead.objects.create(referrer=self.c1, center_name="مركز الأمل", contact_name="خالد", phone="055")
        self.login("owner")
        r = self.client.get(f"/platform/centers/new/?lead={lead.pk}")
        self.assertContains(r, "مركز الأمل")
        self.assertEqual(self.client.get("/platform/referrals/").status_code, 200)

    def test_settings_shows_link(self):
        self.login("adm1")
        r = self.client.get("/settings/")
        self.assertContains(r, f"/r/{self.c1.referral_code}/")


class SignupTests(TestCase):
    DATA = {"center_name": "مركز الضياء", "name": "نورة", "country": "SA", "city": "الرياض", "email": "Noura@Example.sa", "phone": "0551234567",
            "password": "Strong-pass-2026", "agree": "on", "account_type": "center", "plan": "pro"}

    def setUp(self):
        from django.core.cache import cache
        cache.clear()  # حد التسجيل لكل جهاز لا يتراكم بين الاختبارات

    def _verify(self, **extra):
        from core.models import PendingSignup
        self.client.post("/signup/", dict(self.DATA, **extra))
        self.client.get(f"/signup/verify/{PendingSignup.objects.get().token}/")
        return User.objects.get(email="noura@example.sa").center

    def test_signup_shows_plans_for_each_account_type(self):
        r = self.client.get("/signup/")
        self.assertContains(r, "أخصائي مستقل")
        self.assertContains(r, 'name="plan" value="center" data-kind="center"')
        self.assertNotContains(r, 'name="plan" value="center" data-kind="solo"')  # المؤسسات للمراكز فقط
        self.assertContains(r, 'name="plan" value="pro" data-kind="solo"')

    def test_marketing_link_preselects_type_and_plan(self):
        r = self.client.get("/signup/?type=solo")
        self.assertContains(r, 'name="plan" value="pro" data-kind="solo" checked')
        r = self.client.get("/signup/?type=solo&plan=center")  # غير متاحة للمستقل: يُختار المحترف
        self.assertContains(r, 'name="plan" value="pro" data-kind="solo" checked')
        r = self.client.get("/signup/?type=center&plan=free")
        self.assertContains(r, 'name="plan" value="free" data-kind="center" checked')

    def test_account_type_required_and_solo_cannot_pick_enterprise(self):
        from core.models import PendingSignup
        data = dict(self.DATA)
        data.pop("account_type")
        self.assertContains(self.client.post("/signup/", data), "اختر: مركز أو أخصائي مستقل.")
        r = self.client.post("/signup/", dict(self.DATA, account_type="solo", plan="center"))
        self.assertContains(r, "متاحة للمراكز فقط")
        self.assertFalse(PendingSignup.objects.exists())

    def test_solo_pro_starts_pro_trial(self):
        c = self._verify(account_type="solo", plan="pro")
        self.assertEqual((c.account_type, c.plan), ("solo", "trial"))

    def test_center_enterprise_starts_enterprise_trial(self):
        from core import permissions as P
        c = self._verify(plan="center")
        self.assertEqual((c.account_type, c.plan), ("center", "trial_center"))
        self.assertTrue(P.has_feature(c, "center_dashboard"))
        c.subscription_ends = c.subscription_ends.replace(year=2000)
        self.assertTrue(c.expire_trial_if_due())
        self.assertEqual(c.plan, "free")

    def test_staff_limits_by_account_type(self):
        from core import permissions as P
        for kind, plan, n in [("solo", "pro", 2), ("center", "pro", 7), ("supervision", "pro", 1), ("solo", "trial", 2),
                              ("center", "trial", 7), ("supervision", "free", 1), ("center", "center", None)]:
            self.assertEqual(P.limit_staff(Center(name="x", account_type=kind, plan=plan)), n, (kind, plan))
        self.assertEqual(P.limit_staff(Center(name="x", account_type="solo", plan="pro", max_staff=4)), 4)  # استثناء المنصة يبقى

    def test_supervision_type_not_offered_at_signup(self):
        self.assertNotContains(self.client.get("/signup/"), 'value="supervision"')
        r = self.client.post("/signup/", dict(self.DATA, account_type="supervision"))
        self.assertTrue(r.context["form"].errors.get("account_type"))

    def test_free_plan_starts_free_without_end_date(self):
        c = self._verify(account_type="solo", plan="free")
        self.assertEqual((c.plan, c.subscription_ends), ("free", None))

    def test_signup_shows_terms_and_privacy_links(self):
        r = self.client.get("/signup/")
        self.assertContains(r, 'href="https://www.abadc.com.sa/abaad-terms/"')
        self.assertContains(r, 'href="https://www.abadc.com.sa/privacy-policy/"')

    def test_signup_requires_agreeing_to_terms(self):
        from core.models import PendingSignup
        data = dict(self.DATA)
        data.pop("agree")
        r = self.client.post("/signup/", data)
        self.assertContains(r, "يلزم الموافقة على شروط الاستخدام وسياسة الخصوصية.")
        self.assertFalse(PendingSignup.objects.exists())

    def test_signup_other_country_city(self):
        from core.models import PendingSignup
        r = self.client.get("/signup/")
        self.assertContains(r, "+966")
        self.client.post("/signup/", dict(self.DATA, country="AE", city="__other", city_other="الذيد", phone="501234567"))
        p = PendingSignup.objects.get()
        self.assertEqual((p.country, p.city, p.phone), ("AE", "الذيد", "+971501234567"))

    def test_signup_verify_creates_trial_center_and_logs_in(self):
        from django.core import mail
        from core.models import PendingSignup
        r = self.client.post("/signup/", self.DATA)
        self.assertContains(r, "noura@example.sa")
        self.assertFalse(User.objects.filter(email="noura@example.sa").exists())  # لا حساب قبل التأكيد
        p = PendingSignup.objects.get()
        self.assertIn(f"/signup/verify/{p.token}/", mail.outbox[0].body)
        r = self.client.get(f"/signup/verify/{p.token}/")
        u = User.objects.get(email="noura@example.sa")
        from datetime import timedelta
        from django.utils import timezone
        self.assertEqual((u.role, u.center.plan, u.center.subscription_ends, u.phone, u.center.phones, u.center.country, u.center.city),
                         ("center_admin", "trial", timezone.localdate() + timedelta(days=14), "+966551234567", "+966551234567", "SA", "الرياض"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), u.pk)
        self.assertFalse(PendingSignup.objects.exists())
        self.assertEqual(self.client.get(f"/signup/verify/{p.token}/").status_code, 302)  # مسجّل الدخول: لا شيء يحدث

    def test_referral_link_links_referrer(self):
        from core.models import PendingSignup
        ref = Center.objects.create(name="المُحيل")
        self.client.post(f"/r/{ref.referral_code}/", dict(self.DATA, ref=ref.referral_code))
        p = PendingSignup.objects.get()
        self.client.get(f"/signup/verify/{p.token}/")
        self.assertEqual(User.objects.get(email="noura@example.sa").center.referred_by, ref)

    def test_duplicates_and_weak_password_rejected(self):
        c = Center.objects.create(name="س")
        User.objects.create_user("x", email="noura@example.sa", phone="966551234567", password=PW, role="center_admin", center=c)
        r = self.client.post("/signup/", dict(self.DATA, password="123"))
        self.assertContains(r, "هذا البريد مسجّل مسبقاً")
        self.assertContains(r, "لم يُنشأ الحساب بعد")
        self.assertContains(r, "رقم الجوال مسجّل مسبقاً")
        self.assertEqual(r.context["form"].errors.get("password") is not None, True)

    def test_expired_token(self):
        from datetime import timedelta
        from django.utils import timezone
        from core.models import PendingSignup
        self.client.post("/signup/", self.DATA)
        PendingSignup.objects.update(created_at=timezone.now() - timedelta(hours=49))
        r = self.client.get(f"/signup/verify/{PendingSignup.objects.get().token}/")
        self.assertEqual(r.status_code, 410)
        self.assertFalse(User.objects.filter(email="noura@example.sa").exists())

    def test_honeypot(self):
        from core.models import PendingSignup
        self.client.post("/signup/", dict(self.DATA, company="bot"))
        self.assertFalse(PendingSignup.objects.exists())


class TrialExpiryTests(Base):
    def test_expired_trial_becomes_free_not_suspended(self):
        from datetime import timedelta
        from django.utils import timezone
        self.c1.plan, self.c1.subscription_ends = "trial", timezone.localdate() - timedelta(days=1)
        self.c1.save()
        self.login("th")
        r = self.client.get("/children/")
        self.assertEqual(r.status_code, 200)
        self.c1.refresh_from_db()
        self.assertEqual((self.c1.plan, self.c1.subscription_ends), ("free", None))

    def test_expired_paid_still_suspended(self):
        from datetime import timedelta
        from django.utils import timezone
        self.c1.plan, self.c1.subscription_ends = "pro", timezone.localdate() - timedelta(days=1)
        self.c1.save()
        self.login("th")
        self.assertEqual(self.client.get("/children/").status_code, 403)


class BehaviorEvaluationTests(Base):
    def add(self, vals, phase, start_days_ago, minutes=0):
        for i, v in enumerate(vals):
            BehaviorRecord.objects.create(child=self.kid, behavior="ضرب", measure="freq", value=v, phase=phase,
                                          observation_minutes=minutes,
                                          recorded_at=timezone.now() - timedelta(days=start_days_ago - i))

    def plan(self, **kw):
        return BehaviorPlan.objects.create(child=self.kid, behavior="ضرب", measure="freq", **kw)

    def test_readiness(self):
        self.assertEqual(S.baseline_readiness([5, 6])[0], "need")
        self.assertEqual(S.baseline_readiness([5, 6, 5, 6, 5])[0], "ready")
        self.assertEqual(S.baseline_readiness([10, 8, 6, 4, 2])[0], "warn")  # يتحسن قبل التدخل
        self.assertEqual(S.baseline_readiness([2, 4, 6, 8, 10], down=False)[0], "warn")

    def test_evaluation_good_with_pnd_and_sentence(self):
        self.add([6, 5, 6, 5, 6], "baseline", 12)
        self.add([3, 2, 2, 1, 1], "intervention", 6)
        ch = S.plan_chart(self.plan(intervention_start=timezone.localdate() - timedelta(days=6)))
        ev = ch["eval"]
        self.assertEqual(ev["verdict"][0], "good")
        self.assertEqual(ev["pnd"], 100)
        self.assertEqual(ev["trend"][0], "good")
        self.assertIn("انخفض", ev["sentence"])

    def test_goal_met_and_aim_line(self):
        self.add([6, 6, 6], "baseline", 10)
        self.add([2, 1, 1, 1], "intervention", 5)
        today = timezone.localdate()
        ch = S.plan_chart(self.plan(intervention_start=today - timedelta(days=5), goal_value=1, goal_date=today + timedelta(days=30)))
        self.assertTrue(any(a[1] == "تحقق الهدف" for a in ch["eval"]["alerts"]))
        self.assertIsNotNone(ch["aim"])
        self.assertIsNone(ch["aim"][0])  # لا خط هدف قبل التدخل

    def test_review_when_worse_than_aim(self):
        self.add([5, 5, 5], "baseline", 12)
        self.add([5, 6, 6, 7, 7, 7], "intervention", 8)
        today = timezone.localdate()
        ch = S.plan_chart(self.plan(intervention_start=today - timedelta(days=8), goal_value=0, goal_date=today + timedelta(days=2)))
        titles = [a[1] for a in ch["eval"]["alerts"]]
        self.assertIn("راجع الخطة", titles)
        self.assertEqual(ch["eval"]["verdict"][0], "none")

    def test_rate_per_hour(self):
        BehaviorRecord.objects.create(child=self.kid, behavior="ضرب", measure="freq", value=6, observation_minutes=30,
                                      phase="baseline", recorded_at=timezone.now() - timedelta(days=2))
        BehaviorRecord.objects.create(child=self.kid, behavior="ضرب", measure="freq", value=6, observation_minutes=180,
                                      phase="baseline", recorded_at=timezone.now() - timedelta(days=1))
        ch = S.plan_chart(self.plan())
        self.assertTrue(ch["rate"])
        self.assertEqual(ch["baseline"], [12.0, 2.0])
        self.assertEqual(ch["unit"], "مرة/ساعة")

    def test_start_intervention_button(self):
        self.add([5, 5, 5], "baseline", 5)
        p = self.plan()
        self.login("sup")
        r = self.client.post(f"/children/{self.kid.pk}/bip/{p.pk}/", {"behavior": "ضرب", "measure": "freq", "action": "start_intervention"})
        self.assertEqual(r.status_code, 302)
        p.refresh_from_db()
        self.assertEqual(p.intervention_start, timezone.localdate())
        r = self.client.get(f"/children/{self.kid.pk}/bip/{p.pk}/")
        self.assertContains(r, "تقييم التدخل")

    def test_monthly_report_includes_evaluation(self):
        self.add([6, 5, 6], "baseline", 8)
        self.add([3, 2, 2], "intervention", 3)
        self.plan(intervention_start=timezone.localdate() - timedelta(days=3))
        txt = S.draft_monthly_report(self.kid, timezone.localdate().replace(day=1))
        self.assertIn("تقييم خطط خفض المشاكل السلوكية", txt)


class BipLibraryAndReplacementTests(Base):
    def test_library_orders_plan_functions_first(self):
        from core import bip_library as LIB
        out = LIB.for_plan(["esc"])
        self.assertTrue(out["alt"] and all(i["fn"] in ("esc", "all") for i in out["alt"]))
        self.assertTrue(any(i["name"].startswith("طلب الاستراحة") for i in out["alt"]))
        self.assertTrue(any(i["fn"] == "att" for i in out["alt_other"]))
        self.assertTrue(any(i["caution"] for i in out["con"]))  # إطفاء الهروب مع تحذير
        self.assertTrue(out["rein"])
        none = LIB.for_plan([])
        self.assertEqual(none["pre"], [])
        self.assertTrue(none["pre_other"])

    def test_replacement_recording_does_not_create_plan_and_follows_phase(self):
        start = timezone.localdate() - timedelta(days=3)
        p = BehaviorPlan.objects.create(child=self.kid, behavior="ضرب", measure="freq", replacement_name="طلب استراحة",
                                        intervention_start=start)
        self.login("th")
        r = self.client.post(f"/api/children/{self.kid.pk}/behavior/", json.dumps({"behavior": "طلب استراحة", "measure": "freq", "value": 4}),
                             content_type="application/json")
        self.assertTrue(r.json()["replacement"])
        self.assertEqual(r.json()["phase"], "intervention")
        self.assertEqual(self.kid.behavior_plans.count(), 1)
        self.assertEqual(r.json()["plan"], p.pk)

    def test_replacement_on_chart_and_evaluation(self):
        today = timezone.localdate()
        p = BehaviorPlan.objects.create(child=self.kid, behavior="ضرب", measure="freq", replacement_name="طلب استراحة",
                                        intervention_start=today - timedelta(days=3))
        now = timezone.now()
        for i, v in enumerate([6, 6, 6]):
            BehaviorRecord.objects.create(child=self.kid, behavior="ضرب", measure="freq", value=v, phase="baseline",
                                          recorded_at=now - timedelta(days=7 - i))
        for i, v in enumerate([3, 2, 2]):
            BehaviorRecord.objects.create(child=self.kid, behavior="ضرب", measure="freq", value=v, phase="intervention",
                                          recorded_at=now - timedelta(days=2 - i))
        BehaviorRecord.objects.create(child=self.kid, behavior="طلب استراحة", measure="freq", value=1, phase="baseline",
                                      recorded_at=now - timedelta(days=6))
        for i, v in enumerate([3, 5]):
            BehaviorRecord.objects.create(child=self.kid, behavior="طلب استراحة", measure="freq", value=v, phase="intervention",
                                          recorded_at=now - timedelta(days=1 - i))
        ch = S.plan_chart(p)
        self.assertEqual(ch["replacement"]["name"], "طلب استراحة")
        self.assertEqual(len(ch["replacement"]["values"]), len(ch["labels"]))
        self.assertEqual(sum(1 for v in ch["replacement"]["values"] if v is not None), 3)
        rep = ch["eval"]["replacement"]
        self.assertTrue(rep["good"])
        self.assertEqual(rep["change"], 300)
        self.assertIn("ارتفع السلوك البديل", ch["eval"]["sentence"])
        self.assertEqual(ch["base_mean"], 6)  # أيام البديل لا تغيّر متوسطات السلوك المشكل

    def test_plan_page_shows_library(self):
        p = BehaviorPlan.objects.create(child=self.kid, behavior="ضرب", measure="freq", functions="esc")
        self.login("sup")
        r = self.client.get(f"/children/{self.kid.pk}/bip/{p.pk}/")
        self.assertContains(r, "مقترحة حسب الوظيفة")
        self.assertContains(r, "الزخم السلوكي")
        self.assertContains(r, "السلوك البديل الذي يُقاس")


class BipPhase3Tests(Base):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        self.p = BehaviorPlan.objects.create(child=self.kid, behavior="ضرب", measure="freq", intervention_start=self.today - timedelta(days=4),
                                             antecedent_strategies="- تقسيم المهمة: قسّمها\n- تقديم الخيارات: دعه يختار",
                                             consequence_strategies="- استراحة عند الطلب المناسب فقط: ...")
        now = timezone.now()
        for i, v in enumerate([6, 6, 5]):
            BehaviorRecord.objects.create(child=self.kid, behavior="ضرب", measure="freq", value=v, phase="baseline", severity=4,
                                          injury=(i == 0), recorded_at=now - timedelta(days=8 - i))
        for i, v in enumerate([5, 6, 6, 5]):
            BehaviorRecord.objects.create(child=self.kid, behavior="ضرب", measure="freq", value=v, phase="intervention", severity=2,
                                          recorded_at=now - timedelta(days=3 - i))

    def test_events_on_chart(self):
        from core.models import PlanEvent
        PlanEvent.objects.create(plan=self.p, date=self.today - timedelta(days=1), kind="phase", label="المحافظة")
        ch = S.plan_chart(self.p)
        self.assertEqual(ch["events"][0]["label"], "المحافظة")
        self.assertEqual(ch["labels"][ch["events"][0]["i"]], str(self.today - timedelta(days=1)))

    def test_event_add_view(self):
        self.login("sup")
        r = self.client.post(f"/children/{self.kid.pk}/bip/{self.p.pk}/events/", {"date": str(self.today), "kind": "event", "label": "مرض"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.p.events.get().label, "مرض")

    def test_fidelity_items_and_low_fidelity_alert(self):
        from core import bip_tools as T
        items = T.fidelity_items(self.p)
        self.assertEqual(items, ["تقسيم المهمة", "تقديم الخيارات", "استراحة عند الطلب المناسب فقط"])
        self.login("th")
        r = self.client.post(f"/children/{self.kid.pk}/bip/{self.p.pk}/fidelity/", {"i0": "1", "i1": "0", "i2": "0"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.p.fidelity_checks.get().pct, 33)
        ch = S.plan_chart(self.p)
        self.assertEqual(ch["eval"]["alerts"][0][1], "الالتزام بتطبيق الخطة منخفض")
        self.assertEqual(ch["eval"]["fidelity"], 33)

    def test_questionnaire_and_hypothesis(self):
        from core import bip_tools as T
        self.login("sup")
        ans = {qid: ("3" if fn == "esc" else "0") for qid, fn, _ in T.QUESTIONS}
        r = self.client.post(f"/children/{self.kid.pk}/bip/{self.p.pk}/questionnaire/", dict(ans, respondent="الأم"))
        self.assertEqual(r.status_code, 302)
        q = self.p.questionnaires.get()
        self.assertEqual(q.scores["esc"], 12)
        for _ in range(5):
            BehaviorRecord.objects.create(child=self.kid, behavior="ضرب", measure="abc", phase="baseline",
                                          antecedent=list(S.ANTECEDENTS)[0], consequence=list(S.CONSEQUENCES)[2])
        h = T.function_hypothesis(self.p)
        self.assertEqual(h["top"][0], "esc")
        self.assertEqual(h["conf"], "high")

    def test_hypothesis_low_when_sources_disagree(self):
        from core import bip_tools as T
        from core.models import FunctionQuestionnaire
        BehaviorRecord.objects.create(child=self.kid, behavior="ضرب", measure="abc", phase="baseline",
                                      antecedent=list(S.ANTECEDENTS)[0], consequence=list(S.CONSEQUENCES)[2])
        ans = {qid: (3 if fn == "att" else 0) for qid, fn, _ in T.QUESTIONS}
        FunctionQuestionnaire.objects.create(plan=self.p, respondent="x", answers=ans, scores=T.score_questionnaire(ans))
        self.assertEqual(T.function_hypothesis(self.p)["conf"], "low")

    def test_scatter_and_severity(self):
        from core import bip_tools as T
        sc = T.scatterplot(self.p)
        self.assertTrue(sc["rows"])
        sev = S.plan_chart(self.p)["eval"]["severity"]
        self.assertEqual((sev["before"], sev["after"], sev["inj_before"]), (4, 2, 1))

    def test_record_severity_via_api(self):
        self.login("th")
        r = self.client.post(f"/api/children/{self.kid.pk}/behavior/", json.dumps({"behavior": "ضرب", "measure": "freq", "value": 1,
                                                                                  "severity": 5, "injury": True}),
                             content_type="application/json")
        rec = BehaviorRecord.objects.get(pk=r.json()["id"])
        self.assertEqual((rec.severity, rec.injury), (5, True))

    def test_plan_page_renders_new_sections(self):
        self.login("sup")
        r = self.client.get(f"/children/{self.kid.pk}/bip/{self.p.pk}/")
        self.assertContains(r, "المراحل والأحداث على الرسم البياني")
        self.assertContains(r, "التحقق من تطبيق الخطة")
        self.assertContains(r, "متى يحدث السلوك")
        self.assertEqual(self.client.get(f"/children/{self.kid.pk}/bip/{self.p.pk}/questionnaire/").status_code, 200)
        self.assertEqual(self.client.get(f"/children/{self.kid.pk}/bip/{self.p.pk}/fidelity/").status_code, 200)


class ScheduleTests(Base):
    def setUp(self):
        super().setUp()
        from datetime import time as T
        from .models import WorkHours
        self.c1.features_override = {**(self.c1.features_override or {}), "attendance": True}
        self.c1.save()
        self.kidb = Child.objects.create(center=self.c1, name="طفل ثان")
        self.kidb.therapists.add(self.th)
        for wd in (6, 0, 1, 2, 3):  # الأحد–الخميس
            WorkHours.objects.create(center=self.c1, weekday=wd, start=T(8), end=T(16))
        today = timezone.localdate()
        self.sun = today + timedelta(days=(6 - today.weekday()) % 7 + 7)  # أحد بعد أسبوع على الأقل

    def test_conflicts_and_suggestions(self):
        from datetime import time as T
        from . import scheduling as SC
        from .models import Appointment, TimeOff
        Appointment.objects.create(child=self.kid, therapist=self.th, date=self.sun, time=T(10), minutes=60)
        kinds = lambda iss: sorted(i["kind"] for i in iss)
        # الأخصائي مشغول 10:30 مع طفل آخر
        self.assertEqual(kinds(SC.check(self.c1, self.th, self.kidb, self.sun, T(10, 30), 60)), ["therapist"])
        # بعد انتهاء الجلسة متاح
        self.assertEqual(SC.check(self.c1, self.th, self.kidb, self.sun, T(11), 60), [])
        # الطفل نفسه مع أخصائي آخر في وقت متداخل
        self.assertEqual(kinds(SC.check(self.c1, self.th2, self.kid, self.sun, T(10, 15), 30)), ["child"])
        # خارج ساعات العمل: تنبيه غير مانع
        iss = SC.check(self.c1, self.th, self.kidb, self.sun, T(17), 60)
        self.assertEqual((kinds(iss), iss[0]["hard"]), (["hours"], False))
        self.assertEqual(SC.blocking(iss, force=True), [])
        # ساعات خاصة للأخصائي تتقدم على ساعات المركز
        from .models import WorkHours
        WorkHours.objects.create(center=self.c1, user=self.th2, weekday=6, start=T(14), end=T(20))
        self.assertEqual(SC.check(self.c1, self.th2, self.kidb, self.sun, T(17), 60), [])
        self.assertEqual(kinds(SC.check(self.c1, self.th2, self.kidb, self.sun, T(9), 60)), ["hours"])
        # عطلة المركز تمنع، وإجازة أخصائي تمنعه وحده
        TimeOff.objects.create(center=self.c1, start_date=self.sun + timedelta(days=1), end_date=self.sun + timedelta(days=1), reason="عيد")
        self.assertEqual(kinds(SC.check(self.c1, self.th, self.kidb, self.sun + timedelta(days=1), T(9), 60)), ["off"])
        TimeOff.objects.create(center=self.c1, user=self.th, start_date=self.sun + timedelta(days=2), end_date=self.sun + timedelta(days=2))
        self.assertEqual(kinds(SC.check(self.c1, self.th, self.kidb, self.sun + timedelta(days=2), T(9), 60)), ["off"])
        self.assertNotIn("off", kinds(SC.check(self.c1, self.th2, self.kidb, self.sun + timedelta(days=2), T(9), 60)))
        # الأوقات المتاحة تتجنب 10–11 والعطلة
        slots = SC.free_slots(self.c1, self.th, self.kidb, self.sun, 60)
        self.assertIn(SC.mins(T(9)), slots)
        self.assertNotIn(SC.mins(T(10)), slots)
        self.assertNotIn(SC.mins(T(9, 30)), slots)
        self.assertEqual(slots[-1], SC.mins(T(15)))
        sug = SC.suggest(self.c1, self.th, self.kidb, self.sun, T(10), 60)
        self.assertTrue(sug and sug[0]["date"] == f"{self.sun:%Y-%m-%d}")
        self.assertNotIn(f"{self.sun + timedelta(days=1):%Y-%m-%d}", [s["date"] for s in sug])

    def test_package_generation_skips_holidays_and_busy_therapist(self):
        from datetime import time as T
        from .models import Appointment, SessionPackage, TimeOff
        TimeOff.objects.create(center=self.c1, start_date=self.sun, end_date=self.sun, reason="عطلة")
        Appointment.objects.create(child=self.kidb, therapist=self.th, date=self.sun + timedelta(days=7), time=T(16))
        self.login("sup")
        self.client.post(f"/children/{self.kid.pk}/packages/new/", {"size": "4", "start": f"{self.sun:%Y-%m-%d}", "days": ["6"],
                                                                    "time": "16:00", "therapist": str(self.th.pk)})
        p = SessionPackage.objects.get(child=self.kid)
        dates = sorted(a.date for a in p.appointments.all())
        self.assertEqual(len(dates), 4)
        self.assertNotIn(self.sun, dates)  # العطلة
        self.assertNotIn(self.sun + timedelta(days=7), dates)  # الأخصائي مشغول
        self.assertEqual(dates[0], self.sun + timedelta(days=14))

    def test_calendar_book_move_and_permissions(self):
        from .models import Appointment
        self.login("sup")
        r = self.client.get(f"/schedule/?d={self.sun:%Y-%m-%d}")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "موعد جديد")
        self.assertNotContains(r, "<b>الجمعة</b>")  # إجازة أسبوعية بلا مواعيد
        # حجز موعد واحد
        r = self.client.post("/schedule/book/", {"child": self.kid.pk, "therapist": self.th.pk, "date": f"{self.sun:%Y-%m-%d}",
                                                 "time": "10:00", "minutes": "60", "back": "/schedule/"})
        self.assertRedirects(r, "/schedule/", fetch_redirect_response=False)
        a = Appointment.objects.get(child=self.kid)
        # حجز متعارض يُرفض
        self.client.post("/schedule/book/", {"child": self.kidb.pk, "therapist": self.th.pk, "date": f"{self.sun:%Y-%m-%d}", "time": "10:30"})
        self.assertFalse(Appointment.objects.filter(child=self.kidb).exists())
        # خارج الساعات: يُرفض بلا تأكيد ويُقبل بالتأكيد
        self.client.post("/schedule/book/", {"child": self.kidb.pk, "therapist": self.th.pk, "date": f"{self.sun:%Y-%m-%d}", "time": "17:00"})
        self.assertFalse(Appointment.objects.filter(child=self.kidb).exists())
        self.client.post("/schedule/book/", {"child": self.kidb.pk, "therapist": self.th.pk, "date": f"{self.sun:%Y-%m-%d}",
                                             "time": "17:00", "force": "1"})
        b = Appointment.objects.get(child=self.kidb)
        # واجهة التحقق
        j = self.client.post("/schedule/check/", json.dumps({"child": self.kidb.pk, "therapist": self.th.pk, "date": f"{self.sun:%Y-%m-%d}",
                                                             "time": "10:00", "minutes": 60}), content_type="application/json").json()
        self.assertEqual(j["issues"][0]["kind"], "therapist")
        self.assertTrue(j["suggestions"])
        # النقل بالسحب: متعارض 409، ثم متاح
        mv = lambda **kw: self.client.post("/schedule/move/", json.dumps({"id": b.pk, **kw}), content_type="application/json")
        r = mv(date=f"{self.sun:%Y-%m-%d}", time="10:15")
        self.assertEqual(r.status_code, 409)
        self.assertFalse(r.json()["soft"])
        r = mv(date=f"{self.sun:%Y-%m-%d}", time="12:00", therapist=self.th2.pk)
        self.assertEqual(r.status_code, 200)
        b.refresh_from_db()
        self.assertEqual((str(b.time)[:5], b.therapist_id), ("12:00", self.th2.pk))
        # عرض اليوم يعرض الأخصائيين أعمدة
        r = self.client.get(f"/schedule/?view=day&d={self.sun:%Y-%m-%d}")
        self.assertContains(r, self.kid.name)
        self.assertContains(r, f'data-therapist="{self.th2.pk}"')
        # الأخصائي يرى جدوله ولا ينقل ولا يحجز
        self.login("th")
        r = self.client.get(f"/schedule/?d={self.sun:%Y-%m-%d}")
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "موعد جديد")
        self.assertEqual(mv(date=f"{self.sun:%Y-%m-%d}", time="13:00").status_code, 403)
        self.assertEqual(self.client.post("/schedule/book/", {"child": self.kid.pk, "date": f"{self.sun:%Y-%m-%d}", "time": "13:00"}).status_code, 403)
        # مركز آخر لا يصل
        self.login("other")
        self.c2.features_override = {"attendance": True}
        self.c2.save()
        self.assertEqual(self.client.post("/schedule/move/", json.dumps({"id": a.pk, "time": "09:00"}), content_type="application/json").status_code, 404)

    def test_repeat_booking_and_hours_page(self):
        from .models import Appointment, SessionPackage, TimeOff, WorkHours
        SessionPackage.objects.create(child=self.kid, size=6, start_date=self.sun, minutes=45, therapist=self.th)
        self.login("sup")
        self.client.post("/schedule/book/", {"child": self.kid.pk, "therapist": self.th.pk, "date": f"{self.sun:%Y-%m-%d}", "time": "09:00",
                                             "minutes": "45", "repeat": "1", "days": ["6", "1"]})
        appts = list(Appointment.objects.filter(child=self.kid))
        self.assertEqual(len(appts), 6)
        self.assertTrue(all(a.package_id and a.date.weekday() in (6, 1) for a in appts))
        # صفحة الساعات: حفظ وصيغة خاطئة
        r = self.client.post("/schedule/hours/", {"action": "hours", "h_c_6": "8-12، 13:30-17", "h_c_0": "8-16",
                                                  f"own_{self.th2.pk}": "1", f"h_{self.th2.pk}_6": "14-20"})
        self.assertRedirects(r, "/schedule/hours/")
        self.assertEqual(WorkHours.objects.filter(center=self.c1, user__isnull=True).count(), 3)
        self.assertEqual(WorkHours.objects.filter(user=self.th2).count(), 1)
        self.client.post("/schedule/hours/", {"action": "hours", "h_c_6": "صباحاً"})
        self.assertEqual(WorkHours.objects.filter(center=self.c1).count(), 4)  # لم يتغير
        self.assertContains(self.client.get("/schedule/hours/"), "8-12، 13:30-17")
        self.client.post("/schedule/hours/", {"action": "off", "start": f"{self.sun:%Y-%m-%d}", "reason": "عيد"})
        self.assertTrue(TimeOff.objects.filter(center=self.c1, user__isnull=True, reason="عيد").exists())
        self.login("th")
        self.assertEqual(self.client.get("/schedule/hours/").status_code, 403)

    def test_hidden_without_feature(self):
        self.c1.features_override = {}
        self.c1.save()
        self.login("sup")
        self.assertEqual(self.client.get("/schedule/").status_code, 402)
        self.assertNotContains(self.client.get("/children/"), "/schedule/")


class ScheduleDayTimesTests(Base):
    def setUp(self):
        super().setUp()
        self.c1.features_override = {"attendance": True}
        self.c1.save()
        today = timezone.localdate()
        self.sun = today + timedelta(days=(6 - today.weekday()) % 7 + 7)

    def test_repeat_with_time_per_day(self):
        from .models import Appointment, SessionPackage
        SessionPackage.objects.create(child=self.kid, size=4, start_date=self.sun, therapist=self.th)
        self.login("sup")
        self.client.post("/schedule/book/", {"child": self.kid.pk, "therapist": self.th.pk, "date": f"{self.sun:%Y-%m-%d}",
                                             "time": "16:00", "repeat": "1", "days": ["6", "1"], "time_6": "16:00", "time_1": "10:00"})
        got = {(a.date.weekday(), str(a.time)[:5]) for a in Appointment.objects.filter(child=self.kid)}
        self.assertEqual(got, {(6, "16:00"), (1, "10:00")})
        self.assertEqual(Appointment.objects.filter(child=self.kid).count(), 4)

    def test_package_form_time_per_day(self):
        from .models import Appointment
        self.login("sup")
        self.client.post(f"/children/{self.kid.pk}/packages/new/", {"size": "4", "start": f"{self.sun:%Y-%m-%d}", "days": ["6", "1"],
                                                                    "time": "16:00", "time_1": "10:00"})
        got = {(a.date.weekday(), str(a.time)[:5]) for a in Appointment.objects.filter(child=self.kid)}
        self.assertEqual(got, {(6, "16:00"), (1, "10:00")})


class ScheduleEdgeTests(Base):
    """حالات حدّية للجدول."""

    def setUp(self):
        super().setUp()
        from datetime import time as T
        from .models import WorkHours
        self.c1.features_override = {"attendance": True}
        self.c1.save()
        self.kidb = Child.objects.create(center=self.c1, name="طفل ب")
        for wd in (6, 0, 1, 2, 3):
            WorkHours.objects.create(center=self.c1, weekday=wd, start=T(8), end=T(13))
            WorkHours.objects.create(center=self.c1, weekday=wd, start=T(14), end=T(16))
        today = timezone.localdate()
        self.sun = today + timedelta(days=(6 - today.weekday()) % 7 + 7)

    def kinds(self, th, kid, d, t, m=60, exclude=None):
        from . import scheduling as SC
        return sorted(i["kind"] for i in SC.check(self.c1, th, kid, d, t, m, exclude=exclude))

    def test_boundaries_breaks_and_back_to_back(self):
        from datetime import time as T
        from .models import Appointment
        # ينتهي مع نهاية الدوام بالضبط: مسموح. يتجاوزه بربع ساعة: تنبيه
        self.assertEqual(self.kinds(self.th, self.kid, self.sun, T(15)), [])
        self.assertEqual(self.kinds(self.th, self.kid, self.sun, T(15, 15)), ["hours"])
        # يبدأ مع بداية الدوام: مسموح، وقبلها: تنبيه
        self.assertEqual(self.kinds(self.th, self.kid, self.sun, T(8)), [])
        self.assertEqual(self.kinds(self.th, self.kid, self.sun, T(7, 45)), ["hours"])
        # يقطع الاستراحة 13–14: تنبيه، وبعدها مباشرة: مسموح
        self.assertEqual(self.kinds(self.th, self.kid, self.sun, T(12, 30)), ["hours"])
        self.assertEqual(self.kinds(self.th, self.kid, self.sun, T(14)), [])
        # متتاليان بلا تداخل (10–11 ثم 11–12): مسموح، وبتداخل دقيقة واحدة: ممنوع
        Appointment.objects.create(child=self.kid, therapist=self.th, date=self.sun, time=T(10), minutes=60)
        self.assertEqual(self.kinds(self.th, self.kidb, self.sun, T(11)), [])
        self.assertEqual(self.kinds(self.th, self.kidb, self.sun, T(9)), [])
        self.assertEqual(self.kinds(self.th, self.kidb, self.sun, T(10, 59), 1), ["therapist"])
        self.assertEqual(self.kinds(self.th, self.kidb, self.sun, T(9, 1)), ["therapist"])
        # الجمعة يوم إجازة أسبوعية: تنبيه
        self.assertEqual(self.kinds(self.th, self.kid, self.sun + timedelta(days=5), T(10)), ["hours"])

    def test_duration_from_package_and_absent_frees_slot(self):
        from datetime import time as T
        from .models import Appointment, SessionPackage
        p = SessionPackage.objects.create(child=self.kid, size=12, start_date=self.sun, minutes=45)
        a = Appointment.objects.create(package=p, child=self.kid, therapist=self.th, date=self.sun, time=T(10))
        self.assertEqual(self.kinds(self.th, self.kidb, self.sun, T(10, 45)), [])  # الباقة 45 دقيقة
        self.assertEqual(self.kinds(self.th, self.kidb, self.sun, T(10, 30)), ["therapist"])
        a.status, a.reason = "absent", "family"
        a.save()
        self.assertEqual(self.kinds(self.th, self.kidb, self.sun, T(10)), [])  # الغياب لا يشغل الوقت
        a.status = "attended"
        a.save()
        self.assertEqual(self.kinds(self.th, self.kidb, self.sun, T(10)), ["therapist"])  # الحضور يشغله

    def test_partial_leave_and_untimed(self):
        from datetime import time as T
        from .models import Appointment, TimeOff
        TimeOff.objects.create(center=self.c1, user=self.th, start_date=self.sun, end_date=self.sun, start_time=T(14), end_time=T(16))
        self.assertEqual(self.kinds(self.th, self.kid, self.sun, T(10)), [])
        self.assertEqual(self.kinds(self.th, self.kid, self.sun, T(15)), ["off"])
        self.assertEqual(self.kinds(self.th, self.kid, self.sun, T(13, 30)), ["hours", "off"])
        # إجازة ممتدة عدة أيام
        TimeOff.objects.create(center=self.c1, start_date=self.sun + timedelta(days=1), end_date=self.sun + timedelta(days=3))
        for i in (1, 2, 3):
            self.assertEqual(self.kinds(self.th2, self.kidb, self.sun + timedelta(days=i), T(9)), ["off"])
        self.assertEqual(self.kinds(self.th2, self.kidb, self.sun + timedelta(days=4), T(9)), [])
        # موعد بلا وقت للطفل يمنع حجزاً آخر له في اليوم نفسه
        Appointment.objects.create(child=self.kidb, date=self.sun + timedelta(days=7))
        self.assertEqual(self.kinds(self.th2, self.kidb, self.sun + timedelta(days=7), T(9)), ["child"])

    def test_move_onto_itself_and_status_guard(self):
        from datetime import time as T
        from .models import Appointment
        a = Appointment.objects.create(child=self.kid, therapist=self.th, date=self.sun, time=T(10), minutes=60)
        self.assertEqual(self.kinds(self.th, self.kid, self.sun, T(10, 30), exclude=a), [])  # لا يتعارض مع نفسه
        self.login("sup")
        mv = lambda **kw: self.client.post("/schedule/move/", json.dumps({"id": a.pk, **kw}), content_type="application/json")
        self.assertEqual(mv(date=f"{self.sun:%Y-%m-%d}", time="10:30").status_code, 200)
        a.status = "attended"
        a.save()
        self.assertEqual(mv(date=f"{self.sun:%Y-%m-%d}", time="11:00").status_code, 400)  # المسجَّل حضوره لا يُنقل
        # موعد غير موجود أو لطفل لا يراه
        self.assertEqual(self.client.post("/schedule/move/", json.dumps({"id": 999999}), content_type="application/json").status_code, 404)

    def test_year_boundary_repeat_and_week_view(self):
        from datetime import date as D, time as T
        from .models import Appointment, SessionPackage
        from .views_schedule import week_start
        self.assertEqual(week_start(D(2027, 1, 1)), D(2026, 12, 27))  # الجمعة 1 يناير ← الأحد 27 ديسمبر
        self.assertEqual(week_start(D(2026, 12, 27)), D(2026, 12, 27))
        p = SessionPackage.objects.create(child=self.kid, size=6, start_date=D(2026, 12, 20), therapist=self.th)
        from . import attendance as A
        made = A.generate(p, ["6", "2"], T(9), start=D(2026, 12, 27))
        self.assertEqual([a.date for a in made][:3], [D(2026, 12, 27), D(2026, 12, 30), D(2027, 1, 3)])
        self.login("sup")
        r = self.client.get("/schedule/?d=2027-01-01")
        self.assertContains(r, "12-27")
        self.assertContains(r, "12-31")
        self.assertEqual(self.client.get("/schedule/?d=2027-01-01&view=day").status_code, 200)
        self.assertEqual(self.client.get("/schedule/?d=not-a-date").status_code, 200)  # تاريخ غير صالح: اليوم

    def test_bad_inputs_are_rejected_safely(self):
        from .models import Appointment
        from .views_schedule import parse_ranges
        self.assertEqual(parse_ranges("8-12، 13:30-17"), [(480, 720), (810, 1020)])
        self.assertEqual(parse_ranges(""), [])
        self.assertIsNone(parse_ranges("12-8"))  # النهاية قبل البداية
        self.assertIsNone(parse_ranges("8-12، 11-14"))  # فترتان متداخلتان
        self.assertIsNone(parse_ranges("8-25"))
        self.login("sup")
        for data in ({"child": self.kid.pk, "date": "x", "time": "10:00"}, {"child": self.kid.pk, "date": f"{self.sun:%Y-%m-%d}", "time": "25:00"},
                     {"child": self.kid.pk, "date": f"{self.sun:%Y-%m-%d}", "time": "10:00", "minutes": "abc", "therapist": "zz"}):
            self.assertEqual(self.client.post("/schedule/book/", data).status_code, 302)
        self.assertEqual(Appointment.objects.filter(child=self.kid).count(), 1)  # فقط الحجز ذو المدة غير الصالحة (60 افتراضياً)
        self.assertEqual(self.client.post("/schedule/book/", {"child": self.kid2.pk, "date": f"{self.sun:%Y-%m-%d}", "time": "10:00"}).status_code, 404)
        self.assertEqual(self.client.post("/schedule/move/", "not json", content_type="application/json").status_code, 404)
# ------------------------------------------------------------------ دليل الاستخدام
class GuideCoverageTests(TestCase):
    """يفشل إذا أُضيفت صفحة أو تبويب في ملف الطفل بلا شرح في core/guide/articles."""

    def test_every_page_has_a_guide_article(self):
        from django.urls import get_resolver
        from . import guide as G
        names = {p.name for p in get_resolver().url_patterns if getattr(p, "name", None)}
        covered = {pg.split("#")[0] for a in G.articles().values() for pg in a["pages"]}
        missing = sorted(n for n in names - covered if not n.startswith(G.NOT_DOCUMENTED_PREFIXES))
        self.assertEqual(missing, [], "صفحات بلا شرح في دليل الاستخدام. أضف اسمها إلى pages في مقالة مناسبة "
                                      "داخل core/guide/articles (أو أنشئ مقالة)، وسجّل الإضافة في core/guide/CHANGELOG.md")

    def test_every_child_tab_has_a_guide_article(self):
        from . import guide as G
        from .views import TABS
        covered = {pg for a in G.articles().values() for pg in a["pages"]}
        missing = [k for k, _ in TABS if f"child#{k}" not in covered]
        self.assertEqual(missing, [], "تبويبات في ملف الطفل بلا شرح: أضف child#<التبويب> إلى pages في مقالة الدليل")

    def test_guide_references_are_valid(self):
        import re
        from django.urls import get_resolver
        from . import guide as G
        from .views import TABS
        G.reload()
        names = {p.name for p in get_resolver().url_patterns if getattr(p, "name", None)}
        tabs = {k for k, _ in TABS}
        arts = G.articles()
        self.assertGreater(len(arts), 10)
        for a in arts.values():
            for pg in a["pages"]:
                name, _, tab = pg.partition("#")
                self.assertIn(name, names, f"{a['slug']}: صفحة غير موجودة {pg}")
                if tab:
                    self.assertIn(tab, tabs, f"{a['slug']}: تبويب غير موجود {pg}")
            if a["feature"]:
                self.assertIn(a["feature"], P.FEATURES, f"{a['slug']}: ميزة غير معروفة {a['feature']}")
            for slug in re.findall(r"\]\(help:([a-z0-9\-]+)", a["body"]):
                self.assertIn(slug, arts, f"{a['slug']}: رابط لمقالة غير موجودة {slug}")
            for name in re.findall(r"\]\(page:([a-z0-9_]+)", a["body"]):
                self.assertIn(name, names, f"{a['slug']}: رابط لصفحة غير موجودة {name}")
        ch = G.changes()
        self.assertTrue(ch, "CHANGELOG.md فارغ")
        for c in ch:
            if c["article"]:
                self.assertIn(c["article"], arts, f"ما الجديد «{c['title']}»: مقالة غير موجودة")
            if c["feature"]:
                self.assertIn(c["feature"], P.FEATURES)

    def test_every_role_has_a_guide(self):
        from . import guide as G
        for role in G.ROLE_KEYS:
            self.assertTrue(G.for_role(role, None), f"لا توجد مقالات لدور {role}")


class GuidePagesTests(Base):
    def test_guide_is_filtered_by_role(self):
        self.login("th")
        r = self.client.get("/help/")
        self.assertContains(r, "الجلسة الحية")
        self.assertNotContains(r, "متابعة تقدم طفلكم")  # مقالة ولي الأمر
        self.assertNotContains(r, "الإعدادات والصلاحيات والباقة")  # مقالة مدير المركز
        self.login("par")
        r = self.client.get("/help/")
        self.assertContains(r, "متابعة تقدم طفلكم")
        self.assertNotContains(r, "الجلسة الحية")
        # ولي الأمر لا يعاين أدوار الفريق
        self.assertNotContains(self.client.get("/help/?role=center_admin"), "الإعدادات والصلاحيات والباقة")
        self.assertEqual(self.client.get("/help/live-session/").status_code, 404)

    def test_role_blocks_inside_article(self):
        self.login("th")
        body = self.client.get("/help/getting-started/").content.decode()
        self.assertIn("ترى الأطفال المسندين إليك فقط", body)
        self.assertNotIn("خطواتك الأولى بالترتيب", body)  # فقرة مدير المركز
        self.login("sup")  # المشرف يعاين دليل الأخصائي
        body = self.client.get("/help/getting-started/?role=therapist").content.decode()
        self.assertIn("ترى الأطفال المسندين إليك فقط", body)

    def test_article_hidden_when_feature_not_in_plan(self):
        self.login("sup")
        self.assertFalse(P.has_feature(self.c1, "attendance"))
        self.assertEqual(self.client.get("/help/attendance/").status_code, 404)
        self.c1.features_override = {"attendance": True}
        self.c1.save()
        self.assertEqual(self.client.get("/help/attendance/").status_code, 200)

    def test_whats_new_is_hidden_for_now(self):
        from . import guide as G
        self.assertFalse(G.SHOW_NEWS)
        User.objects.filter(username="th").update(date_joined=timezone.now() - timedelta(days=3650))
        self.login("th")
        self.assertNotContains(self.client.get("/children/"), "جديد في أبعاد")
        self.assertNotContains(self.client.get("/help/"), "ما الجديد")
        self.assertRedirects(self.client.get("/help/new/"), "/help/")

    @patch("core.guide.SHOW_NEWS", True)
    def test_whats_new_badge_until_visited(self):
        User.objects.filter(username="th").update(date_joined=timezone.now() - timedelta(days=3650))
        self.login("th")
        r = self.client.get("/children/")
        self.assertContains(r, "جديد في أبعاد")
        self.client.get("/help/new/")
        th = User.objects.get(username="th")
        self.assertGreaterEqual(th.guide_seen, timezone.localdate())
        self.assertNotContains(self.client.get("/children/"), "جديد في أبعاد")

    @patch("core.guide.SHOW_NEWS", True)
    def test_new_account_is_not_flooded_with_old_news(self):
        self.login("th2")  # أُنشئ الآن: لا يرى إضافات أقدم من انضمامه
        User.objects.filter(username="th2").update(date_joined=timezone.now() + timedelta(days=1))
        self.assertNotContains(self.client.get("/children/"), "جديد في أبعاد")

    def test_page_help_button_opens_matching_article(self):
        self.login("th")
        self.assertContains(self.client.get("/children/"), "/help/children-list/")
        self.assertContains(self.client.get(f"/children/{self.kid.pk}/?tab=behavior"), "/help/behavior/")
        self.login("par")
        self.assertContains(self.client.get(f"/parent/child/{self.kid.pk}/"), "/help/parent-portal/")

    def test_search_and_print(self):
        self.login("th")
        r = self.client.get("/help/", {"q": "التلقين"})
        self.assertContains(r, "نتائج")
        self.assertContains(r, "/help/live-session/")
        r = self.client.get("/help/print/?role=therapist")
        self.assertContains(r, "دليل الأخصائي")
        self.assertContains(r, "الجلسة الحية")

    def test_renderer_escapes_html(self):
        from . import guide as G
        html = G.render("نص <script>alert(1)</script> **غامق**\n\n- بند\n\n> ملاحظة")
        self.assertNotIn("<script>", html)
        self.assertIn("<b>غامق</b>", html)
        self.assertIn("<li>بند</li>", html)
        self.assertIn('class="gtip"', html)
        nested = G.render("1. أولاً\n2. اختر:\n   - أ\n   - ب\n3. ثالثاً")
        self.assertEqual(nested.count("<ol>"), 1)
        self.assertIn("<li>اختر:<ul><li>أ</li><li>ب</li></ul></li><li>ثالثاً</li>", nested)


class ProNetworkTests(Base):
    def test_profile_edit_credentials_verify_founder(self):
        from .models import Credential, ProProfile
        self.login("th")
        r = self.client.get("/network/")
        self.assertContains(r, "الشبكة المهنية")
        p = ProProfile.objects.get(user=self.th)
        self.client.post("/network/me/", {"action": "profile", "headline": "أخصائي تحليل سلوك", "discipline": "aba",
                                          "bio": "خبرة في التدخل المبكر وبرامج التواصل للأطفال ذوي التوحد.", "country": "SA",
                                          "city": "الرياض", "years": "6", "languages": "العربية", "visibility": "public",
                                          "show_stats": "on", "show_contact": "on", "offers_supervision": "on"})
        p.refresh_from_db()
        self.assertEqual((p.headline, p.city, p.years, p.visibility, p.offers_supervision), ("أخصائي تحليل سلوك", "الرياض", 6, "public", True))
        self.client.post("/network/me/", {"action": "cred", "c-kind": "cert", "c-title": "BCBA", "c-issuer": "BACB", "c-year": "2022"})
        c = Credential.objects.get()
        self.assertEqual(c.status, "pending")
        self.assertFalse(p.verified)
        # غير مدير المنصة لا يوثّق
        self.assertNotEqual(self.client.get("/platform/network/verify/").status_code, 200)
        plat = User.objects.create_user("platn", password=PW, role="platform")
        self.client.force_login(plat)
        self.assertContains(self.client.get("/platform/network/verify/"), "BCBA")
        self.client.post("/platform/network/verify/", {"cid": c.pk, "action": "verify"})
        p.refresh_from_db()
        self.assertTrue(p.verified)
        self.assertEqual((p.founder_no, p.is_featured), (1, True))
        self.assertTrue(self.th.notifications.filter(text__contains="العضو المؤسس رقم 1").exists())

    def test_public_profile_privacy_and_contact_by_plan(self):
        from . import network as N
        p = N.profile_for(self.th)
        p.visibility = "members"
        p.save()
        self.th.email, self.th.phone = "th@x.sa", "+966501234567"
        self.th.save()
        # زائر غير مسجّل: ملف للأعضاء فقط ← صفحة الدخول
        r = self.client.get(f"/p/{p.slug}/")
        self.assertEqual(r.status_code, 302)
        p.visibility = "public"
        p.save()
        r = self.client.get(f"/p/{p.slug}/")
        self.assertContains(r, self.th.name)
        self.assertNotContains(r, "th@x.sa")
        self.assertContains(r, "سجّل الدخول")
        # مركز بباقة انطلاقة: لا يرى وسيلة التواصل
        self.c2.plan = "free"
        self.c2.save()
        self.client.force_login(self.c2.users.get(username="other"))
        r = self.client.get(f"/p/{p.slug}/")
        self.assertNotContains(r, "th@x.sa")
        self.assertContains(r, "باقة المحترف والمؤسسات")
        # مركز بباقة المحترف: يرى التواصل
        self.c2.plan = "pro"
        self.c2.save()
        self.assertContains(self.client.get(f"/p/{p.slug}/"), "th@x.sa")
        # مخفي: لا يظهر لغير صاحبه
        p.visibility = "hidden"
        p.save()
        self.assertEqual(self.client.get(f"/p/{p.slug}/").status_code, 404)
        self.client.force_login(self.th)
        self.assertEqual(self.client.get(f"/p/{p.slug}/").status_code, 200)

    def test_stats_no_child_data_and_parent_blocked(self):
        from . import network as N
        self.login("th")
        body = {"location": "center", "blocks": [{"goal": self.goal.pk, "phase": "training", "seq": ["+", "-", "+"]}]}
        self.client.post(f"/api/children/{self.kid.pk}/session/", json.dumps(body), content_type="application/json")
        st = N.stats(self.th)
        self.assertEqual((st["sessions"], st["children"], st["trials"]), (1, 1, 3))
        p = N.profile_for(self.th)
        p.visibility = "members"
        p.save()
        self.login("sup")
        r = self.client.get(f"/p/{p.slug}/")
        self.assertContains(r, "سجل الإنجاز")
        self.assertNotContains(r, self.kid.name)
        self.login("par")
        self.assertEqual(self.client.get("/network/").status_code, 403)


class ScheduleServicesTests(Base):
    def setUp(self):
        super().setUp()
        from datetime import time as T
        from .models import Service, WorkHours
        self.c1.features_override = {"attendance": True}
        self.c1.save()
        self.kidb = Child.objects.create(center=self.c1, name="طفل ب")
        for wd in (6, 0, 1, 2, 3):
            WorkHours.objects.create(center=self.c1, weekday=wd, start=T(8), end=T(18))
        self.aba = Service.objects.create(center=self.c1, name="تحليل السلوك", minutes=60, buffer_after=15)
        self.aba.providers.add(self.th)
        self.speech = Service.objects.create(center=self.c1, name="النطق", minutes=45, buffer_before=10)
        self.speech.providers.add(self.th2)
        today = timezone.localdate()
        self.sun = today + timedelta(days=(6 - today.weekday()) % 7 + 7)

    def kinds(self, th, kid, t, m=None, sv=None, d=None):
        from . import scheduling as SC
        return sorted(i["kind"] for i in SC.check(self.c1, th, kid, d or self.sun, t, m, service=sv))

    def test_buffers_and_providers(self):
        from datetime import time as T
        from .models import Appointment
        Appointment.objects.create(child=self.kid, therapist=self.th, date=self.sun, time=T(10), service=self.aba)
        # مدة الخدمة الافتراضية: 60 دقيقة → 10–11، والفاصل بعدها 15 دقيقة → الأخصائي مشغول حتى 11:15
        self.assertEqual(self.kinds(self.th, self.kidb, T(11), sv=self.aba), ["therapist"])
        self.assertEqual(self.kinds(self.th, self.kidb, T(11, 15), sv=self.aba), [])
        # الفاصل للأخصائي فقط: الطفل نفسه يستطيع جلسة نطق مع أخصائي آخر 11:00 مباشرة
        self.assertEqual(self.kinds(self.th2, self.kid, T(11), sv=self.speech), [])
        # فاصل «قبل» للخدمة الجديدة: النطق يحتاج 10 دقائق قبله → 11:20 مع th يتعارض مع انشغاله حتى 11:15؟ لا (11:10 ≥ 11:15؟ لا) → يتعارض
        self.assertEqual(self.kinds(self.th, self.kidb, T(11, 20), sv=self.speech), ["service", "therapist"])
        self.assertEqual(self.kinds(self.th, self.kidb, T(11, 25), sv=self.speech), ["service"])
        # أخصائي غير معيّن للخدمة: تنبيه غير مانع
        from . import scheduling as SC
        iss = SC.check(self.c1, self.th2, self.kidb, self.sun, T(14), None, service=self.aba)
        self.assertEqual([(i["kind"], i["hard"]) for i in iss], [("service", False)])
        # خدمة بلا أخصائيين معيّنين: أي أخصائي
        from .models import Service
        ot = Service.objects.create(center=self.c1, name="وظيفي")
        self.assertEqual(self.kinds(self.th2, self.kidb, T(15), sv=ot), [])
        # الأوقات المتاحة تحترم الفاصل
        slots = SC.free_slots(self.c1, self.th, self.kidb, self.sun, service=self.aba)
        self.assertNotIn(SC.mins(T(11)), slots)
        self.assertIn(SC.mins(T(11, 15)), slots)
        self.assertNotIn(SC.mins(T(9, 15)), slots)  # 9:15–10:15 يتداخل
        self.assertIn(SC.mins(T(8)), slots)  # 8–9 + فاصل 15 = 9:15 قبل 10

    def test_two_services_same_day_from_packages(self):
        from datetime import time as T
        from . import attendance as A
        from .models import Appointment, SessionPackage
        p1 = SessionPackage.objects.create(child=self.kid, size=2, start_date=self.sun, therapist=self.th, service=self.aba)
        p2 = SessionPackage.objects.create(child=self.kid, size=2, start_date=self.sun, therapist=self.th2, service=self.speech, minutes=45)
        A.generate(p1, ["6"], T(9))
        A.generate(p2, ["6"], T(11))
        appts = list(Appointment.objects.filter(child=self.kid).order_by("date", "time"))
        self.assertEqual(len(appts), 4)
        self.assertEqual(appts[0].date, appts[1].date)  # جلستان في اليوم نفسه لخدمتين
        self.assertEqual({a.service_id for a in appts}, {self.aba.pk, self.speech.pk})
        # نفس الخدمة لا تتكرر في اليوم نفسه
        p3 = SessionPackage.objects.create(child=self.kid, size=1, start_date=self.sun, therapist=self.th, service=self.aba)
        made = A.generate(p3, ["6"], T(15))
        self.assertNotIn(self.sun, [a.date for a in made])
        # وقت متداخل لخدمة أخرى في اليوم نفسه: يُتجاوز
        p4 = SessionPackage.objects.create(child=self.kidb, size=1, start_date=self.sun, therapist=self.th2, service=self.speech)
        from .models import Service
        ot = Service.objects.create(center=self.c1, name="وظيفي")
        p5 = SessionPackage.objects.create(child=self.kid, size=1, start_date=self.sun, therapist=self.th2, service=ot)
        made = A.generate(p5, ["6"], T(11, 15))  # الطفل في جلسة نطق 11:00–11:45
        self.assertNotEqual(made[0].date, self.sun)

    def test_booking_with_service_picks_matching_package(self):
        from .models import Appointment, SessionPackage
        p_aba = SessionPackage.objects.create(child=self.kid, size=4, start_date=self.sun, service=self.aba)
        p_sp = SessionPackage.objects.create(child=self.kid, size=4, start_date=self.sun, service=self.speech, minutes=45)
        self.login("sup")
        self.client.post("/schedule/book/", {"child": self.kid.pk, "service": self.speech.pk, "therapist": self.th2.pk,
                                             "date": f"{self.sun:%Y-%m-%d}", "time": "11:00", "minutes": "45"})
        a = Appointment.objects.get(child=self.kid)
        self.assertEqual((a.package_id, a.service_id), (p_sp.pk, self.speech.pk))
        self.client.post("/schedule/book/", {"child": self.kid.pk, "service": self.aba.pk, "therapist": self.th.pk,
                                             "date": f"{self.sun:%Y-%m-%d}", "time": "09:00"})
        b = Appointment.objects.get(child=self.kid, service=self.aba)
        self.assertEqual(b.package_id, p_aba.pk)
        # أخصائي غير معيّن: يُرفض بلا تأكيد ويُقبل بالتأكيد
        self.client.post("/schedule/book/", {"child": self.kidb.pk, "service": self.aba.pk, "therapist": self.th2.pk,
                                             "date": f"{self.sun:%Y-%m-%d}", "time": "14:00"})
        self.assertFalse(Appointment.objects.filter(child=self.kidb).exists())
        self.client.post("/schedule/book/", {"child": self.kidb.pk, "service": self.aba.pk, "therapist": self.th2.pk,
                                             "date": f"{self.sun:%Y-%m-%d}", "time": "14:00", "force": "1"})
        self.assertTrue(Appointment.objects.filter(child=self.kidb, service=self.aba).exists())
        # الجدول يعرض الخدمة ويصفّي بها
        r = self.client.get(f"/schedule/?d={self.sun:%Y-%m-%d}")
        self.assertContains(r, "· النطق")
        r = self.client.get(f"/schedule/?d={self.sun:%Y-%m-%d}&s={self.speech.pk}")
        self.assertContains(r, "· النطق")
        self.assertNotContains(r, "· تحليل السلوك")
        # واجهة التحقق تستقبل الخدمة
        j = self.client.post("/schedule/check/", json.dumps({"child": self.kidb.pk, "therapist": self.th.pk, "service": self.aba.pk,
                                                             "date": f"{self.sun:%Y-%m-%d}", "time": "10:00"}), content_type="application/json").json()
        self.assertEqual(j["issues"][0]["kind"], "therapist")  # 9–10 + فاصل 15

    def test_services_page_and_package_form(self):
        from .models import Service, SessionPackage
        self.login("sup")
        r = self.client.post("/schedule/services/", {"action": "save", "name": "العلاج الوظيفي", "minutes": "50", "before": "5",
                                                     "after": "10", "color": "#7c3aed", "providers": [self.th.pk, self.th2.pk]})
        self.assertRedirects(r, "/schedule/services/")
        ot = Service.objects.get(name="العلاج الوظيفي")
        self.assertEqual((ot.minutes, ot.buffer_before, ot.buffer_after, ot.color, ot.providers.count()), (50, 5, 10, "#7c3aed", 2))
        self.client.post("/schedule/services/", {"action": "save", "id": ot.pk, "name": "وظيفي", "minutes": "999", "color": "red", "active": "1"})
        ot.refresh_from_db()
        self.assertEqual((ot.name, ot.minutes, ot.color, ot.providers.count()), ("وظيفي", 240, "#7c3aed", 0))
        self.client.post("/schedule/services/", {"action": "toggle", "id": ot.pk})
        ot.refresh_from_db()
        self.assertFalse(ot.is_active)
        self.assertContains(self.client.get("/schedule/services/"), "موقوفة")
        # باقة بخدمة من ملف الطفل
        self.client.post(f"/children/{self.kid.pk}/packages/new/", {"size": "12", "service": self.speech.pk, "minutes": "45"})
        self.assertEqual(SessionPackage.objects.get(child=self.kid).service_id, self.speech.pk)
        self.assertContains(self.client.get(f"/children/{self.kid.pk}/?tab=attendance"), "النطق")
        # خدمة مركز آخر لا تُقبل
        other = Service.objects.create(center=self.c2, name="غريبة")
        self.client.post(f"/children/{self.kid.pk}/packages/new/", {"size": "12", "service": other.pk})
        self.assertIsNone(SessionPackage.objects.filter(child=self.kid).order_by("-id")[0].service_id)
        self.assertEqual(self.client.post("/schedule/services/", {"action": "toggle", "id": other.pk}).status_code, 302)
        other.refresh_from_db()
        self.assertTrue(other.is_active)
        # الأخصائي لا يدير الخدمات
        self.login("th")
        self.assertEqual(self.client.get("/schedule/services/").status_code, 403)
class ProPublicPageTests(Base):
    def test_visitor_sees_only_public_profiles_and_filters(self):
        from . import network as N
        self.th.display_name, self.sup.display_name = "ريم الحربي", "خالد الزهراني"
        self.th.save()
        self.sup.save()
        a = N.profile_for(self.th)
        a.visibility, a.city, a.discipline, a.headline = "public", "جدة", "slp", "أخصائي تخاطب"
        a.save()
        b = N.profile_for(self.sup)
        b.visibility, b.city = "members", "الرياض"
        b.save()
        r = self.client.get("/pro/")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, self.th.name)
        self.assertNotContains(r, self.sup.name)
        self.assertContains(r, "انضم مجاناً")
        r = self.client.get("/pro/?discipline=slp&city=جدة")
        self.assertContains(r, "أخصائيو التخاطب والنطق في جدة")
        self.assertContains(r, self.th.name)
        self.assertNotContains(self.client.get("/pro/?discipline=ot"), self.th.name)
        # العضو المسجّل يرى ملفات «للأعضاء» أيضاً
        self.login("th")
        r = self.client.get("/pro/")
        self.assertContains(r, self.sup.name)
        self.assertContains(r, "أكمل ملفك")


class OBMTests(Base):
    """إدارة الأداء: سلامة التطبيق، الإشراف، التدريب BST، بطاقة الأداء، التشخيص، الأهداف، التقدير، ونظام الأداء."""

    def setUp(self):
        super().setUp()
        self.c1.plan = "center"
        self.c1.save()

    def test_pages_render_for_supervisor_and_therapist(self):
        self.login("sup")
        for url in ["/integrity/", "/integrity/new/", "/integrity/procedures/", "/supervision/", "/training/", "/training/module/new/",
                    "/performance/", "/performance/settings/", "/performance/system/", f"/performance/{self.th.pk}/",
                    "/performance/diagnosis/", "/performance/diagnosis/new/", "/recognition/", "/my/performance/"]:
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.login("th")
        self.assertEqual(self.client.get("/my/performance/").status_code, 200)
        self.assertEqual(self.client.get("/recognition/").status_code, 200)
        for url in ["/integrity/", "/supervision/", "/training/", "/performance/", "/performance/diagnosis/", f"/performance/{self.th2.pk}/"]:
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_plan_gating(self):
        self.c1.plan = "pro"
        self.c1.save()
        self.login("sup")
        self.assertEqual(self.client.get("/integrity/").status_code, 200)
        self.assertEqual(self.client.get("/supervision/").status_code, 200)
        self.assertEqual(self.client.get("/performance/").status_code, 402)
        self.assertEqual(self.client.get("/performance/diagnosis/").status_code, 402)
        self.assertEqual(self.client.get("/performance/system/").status_code, 402)
        self.c1.plan = "free"
        self.c1.save()
        self.assertEqual(self.client.get("/integrity/").status_code, 402)

    def test_other_center_staff_isolated(self):
        self.login("other")
        self.assertEqual(self.client.get(f"/performance/{self.th.pk}/").status_code, 404)

    def test_integrity_check_feeds_feedback_and_scorecard(self):
        from . import obm as O
        from .models import IntegrityCheck, IntegrityProcedure, PerformanceFeedback, Notification
        self.login("sup")
        self.client.get("/integrity/")
        proc = IntegrityProcedure.objects.filter(center=self.c1).first()
        data = {"procedure": proc.pk, "staff": self.th.pk, "child": self.kid.pk, "i0": "1", "i1": "1", "i2": "1", "i3": "0", "i4": "",
                "praise": "قدّم المعزز فوراً", "corrective": "انتظر قبل التلقين"}
        r = self.client.post("/integrity/new/", data)
        chk = IntegrityCheck.objects.get()
        self.assertRedirects(r, f"/integrity/{chk.pk}/", fetch_redirect_response=False)
        self.assertEqual(chk.pct, 75.0)
        fb = PerformanceFeedback.objects.get(staff=self.th)
        self.assertEqual((fb.kind, fb.source), ("both", "integrity"))
        self.assertTrue(Notification.objects.filter(user=self.th, url=f"/integrity/{chk.pk}/").exists())
        today = timezone.localdate()
        self.assertEqual(O.metric_value(self.c1, self.th, "integrity", today.replace(day=1), today), 75.0)
        # الأخصائي يطّلع فيُعلَّم الاطلاع على التغذية الراجعة المرتبطة
        self.login("th")
        self.client.post(f"/integrity/{chk.pk}/")
        fb.refresh_from_db()
        self.assertIsNotNone(fb.acknowledged_at)
        # لا يرى ملاحظة زميله
        self.login("th2")
        self.assertEqual(self.client.get(f"/integrity/{chk.pk}/").status_code, 403)

    def test_supervision_percentage_and_signature(self):
        from datetime import datetime, time
        from . import obm as O
        from .models import Session, SupervisionLog
        now = timezone.now()
        start = now.replace(hour=9, minute=0, second=0, microsecond=0) if now.hour > 12 else now - timedelta(hours=3)
        Session.objects.create(child=self.kid, therapist=self.th, started_at=start, ended_at=start + timedelta(minutes=600))
        self.login("sup")
        self.client.post("/supervision/new/", {"supervisee": self.th.pk, "minutes": 30, "kind": "direct", "mode": "individual",
                                               "date": timezone.localdate().isoformat()})
        log = SupervisionLog.objects.get()
        today = timezone.localdate()
        s = O.supervision_summary(self.c1, self.th, today.replace(day=1), today)
        self.assertEqual((s["minutes"], s["service"], s["pct"], s["required"]), (30, 600, 5.0, 30))
        self.assertEqual(s["of_goal"], 100.0)
        self.login("th")
        self.client.post("/my/performance/", {"action": "sign_supervision", "id": log.pk})
        log.refresh_from_db()
        self.assertIsNotNone(log.signed_at)

    def test_bst_mastery_after_consecutive_attempts(self):
        from .models import Recognition, TrainingAssignment, TrainingModule
        self.login("sup")
        self.client.post("/training/module/new/", {"title": "DTT", "items": "بند 1\nبند 2", "mastery_pct": 90, "mastery_runs": 2})
        m = TrainingModule.objects.get()
        self.client.post(f"/training/module/{m.pk}/assign/", {"staff": [self.th.pk]})
        a = TrainingAssignment.objects.get()
        self.login("th")
        self.client.post(f"/training/a/{a.pk}/", {"action": "read"})
        # الأخصائي لا يسجّل محاولات لنفسه
        self.client.post(f"/training/a/{a.pk}/", {"action": "attempt", "i0": "1", "i1": "1"})
        self.assertEqual(a.attempts.count(), 0)
        self.login("sup")
        self.client.post(f"/training/a/{a.pk}/", {"action": "modeled"})
        self.client.post(f"/training/a/{a.pk}/", {"action": "attempt", "i0": "1", "i1": "0"})
        a.refresh_from_db()
        self.assertEqual(a.status, "in_progress")
        self.client.post(f"/training/a/{a.pk}/", {"action": "attempt", "i0": "1", "i1": "1"})
        a.refresh_from_db()
        self.assertEqual(a.status, "in_progress")  # محاولة واحدة فقط تحقق المعيار
        self.client.post(f"/training/a/{a.pk}/", {"action": "attempt", "i0": "1", "i1": "1"})
        a.refresh_from_db()
        self.assertEqual(a.status, "passed")
        self.assertTrue(Recognition.objects.filter(to_user=self.th, value="growth").exists())

    def test_required_training_assigned_on_join(self):
        from . import obm as O
        from .models import TrainingModule
        TrainingModule.objects.create(center=self.c1, title="إلزامية", items=["أ"], required=True)
        self.assertEqual(O.assign_required(self.c1, self.th2), 1)
        self.assertEqual(O.assign_required(self.c1, self.th2), 0)

    def test_scorecard_weights_and_settings(self):
        from . import obm as O
        self.assertEqual(O.metric_score(80, {"min": 70, "goal": 90}), 50.0)
        self.assertEqual(O.metric_score(60, {"min": 70, "goal": 90}), 0.0)
        self.assertEqual(O.metric_score(95, {"min": 70, "goal": 90}), 100.0)
        self.login("sup")
        post = {"std_integrity_goal": 85, "std_ioa_goal": 80, "std_supervision_pct": 5, "std_note_hours": 24}
        for k, m in O.METRICS.items():
            post.update({f"{k}_on": "on", f"{k}_w": m["w"], f"{k}_min": m["min"], f"{k}_goal": m["goal"]})
        post.pop("ioa_on")
        self.client.post("/performance/settings/", post)
        cfg = O.metric_config(self.c1)
        self.assertFalse(cfg["ioa"]["on"])
        self.assertEqual(O.settings_for(self.c1).integrity_goal, 85)
        r = self.client.get("/performance/?export=xlsx")
        self.assertEqual(r.status_code, 200)
        self.assertIn("spreadsheetml", r["Content-Type"])

    def test_pdc_scoring_and_plan(self):
        from . import obm as O
        from .models import PerformanceDiagnosis
        self.login("sup")
        ans = {q: "yes" for d in O.PDC_DOMAINS.values() for q, _ in d["questions"]}
        ans.update({"q1": "no", "q2": "no", "q3": "no", "c2": "no"})
        r = self.client.post("/performance/diagnosis/new/", dict(ans, staff=self.th.pk, pinpoint="تسجيل كل محاولة"))
        d = PerformanceDiagnosis.objects.get()
        self.assertRedirects(r, f"/performance/diagnosis/{d.pk}/", fetch_redirect_response=False)
        recs = O.pdc_recommendations(d.scores)
        self.assertEqual(recs[0]["key"], "consequences")
        self.assertEqual(d.scores["training"]["issues"], 0)
        iv = O.PDC_DOMAINS["consequences"]["interventions"][0]
        self.client.post(f"/performance/diagnosis/{d.pk}/", {"action": "plan", "interventions": [iv, "تدخل غير موجود"], "share": "on"})
        d.refresh_from_db()
        self.assertEqual(d.interventions, [iv])
        self.assertTrue(self.th.feedback_received.filter(source="pdc").exists())

    def test_performance_goal_metric_and_agreement(self):
        from .models import PerformanceGoal
        self.login("sup")
        self.client.post(f"/performance/{self.th.pk}/goals/", {"metric": "integrity", "target": 90,
                                                              "end_date": (timezone.localdate() + timedelta(days=30)).isoformat()})
        g = PerformanceGoal.objects.get()
        self.assertEqual(g.title, "سلامة التطبيق")
        self.login("th")
        self.client.post("/my/performance/", {"action": "agree_goal", "id": g.pk})
        g.refresh_from_db()
        self.assertIsNotNone(g.agreed_at)
        self.login("th2")
        self.assertEqual(self.client.post("/my/performance/", {"action": "agree_goal", "id": g.pk}).status_code, 404)

    def test_recognition_private_visibility(self):
        from .models import Recognition
        self.login("th")
        self.client.post("/recognition/", {"to": self.th2.pk, "message": "شكراً على تجهيز المواد", "value": "teamwork", "private": "on"})
        self.assertEqual(Recognition.objects.get().public, False)
        self.login("sup")
        self.assertNotContains(self.client.get("/recognition/"), "شكراً على تجهيز المواد")
        self.login("th2")
        self.assertContains(self.client.get("/recognition/"), "شكراً على تجهيز المواد")
        # لا يُرسل لمركز آخر
        self.login("th")
        self.assertEqual(self.client.post("/recognition/", {"to": self.other.pk, "message": "x"}).status_code, 404)

    def test_system_overview_flags(self):
        from . import obm as O
        from .models import IntegrityCheck
        IntegrityCheck.objects.create(center=self.c1, staff=self.th, procedure_title="DTT", pct=60, items=[])
        o = O.system_overview(self.c1)
        self.assertTrue(any("سلامة التطبيق" in f["text"] for f in o["flags"]))
        self.login("sup")
        self.assertContains(self.client.get("/performance/system/"), "ما يحتاج انتباهك")


class ParentScheduleTests(Base):
    def setUp(self):
        super().setUp()
        from datetime import time as T
        from .models import Appointment, Service, SessionPackage
        self.c1.features_override = {"attendance": True}
        self.c1.save()
        self.kid.name = "ريم أحمد العتيبي"
        self.kid.save()
        self.aba = Service.objects.create(center=self.c1, name="تحليل السلوك", color="#1f7a6d", minutes=60)
        self.sp = Service.objects.create(center=self.c1, name="النطق", color="#3b5bdb", minutes=45)
        self.p1 = SessionPackage.objects.create(child=self.kid, size=12, start_date=timezone.localdate(), service=self.aba)
        self.p2 = SessionPackage.objects.create(child=self.kid, size=8, start_date=timezone.localdate(), service=self.sp, minutes=45)
        d = timezone.localdate() + timedelta(days=2)
        self.a1 = Appointment.objects.create(package=self.p1, child=self.kid, therapist=self.th, date=d, time=T(9), service=self.aba)
        self.a2 = Appointment.objects.create(package=self.p2, child=self.kid, therapist=self.th2, date=d, time=T(11), service=self.sp)
        self.a3 = Appointment.objects.create(package=self.p1, child=self.kid, date=d + timedelta(days=21), time=T(9), service=self.aba)

    def test_portal_shows_each_service_package_and_appointment(self):
        self.login("par")
        r = self.client.get(f"/parent/child/{self.kid.pk}/")
        self.assertContains(r, "<b>تحليل السلوك</b> · باقة 12 جلسة")
        self.assertContains(r, "<b>النطق</b> · باقة 8 جلسة")
        self.assertContains(r, "09:00–10:00")
        self.assertContains(r, "11:00–11:45")  # مدة باقة النطق
        self.assertContains(r, "أسبوع ")  # موعد بعد ثلاثة أسابيع في مجموعة أسبوعه
        self.assertContains(r, "اشتراك في التقويم")
        self.assertContains(r, "أعتذر عن الموعد", count=3)

    def test_calendar_feed(self):
        self.login("par")
        self.client.get(f"/parent/child/{self.kid.pk}/")
        self.parent.refresh_from_db()
        key = self.parent.calendar_key
        self.assertGreaterEqual(len(key), 20)
        self.client.logout()
        r = self.client.get(f"/cal/{key}/{self.kid.pk}.ics")  # بدون دخول
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r["Content-Type"].startswith("text/calendar"))
        body = r.content.decode()
        unfolded = body.replace("\r\n ", "")
        self.assertTrue(body.startswith("BEGIN:VCALENDAR\r\n") and body.endswith("END:VCALENDAR\r\n"))
        self.assertEqual(unfolded.count("BEGIN:VEVENT"), 3)
        self.assertIn("SUMMARY:تحليل السلوك — ريم", unfolded)
        self.assertIn("SUMMARY:النطق — ريم", unfolded)
        self.assertNotIn("العتيبي", unfolded)  # الاسم الأول فقط
        self.assertIn(f"UID:abaad-appt-{self.a1.pk}@", unfolded)
        self.assertIn("TRIGGER:-P1D", unfolded)
        # 9:00 بتوقيت الرياض = 06:00 UTC
        self.assertIn(f"DTSTART:{self.a1.date:%Y%m%d}T060000Z", unfolded)
        self.assertIn(f"DTEND:{self.a2.date:%Y%m%d}T084500Z", unfolded)
        self.assertTrue(all(len(line.encode()) <= 75 for line in body.split("\r\n")))
        # الاعتذار يلغي الموعد في التقويم
        self.login("par")
        self.client.post(f"/parent/appointments/{self.a2.pk}/apologize/")
        self.client.logout()
        unfolded = self.client.get(f"/cal/{key}/{self.kid.pk}.ics").content.decode().replace("\r\n ", "")
        ev = [e for e in unfolded.split("BEGIN:VEVENT") if f"abaad-appt-{self.a2.pk}@" in e][0]
        self.assertIn("STATUS:CANCELLED", ev)
        # مفتاح خاطئ، أو طفل لا يخص ولي الأمر: 404
        self.assertEqual(self.client.get(f"/cal/{'x' * 32}/{self.kid.pk}.ics").status_code, 404)
        self.assertEqual(self.client.get(f"/cal/{key}/{self.kid2.pk}.ics").status_code, 404)
        self.assertEqual(self.client.get(f"/cal/short/{self.kid.pk}.ics").status_code, 404)
        # إيقاف الرابط ينشئ مفتاحاً جديداً ويبطل القديم
        self.login("par")
        self.client.post(f"/parent/child/{self.kid.pk}/calendar/reset/")
        self.parent.refresh_from_db()
        self.assertNotEqual(self.parent.calendar_key, key)
        self.assertEqual(self.client.get(f"/cal/{key}/{self.kid.pk}.ics").status_code, 404)
        self.assertEqual(self.client.get(f"/cal/{self.parent.calendar_key}/{self.kid.pk}.ics").status_code, 200)
        # التنزيل يحتاج دخول ولي الأمر
        r = self.client.get(f"/parent/child/{self.kid.pk}/calendar.ics")
        self.assertIn("attachment", r["Content-Disposition"])
        self.login("th")
        self.assertEqual(self.client.get(f"/parent/child/{self.kid.pk}/calendar.ics").status_code, 403)
        # الميزة غير مفعّلة: لا رابط
        self.c1.features_override = {}
        self.c1.save()
        self.assertEqual(self.client.get(f"/cal/{self.parent.calendar_key}/{self.kid.pk}.ics").status_code, 404)

    def test_unlinked_parent_loses_feed(self):
        self.login("par")
        self.client.get(f"/parent/child/{self.kid.pk}/")
        self.parent.refresh_from_db()
        key = self.parent.calendar_key
        self.kid.parents.remove(self.parent)
        self.assertEqual(self.client.get(f"/cal/{key}/{self.kid.pk}.ics").status_code, 404)


class NotificationTests(Base):
    def setUp(self):
        super().setUp()
        from datetime import time as T
        from .models import Service, WorkHours
        self.c1.features_override = {"attendance": True}
        self.c1.save()
        self.kid.name = "ريم أحمد"
        self.kid.save()
        self.parent.email, self.parent.display_name = "par@example.com", "أم ريم"
        self.parent.save()
        self.th.email = "th@example.com"
        self.th.save()
        self.svc = Service.objects.create(center=self.c1, name="تحليل السلوك", minutes=60)
        today = timezone.localdate()
        self.sun = today + timedelta(days=(6 - today.weekday()) % 7 + 7)

    def book(self, **kw):
        data = {"child": self.kid.pk, "therapist": self.th.pk, "service": self.svc.pk, "date": f"{self.sun:%Y-%m-%d}", "time": "09:00", **kw}
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post("/schedule/book/", data)

    def test_booking_moving_cancelling_notify_family_and_therapist(self):
        from django.core import mail
        from .models import Appointment, Notification
        self.login("sup")
        self.book(repeat="1", days=["6", "1"], count="3")
        self.assertEqual(len(mail.outbox), 1)  # رسالة واحدة للسلسلة كلها
        m = mail.outbox[0]
        self.assertEqual(m.to, ["par@example.com"])
        self.assertIn("ريم", m.subject)
        self.assertNotIn("أحمد", m.subject + m.body)  # الاسم الأول فقط
        self.assertIn("مرحباً أم ريم", m.body)
        self.assertIn("3 مواعيد", m.body)
        self.assertIn("09:00 إلى 10:00 · تحليل السلوك", m.body)
        self.assertIn(f"/parent/child/{self.kid.pk}/", m.body)
        self.assertIn("عرض المواعيد", m.alternatives[0][0])  # زر الرسالة
        self.assertEqual(Notification.objects.filter(user=self.th).count(), 1)
        self.assertIn("مواعيد جديدة لك مع ريم", Notification.objects.get(user=self.th).text)
        # النقل
        a = Appointment.objects.filter(child=self.kid).order_by("date").first()
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post("/schedule/move/", json.dumps({"id": a.pk, "date": f"{self.sun:%Y-%m-%d}", "time": "11:00"}),
                             content_type="application/json")
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn("كان: الأحد", mail.outbox[1].body)
        self.assertIn("الساعة 09:00", mail.outbox[1].body)
        self.assertIn("أصبح: الأحد", mail.outbox[1].body)
        self.assertIn("11:00 إلى 12:00", mail.outbox[1].body)
        # الإلغاء
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"/appointments/{a.pk}/", {"action": "delete", "next": "schedule"})
        self.assertEqual(len(mail.outbox), 3)
        self.assertIn("أُلغي موعد ريم", mail.outbox[2].subject)
        self.assertEqual(Notification.objects.filter(user=self.th).count(), 3)

    def test_disabled_and_custom_templates(self):
        from django.core import mail
        from .models import NotifyTemplate
        NotifyTemplate.objects.create(center=self.c1, key="booked_parent", subject="مواعيد {الطفل} الجديدة",
                                      body="أهلاً {ولي_الأمر}، {المواعيد} {متغير_غير_معروف}")
        self.login("sup")
        self.book()
        self.assertEqual(mail.outbox[0].subject, "مواعيد ريم الجديدة")
        self.assertIn("{متغير_غير_معروف}", mail.outbox[0].body)  # المتغير غير المعروف يبقى كما هو
        NotifyTemplate.objects.filter(key="booked_parent").update(enabled=False)
        self.book(time="11:00")
        self.assertEqual(len(mail.outbox), 1)

    def test_no_email_for_past_or_no_parent_email_and_mail_failure_does_not_block(self):
        from unittest import mock
        from django.core import mail
        from .models import Appointment
        self.login("sup")
        self.book(date=f"{timezone.localdate() - timedelta(days=3):%Y-%m-%d}")  # تسجيل موعد سابق
        self.assertEqual(len(mail.outbox), 0)
        with mock.patch("core.mailer.send", side_effect=RuntimeError("smtp down")):
            r = self.book()
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Appointment.objects.filter(child=self.kid).count(), 2)  # الحجز تم رغم فشل البريد
        self.parent.email = ""
        self.parent.save()
        self.book(time="12:00")
        self.assertEqual(len(mail.outbox), 0)

    def test_reminders_and_daily_summary_are_sent_once(self):
        from datetime import datetime, time as T
        from django.core import mail
        from . import notify as N
        from .models import Appointment
        a = Appointment.objects.create(child=self.kid, therapist=self.th, date=self.sun, time=T(10), service=self.svc)
        Appointment.objects.create(child=self.kid2, therapist=self.th2, date=self.sun, time=T(10))  # مركز آخر بلا ميزة
        before = timezone.make_aware(datetime.combine(self.sun - timedelta(days=1), T(9)))  # قبل 25 ساعة
        self.assertEqual(N.send_reminders(before), 0)
        at = timezone.make_aware(datetime.combine(self.sun - timedelta(days=1), T(11)))  # قبل 23 ساعة
        self.assertEqual(N.send_reminders(at), 1)
        self.assertIn("تذكير: موعد ريم", mail.outbox[0].subject)
        self.assertEqual(N.send_reminders(at + timedelta(minutes=15)), 0)  # لا يتكرر
        # نُقل الموعد: تذكير جديد بوقته الجديد
        a.time = T(12)
        a.save()
        self.assertEqual(N.send_reminders(at + timedelta(hours=1)), 1)
        # التذكير معطل في المركز
        self.c1.reminder_hours = 0
        self.c1.save()
        a.time = T(13)
        a.save()
        self.assertEqual(N.send_reminders(at + timedelta(hours=2)), 0)
        # الملخص اليومي: بعد ساعة المركز، مرة واحدة
        early = timezone.make_aware(datetime.combine(self.sun, T(6)))
        self.assertEqual(N.send_daily(early), 0)
        later = timezone.make_aware(datetime.combine(self.sun, T(7, 5)))
        self.assertEqual(N.send_daily(later), 1)
        self.assertIn("جدولك اليوم", mail.outbox[-1].subject)
        self.assertIn("ريم", mail.outbox[-1].body)
        self.assertEqual(mail.outbox[-1].to, ["th@example.com"])
        self.assertEqual(N.send_daily(later + timedelta(hours=1)), 0)
        from django.core.management import call_command
        from io import StringIO
        out = StringIO()
        call_command("run_notifications", stdout=out)
        self.assertIn("reminders=", out.getvalue())

    def test_low_package_and_repeated_absences(self):
        from datetime import time as T
        from django.core import mail
        from .models import Appointment, Notification, SessionPackage
        p = SessionPackage.objects.create(child=self.kid, size=3, start_date=self.sun, service=self.svc, therapist=self.th)
        appts = [Appointment.objects.create(package=p, child=self.kid, therapist=self.th, date=self.sun - timedelta(days=10 - i),
                                            time=T(9), service=self.svc) for i in range(3)]
        self.login("sup")
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"/appointments/{appts[0].pk}/", {"action": "attend"})
        self.assertIn("قاربت على الانتهاء", mail.outbox[-1].subject)
        self.assertIn("جلستان", mail.outbox[-1].body)
        self.assertTrue(Notification.objects.filter(user=self.sup, text__contains="قاربت").exists())
        n = len(mail.outbox)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"/appointments/{appts[1].pk}/", {"action": "absent", "reason": "family", "terms": "breach"})
        self.assertEqual(len(mail.outbox), n)  # تنبيه الباقة مرة واحدة
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"/appointments/{appts[2].pk}/", {"action": "attend"})
        # ثلاثة غيابات متتالية بعد حضور: تنبيه واحد، والغياب الرابع لا يكرره
        a2 = [Appointment.objects.create(child=self.kid, therapist=self.th, date=self.sun - timedelta(days=5 - i), time=T(15))
              for i in range(4)]
        for a in a2:
            with self.captureOnCommitCallbacks(execute=True):
                self.client.post(f"/appointments/{a.pk}/", {"action": "absent", "reason": "family", "terms": "ok"})
        self.assertEqual(Notification.objects.filter(user=self.th, text__contains="غاب ريم 3").count(), 1)

    def test_settings_page_preview_save_reset_test(self):
        from django.core import mail
        from .models import NotifyTemplate
        self.login("sup")
        r = self.client.get("/schedule/notifications/")
        self.assertContains(r, "تذكير قبل الموعد")
        self.assertContains(r, "نذكّركم بموعد ريم")  # معاينة ببيانات تجريبية
        self.client.post("/schedule/notifications/", {"action": "settings", "reminder_hours": "48", "daily_hour": "6"})
        self.c1.refresh_from_db()
        self.assertEqual((self.c1.reminder_hours, self.c1.daily_hour), (48, 6))
        self.client.post("/schedule/notifications/", {"action": "save", "key": "reminder_parent", "subject": "لا تنسوا موعد {الطفل}",
                                                      "body": "نص مخصص {الوقت}", "enabled": "1"})
        row = NotifyTemplate.objects.get(center=self.c1, key="reminder_parent")
        self.assertEqual((row.subject, row.enabled), ("لا تنسوا موعد {الطفل}", True))
        self.assertContains(self.client.get("/schedule/notifications/"), "نص مخصص")
        self.sup.email = "sup@example.com"
        self.sup.save()
        self.client.post("/schedule/notifications/", {"action": "test", "key": "reminder_parent"})
        self.assertEqual(mail.outbox[-1].to, ["sup@example.com"])
        self.assertEqual(mail.outbox[-1].subject, "[تجربة] لا تنسوا موعد ريم")
        self.client.post("/schedule/notifications/", {"action": "reset", "key": "reminder_parent"})
        row.refresh_from_db()
        self.assertEqual((row.subject, row.body), ("", ""))
        self.client.post("/schedule/notifications/", {"action": "save", "key": "absences_staff", "body": "x"})  # بلا enabled = إيقاف
        self.assertFalse(NotifyTemplate.objects.get(center=self.c1, key="absences_staff").enabled)
        self.client.post("/schedule/notifications/", {"action": "save", "key": "unknown_key", "body": "x"})
        self.assertFalse(NotifyTemplate.objects.filter(key="unknown_key").exists())
        self.login("th")
        self.assertEqual(self.client.get("/schedule/notifications/").status_code, 403)
# ------------------------------------------------------------------ الدليل العلمي
class EvidenceTests(Base):
    def test_free_plan_gets_short_version(self):
        Center.objects.filter(pk=self.c1.pk).update(plan="free")
        self.login("th")
        r = self.client.get("/evidence/")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "نسخة مختصرة")
        self.assertContains(r, "المرجع الرئيسي")
        self.assertContains(r, "🔒")
        self.assertNotContains(r, "قائمة المراجع")
        self.assertNotContains(r, "كيف تطبّقها أبعاد</h3>")

    def test_paid_plans_get_full_version(self):
        for plan in ("trial", "pro", "center"):
            Center.objects.filter(pk=self.c1.pk).update(plan=plan)
            self.login("sup")
            r = self.client.get("/evidence/")
            self.assertContains(r, "قائمة المراجع")
            self.assertContains(r, "كيف تطبّقها أبعاد</h3>")
            self.assertContains(r, "Baer, D. M.")
            self.assertNotContains(r, "🔒")

    def test_parent_is_redirected(self):
        self.login("par")
        self.assertRedirects(self.client.get("/evidence/"), "/parent/", fetch_redirect_response=False)

    def test_content_is_consistent(self):
        from . import evidence as E
        keys = [t["key"] for t in E.TOPICS]
        self.assertEqual(len(keys), len(set(keys)))
        for t in E.TOPICS:
            self.assertIn(t["key_ref"], E.REFS)
            for k in t["refs"]:
                self.assertIn(k, E.REFS, f"{t['key']}: مرجع غير معرّف {k}")
            if t["feature"]:
                self.assertIn(t["feature"], P.FEATURES)
            self.assertTrue(t["brief"] and t["principles"] and t["in_abaad"])
        self.assertEqual(set(E.all_ref_keys()), set(E.REFS), "مرجع معرّف لا يستخدمه أي محور")


class SessionSummaryTests(Base):
    def setUp(self):
        super().setUp()
        from .models import FamilyGoal
        self.kid.name = "ريم أحمد"
        self.kid.save()
        self.parent.email, self.parent.display_name = "par@example.com", "أم ريم"
        self.parent.save()
        self.goal.title = "يطلب بكلمة"
        self.goal.save()
        FamilyGoal.objects.create(child=self.kid, title="الطلب بالكلمة وقت الوجبة", how_to="انتظروا ثانيتين قبل إعطائها الطعام\nسطر ثانٍ")

    def save_session(self, seq):
        body = {"location": "center", "blocks": [{"goal": self.goal.pk, "phase": "training", "seq": seq}]}
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(f"/api/children/{self.kid.pk}/session/", json.dumps(body), content_type="application/json").json()

    def test_summary_email_after_session_and_portal_card(self):
        from django.core import mail
        self.login("th")
        self.save_session(["+", "-", "-", "-"])  # 25%
        self.assertEqual(len(mail.outbox), 1)
        self.save_session(["+", "+", "+", "-"])  # 75% ↑
        self.assertEqual(len(mail.outbox), 2)
        m = mail.outbox[1]
        self.assertEqual(m.to, ["par@example.com"])
        self.assertEqual(m.subject, "ماذا تعلّم ريم اليوم؟")
        self.assertIn("يطلب بكلمة: 75% بدون مساعدة ↑", m.body)
        self.assertIn("الطلب بالكلمة وقت الوجبة: انتظروا ثانيتين", m.body)
        self.assertNotIn("سطر ثانٍ", m.body)
        self.assertNotIn("أحمد", m.subject + m.body)
        self.assertIn("متابعة تقدّم ريم", m.alternatives[0][0])
        # تعديل الجلسة لا يعيد الإرسال
        j = self.save_session(["+"])
        body = {"session": j["session"], "location": "center", "blocks": [{"goal": self.goal.pk, "phase": "training", "seq": ["+", "+"]}]}
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"/api/children/{self.kid.pk}/session/", json.dumps(body), content_type="application/json")
        self.assertEqual(len(mail.outbox), 3)
        # البوابة: بطاقة آخر جلسة
        self.login("par")
        r = self.client.get(f"/parent/child/{self.kid.pk}/")
        self.assertContains(r, "✨ آخر جلسة")
        self.assertContains(r, "نشاط للبيت:")

    def test_disabled_template_or_no_portal_feature(self):
        from django.core import mail
        from .models import NotifyTemplate
        NotifyTemplate.objects.create(center=self.c1, key="session_summary_parent", enabled=False)
        self.login("th")
        self.save_session(["+", "-"])
        self.assertEqual(len(mail.outbox), 0)
        NotifyTemplate.objects.all().delete()
        self.c1.features_override = {"parent_portal": False}
        self.c1.save()
        self.save_session(["+", "+"])
        self.assertEqual(len(mail.outbox), 0)

    def test_mastery_is_announced(self):
        from django.core import mail
        self.goal.mastery_sessions, self.goal.mastery_pct = 2, 80
        self.goal.save()
        self.login("th")
        self.save_session(["+", "+", "+", "+", "+"])
        self.save_session(["+", "+", "+", "+", "-"])
        self.assertIn("🎉 حقق ريم معيار الإتقان في: يطلب بكلمة", mail.outbox[-1].body)


class SessionPrepTests(Base):
    def setUp(self):
        super().setUp()
        from .models import BehaviorPlan, FamilyGoal, FamilyPractice
        self.c1.features_override = {"attendance": True}
        self.c1.save()
        self.goal.title, self.goal.phase, self.goal.mastery_sessions = "يطلب بكلمة", "training", 2
        self.goal.save()
        self.g2 = Goal.objects.create(child=self.kid, title="يتبع تعليمة", phase="training")
        BehaviorPlan.objects.create(child=self.kid, behavior="الصراخ", replacement_name="طلب استراحة",
                                    antecedent_strategies="جدول بصري قبل الانتقال\nسطر آخر", crisis_plan="خطة")
        fg = FamilyGoal.objects.create(child=self.kid, title="الطلب وقت الوجبة", target_per_week=5)
        FamilyPractice.objects.create(family_goal=fg, result="ind", notes="طلبت الماء")
        self.login("th")
        for seq in (["+", "+", "+", "+", "+"], ["+", "+", "+", "+", "-"]):
            body = {"location": "center", "notes": "توقفنا عند الخطوة الثالثة", "blocks": [{"goal": self.goal.pk, "phase": "training", "seq": seq}]}
            self.client.post(f"/api/children/{self.kid.pk}/session/", json.dumps(body), content_type="application/json")

    def test_prep_page(self):
        from datetime import time as T
        from .models import Appointment
        a = Appointment.objects.create(child=self.kid, therapist=self.th, date=timezone.localdate() + timedelta(days=1), time=T(9))
        r = self.client.get(f"/children/{self.kid.pk}/prep/?a={a.pk}")
        self.assertEqual(r.status_code, 200)
        c = r.content.decode()
        self.assertIn("حقق معيار الإتقان: قرّر نقله للمحافظة", c)
        self.assertLess(c.index("يطلب بكلمة"), c.index("يتبع تعليمة"))  # ما يحتاج قراراً أولاً
        self.assertIn("توقفنا عند الخطوة الثالثة", c)
        self.assertIn("جدول بصري قبل الانتقال", c)
        self.assertNotIn("سطر آخر", c)
        self.assertIn("لديه خطة أزمات", c)
        self.assertIn("«طلبت الماء»", c)
        self.assertIn("1 من 5", c)
        self.assertIn("بدء الجلسة", c)
        # بدون موعد محدد: أقرب موعد قادم
        self.assertContains(self.client.get(f"/children/{self.kid.pk}/prep/"), "09:00")
        # طفل مركز آخر
        self.assertEqual(self.client.get(f"/children/{self.kid2.pk}/prep/").status_code, 404)

    def test_prep_notification_before_session(self):
        from datetime import datetime, time as T
        from . import notify as N
        from .models import Appointment, Notification
        d = timezone.localdate() + timedelta(days=2)
        a = Appointment.objects.create(child=self.kid, therapist=self.th, date=d, time=T(10))
        early = timezone.make_aware(datetime.combine(d, T(9)))
        self.assertEqual(N.send_prep(early), 0)
        at = timezone.make_aware(datetime.combine(d, T(9, 20)))
        self.assertEqual(N.send_prep(at), 1)
        n = Notification.objects.filter(user=self.th, url__contains="/prep/").get()
        self.assertIn(f"?a={a.pk}", n.url)
        self.assertEqual(N.send_prep(at + timedelta(minutes=15)), 0)


class RegularityTests(Base):
    def setUp(self):
        super().setUp()
        self.c1.features_override = {"attendance": True}
        self.c1.save()

    def make(self, weeks):
        """weeks: قائمة (نسبة الحضور، نسبة الأداء) لكل أسبوع من الأقدم."""
        from datetime import datetime, time as T
        from .models import Appointment, Session, TrialRecord
        from .regularity import _wstart
        today = timezone.localdate()
        start = _wstart(today) - timedelta(weeks=len(weeks) - 1)
        for i, (att, pct) in enumerate(weeks):
            w = start + timedelta(weeks=i)
            for j in range(4):
                st = "attended" if j < att else "absent"
                Appointment.objects.create(child=self.kid, date=w + timedelta(days=j % 3), time=T(9 + j), status=st,
                                           reason="" if st == "attended" else "family")
            if pct is not None:
                s = Session.objects.create(child=self.kid, therapist=self.th)
                TrialRecord.objects.create(session=s, goal=self.goal, phase="training", correct=pct, incorrect=10 - pct,
                                           recorded_at=timezone.make_aware(datetime.combine(w + timedelta(days=1), T(10))))

    def test_insight_when_regular_weeks_improve_more(self):
        from . import regularity as R
        # أسابيع منتظمة (4/4) يرتفع فيها الأداء، وغير منتظمة (1/4) يثبت أو ينخفض
        self.make([(4, 3), (4, 5), (1, 5), (4, 7), (1, 6), (4, 8), (1, 8)])
        d = R.build(self.kid, weeks=7)
        self.assertEqual(d["rate"], [100, 100, 25, 100, 25, 100, 25])
        self.assertEqual(d["perf"], [30, 50, 50, 70, 60, 80, 80])
        self.assertEqual((d["insight"]["good"], d["insight"]["low"]), (20.0, -3.3))
        s = R.sentence(d, "ريم")
        self.assertIn("نسبة حضور ريم", s)
        self.assertIn("+20 نقطة", s)

    def test_therapist_absence_not_counted_and_portal(self):
        from datetime import time as T
        from . import regularity as R
        from .models import Appointment
        d0 = timezone.localdate() - timedelta(days=2)
        Appointment.objects.create(child=self.kid, date=d0, time=T(9), status="attended")
        Appointment.objects.create(child=self.kid, date=d0, time=T(11), status="absent", reason="therapist")
        d = R.build(self.kid, weeks=2)
        self.assertEqual(d["overall"], 100)
        self.assertIsNone(d["insight"])
        self.make([(3, 6), (2, 5), (4, 7)])
        self.login("par")
        self.assertContains(self.client.get(f"/parent/child/{self.kid.pk}/"), "📈 الانتظام والتقدّم")
        self.login("sup")
        self.assertContains(self.client.get(f"/children/{self.kid.pk}/?tab=attendance"), "data-reg=")


class ContinuityTests(Base):
    def setUp(self):
        super().setUp()
        self.c1.features_override = {"attendance": True}
        self.c1.save()
        self.kid.name = "ريم"
        self.kid.save()

    def att(self, days_ago, th):
        from datetime import time as T
        from .models import Appointment
        return Appointment.objects.create(child=self.kid, therapist=th, date=timezone.localdate() - timedelta(days=days_ago),
                                          time=T(9), status="attended")

    def test_gap_and_churn_detection(self):
        from . import continuity as C
        self.att(20, self.th)
        issues = C.check_child(self.kid)
        self.assertEqual([i["kind"] for i in issues], ["gap"])
        self.assertIn("منذ 20 يوماً", issues[0]["text"])
        self.assertIn("ولا موعد قادم له", issues[0]["text"])
        self.att(2, self.th2)
        self.assertEqual(C.check_child(self.kid), [])
        self.att(4, self.sup)
        self.att(6, self.th)
        issues = C.check_child(self.kid)
        self.assertEqual([i["kind"] for i in issues], ["churn"])
        self.assertIn("3 أخصائيين مختلفين", issues[0]["text"])

    def test_notification_once_and_today_page(self):
        from datetime import datetime, time as T
        from . import notify as N
        from .models import Notification
        self.att(30, self.th)
        now = timezone.make_aware(datetime.combine(timezone.localdate(), T(8)))
        self.assertEqual(N.send_continuity(now), 2)  # المشرف + أخصائي الطفل
        self.assertTrue(Notification.objects.filter(user=self.th, text__contains="متابعة ريم").exists())
        self.assertEqual(N.send_continuity(now + timedelta(hours=1)), 0)  # مرة واحدة في اليوم
        self.assertEqual(N.send_continuity(now + timedelta(days=1)), 0)  # الحالة نفسها لا تتكرر
        self.login("sup")
        self.assertContains(self.client.get("/attendance/"), "أطفال يحتاجون متابعة (1)")
        self.login("th")
        self.assertNotContains(self.client.get("/attendance/"), "أطفال يحتاجون متابعة")


class WaitlistTests(Base):
    def setUp(self):
        super().setUp()
        from .models import Service
        self.c1.features_override = {"attendance": True}
        self.c1.save()
        self.kidb = Child.objects.create(center=self.c1, name="سلمان")
        self.svc = Service.objects.create(center=self.c1, name="النطق", minutes=45)
        today = timezone.localdate()
        self.sun = today + timedelta(days=(6 - today.weekday()) % 7 + 7)

    def test_matching_rules(self):
        from datetime import time as T
        from . import waitlist as W
        from .models import Appointment, WaitlistEntry
        e1 = WaitlistEntry.objects.create(center=self.c1, child=self.kidb, days=[6], time_from=T(8), time_to=T(12))
        e2 = WaitlistEntry.objects.create(center=self.c1, name="طفل جديد", contact="0500000000", service=self.svc)
        e3 = WaitlistEntry.objects.create(center=self.c1, name="بعد الظهر", time_from=T(14))
        ids = lambda c: [m["entry"].pk for m in c]
        self.assertEqual(set(ids(W.candidates(self.c1, self.sun, T(9), 60))), {e1.pk, e2.pk})
        self.assertEqual(ids(W.candidates(self.c1, self.sun, T(11, 30), 60)), [e2.pk])  # يتجاوز نافذة e1
        self.assertEqual(ids(W.candidates(self.c1, self.sun + timedelta(days=1), T(9), 60)), [e2.pk])  # الاثنين ليس من أيام e1
        self.assertEqual(ids(W.candidates(self.c1, self.sun, T(9), 45, service_id=self.svc.pk))[0], e2.pk)  # الخدمة نفسها أولاً
        Appointment.objects.create(child=self.kidb, date=self.sun, time=T(9))  # الطفل مشغول
        self.assertNotIn(e1.pk, ids(W.candidates(self.c1, self.sun, T(9), 60)))
        self.assertIn(e3.pk, ids(W.candidates(self.c1, self.sun, T(15), 60)))

    def test_cancel_suggests_and_book_from_waitlist(self):
        from datetime import time as T
        from .models import Appointment, Notification, WaitlistEntry
        self.login("sup")
        self.client.post("/schedule/waitlist/", {"action": "add", "child": self.kidb.pk, "days": ["6"], "from": "08:00", "to": "12:00"})
        e = WaitlistEntry.objects.get()
        a = Appointment.objects.create(child=self.kid, therapist=self.th, date=self.sun, time=T(9))
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"/appointments/{a.pk}/", {"action": "delete"})
        n = Notification.objects.filter(user=self.sup, text__contains="تفرّغ موعد").get()
        self.assertIn("سلمان", n.text)
        r = self.client.get(n.url)
        self.assertContains(r, "احجز له هذا الوقت")
        self.client.post("/schedule/book/", {"child": self.kidb.pk, "therapist": self.th.pk, "date": f"{self.sun:%Y-%m-%d}",
                                             "time": "09:00", "minutes": "60", "waitlist": e.pk})
        e.refresh_from_db()
        self.assertEqual(e.status, "booked")
        self.assertTrue(Appointment.objects.filter(child=self.kidb, date=self.sun).exists())
        # الإزالة والإعادة
        e2 = WaitlistEntry.objects.create(center=self.c1, name="جديد")
        self.client.post("/schedule/waitlist/", {"action": "remove", "id": e2.pk})
        e2.refresh_from_db()
        self.assertEqual(e2.status, "removed")
        self.login("th")
        self.assertEqual(self.client.get("/schedule/waitlist/").status_code, 403)


class OccupancyTests(Base):
    def setUp(self):
        super().setUp()
        from datetime import time as T
        from .models import Service, WorkHours
        self.c1.features_override = {"attendance": True}
        self.c1.save()
        self.svc = Service.objects.create(center=self.c1, name="النطق", minutes=60, price=200)
        today = timezone.localdate()
        self.mon = today + timedelta(days=(0 - today.weekday()) % 7 + 7)  # اثنين قادم
        WorkHours.objects.create(center=self.c1, user=self.th, weekday=0, start=T(8), end=T(12))

    def test_rates_gaps_and_money(self):
        from datetime import time as T
        from . import occupancy as O
        from .models import Appointment, TimeOff
        Appointment.objects.create(child=self.kid, therapist=self.th, date=self.mon, time=T(8), service=self.svc)
        Appointment.objects.create(child=self.kid, therapist=self.th, date=self.mon, time=T(9), service=self.svc)
        TimeOff.objects.create(center=self.c1, user=self.th, start_date=self.mon, end_date=self.mon, start_time=T(11), end_time=T(12))
        start = self.mon - timedelta(days=1)  # الأحد
        o = O.build(self.c1, [self.th], start, 7, see_money=True)
        r = o["rows"][0]
        self.assertEqual((r["avail"], r["booked"], r["rate"], r["sessions"]), (180, 120, 67, 2))
        self.assertEqual([(g["s"], g["e"]) for g in o["gaps"]], [("10:00", "11:00")])
        self.assertEqual(o["money"]["period"], 400)
        # غياب بسبب الأخصائي يحرّر الوقت
        Appointment.objects.filter(time=T(9)).update(status="absent", reason="therapist")
        self.assertEqual(O.build(self.c1, [self.th], start, 7)["rows"][0]["booked"], 60)

    def test_page_and_permissions(self):
        self.login("sup")
        r = self.client.get(f"/schedule/occupancy/?d={self.mon:%Y-%m-%d}")
        self.assertContains(r, "نسبة الإشغال")
        self.assertContains(r, "ريال إيرادات متوقعة")
        self.assertNotContains(r, "ساعات العمل غير محددة لـ")
        self.assertContains(self.client.get("/schedule/occupancy/?p=month"), "أوقات فارغة قادمة")
        self.login("th")
        self.assertEqual(self.client.get("/schedule/occupancy/").status_code, 403)


class HomeChallengeTests(Base):
    def setUp(self):
        super().setUp()
        from .models import Goal
        self.c1.features_override = {"parent_portal": True}
        self.c1.save()
        self.parent = User.objects.create_user("par_ch", password="x", role="parent", center=self.c1, email="p@example.com")
        self.kid.parents.add(self.parent)
        self.kid.therapists.add(self.th)
        self.g = Goal.objects.create(child=self.kid, title="يطلب الماء", status="mastered", mastered_at=timezone.localdate())

    def test_launch_mark_complete_streak(self):
        from django.core import mail
        from . import challenge as C
        from .models import HomeChallenge, Notification
        self.login("sup")
        r = self.client.get(f"/children/{self.kid.pk}/?tab=family")
        self.assertContains(r, "أتقنها في المركز حديثاً")
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"/children/{self.kid.pk}/family/challenge/", {"goal": self.g.pk, "target_days": "2"})
        ch = HomeChallenge.objects.get()
        self.assertIn("يطلب الماء", ch.title)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("تحدي هذا الأسبوع", mail.outbox[0].subject)
        # تحدٍّ ثانٍ لنفس الأسبوع مرفوض
        self.client.post(f"/children/{self.kid.pk}/family/challenge/", {"title": "آخر"})
        self.assertEqual(HomeChallenge.objects.count(), 1)

        self.client.force_login(self.parent)
        today = timezone.localdate()
        url = f"/parent/child/{self.kid.pk}/challenge/"
        self.assertContains(self.client.get(f"/parent/child/{self.kid.pk}/"), "تحدي هذا الأسبوع")
        # الدورة: بنفسه ← بمساعدة ← إلغاء
        self.client.post(url, {"id": ch.pk, "date": f"{today:%Y-%m-%d}"})
        self.assertEqual(ch.days.get().result, "ind")
        self.client.post(url, {"id": ch.pk, "date": f"{today:%Y-%m-%d}"})
        self.assertEqual(ch.days.get().result, "help")
        self.client.post(url, {"id": ch.pk, "date": f"{today:%Y-%m-%d}"})
        self.assertFalse(ch.days.exists())
        # المستقبل مرفوض
        self.client.post(url, {"id": ch.pk, "date": f"{today + timedelta(days=1):%Y-%m-%d}"})
        self.assertFalse(ch.days.exists())
        with self.captureOnCommitCallbacks(execute=True):
            for d in [ch.week_start + timedelta(days=i) for i in range(7)]:
                if d <= today and ch.days.count() < 2:
                    self.client.post(url, {"id": ch.pk, "date": f"{d:%Y-%m-%d}"})
        if ch.days.count() >= 2:  # الأحد يتيح يوماً واحداً فقط
            self.assertTrue(Notification.objects.filter(user=self.th, text__contains="أكملت أسرة").exists())
            self.assertEqual(C.streak(self.kid), 1)
        # سلسلة: الأسبوعان الماضيان مكتملان
        for k in (1, 2):
            old = HomeChallenge.objects.create(child=self.kid, title="قديم", week_start=ch.week_start - timedelta(days=7 * k), target_days=1)
            old.days.create(date=old.week_start)
        self.assertEqual(C.streak(self.kid), 3 if ch.days.count() >= 2 else 2)

    def test_parent_of_other_child_denied(self):
        from .models import HomeChallenge
        ch = HomeChallenge.objects.create(child=self.kid, title="x", week_start=timezone.localdate() - timedelta(days=(timezone.localdate().weekday() + 1) % 7))
        other = User.objects.create_user("par_x", password="x", role="parent", center=self.c1)
        self.client.force_login(other)
        r = self.client.post(f"/parent/child/{self.kid.pk}/challenge/", {"id": ch.pk, "date": f"{timezone.localdate():%Y-%m-%d}"})
        self.assertEqual(r.status_code, 404)


class AchievementCardTests(Base):
    def setUp(self):
        super().setUp()
        from .models import Goal
        self.c1.features_override = {"parent_portal": True}
        self.c1.save()
        self.parent = User.objects.create_user("par_ac", password="x", role="parent", center=self.c1, email="pa@example.com")
        self.kid.parents.add(self.parent)
        self.m = timezone.localdate().replace(day=1)
        Goal.objects.create(child=self.kid, title="يطلب الماء بكلمة", status="mastered", mastered_at=self.m)

    def test_build_and_pages(self):
        from datetime import datetime, time as T
        from . import achievement as AC
        from .models import Appointment, Goal, TrialRecord
        g = Goal.objects.create(child=self.kid, title="يتبع تعليمة من خطوتين")
        d0 = timezone.make_aware(datetime.combine(self.m, T(10)))
        TrialRecord.objects.create(goal=g, phase="intervention", correct=3, incorrect=7, recorded_at=d0)
        TrialRecord.objects.create(goal=g, phase="intervention", correct=8, incorrect=2, recorded_at=d0 + timedelta(hours=2))
        Appointment.objects.create(child=self.kid, date=self.m, time=T(9), status="attended")
        c = AC.build(self.kid, self.m)
        self.assertEqual((c["n_mastered"], c["attended"], c["best"]["from"], c["best"]["to"]), (1, 1, 30, 80))
        self.assertIn("أتقن 1 مهارة جديدة", c["headline"])
        self.client.force_login(self.parent)
        r = self.client.get(f"/parent/child/{self.kid.pk}/achievement/?m={self.m:%Y-%m}")
        self.assertContains(r, "مهارات أتقنها هذا الشهر")
        self.assertContains(r, "يطلب الماء بكلمة")
        self.assertContains(self.client.get(f"/parent/child/{self.kid.pk}/"), "بطاقة إنجاز")
        other = Child.objects.create(center=self.c1, name="آخر")
        self.assertEqual(self.client.get(f"/parent/child/{other.pk}/achievement/").status_code, 404)
        self.login("sup")
        self.assertContains(self.client.get(f"/children/{self.kid.pk}/achievement/"), "مشاركة الصورة")
        # شهر بلا بيانات
        old = (self.m - timedelta(days=40)).replace(day=1)
        self.assertContains(self.client.get(f"/children/{self.kid.pk}/achievement/?m={old:%Y-%m}"), "لا توجد بيانات كافية")

    def test_monthly_email_once(self):
        from datetime import datetime
        from django.core import mail
        from . import notify as N
        nxt = (self.m + timedelta(days=32)).replace(day=1)
        now = timezone.make_aware(datetime(nxt.year, nxt.month, 1, 12, 0))
        self.assertEqual(N.send_achievements(now), 1)
        self.assertIn("بطاقة إنجاز", mail.outbox[0].subject)
        self.assertEqual(N.send_achievements(now), 0)
        self.assertEqual(N.send_achievements(now + timedelta(days=1)), 0)
class AbaCredentialFilterTests(Base):
    def test_filter_by_aba_credential_verified_and_valid(self):
        from datetime import date
        from . import network as N
        from .models import Credential
        self.th.display_name, self.sup.display_name = "ريم الحربي", "خالد الزهراني"
        self.th.save()
        self.sup.save()
        a, b = N.profile_for(self.th), N.profile_for(self.sup)
        for p in (a, b):
            p.visibility = "public"
            p.save()
        self.login("th")
        self.client.post("/network/me/", {"action": "cred", "c-kind": "cert", "c-aba_code": "BCBA", "c-title": "",
                                          "c-expires_on": "2030-01-01", "c-number": "1-23-45678"})
        c = Credential.objects.get(profile=a)
        self.assertEqual((c.title, c.issuer, c.aba_code), ("BCBA", "BACB", "BCBA"))
        Credential.objects.create(profile=b, kind="cert", title="RBT", aba_code="RBT", status="verified",
                                  expires_on=date(2020, 1, 1))
        self.client.logout()  # الزائر: لا يظهر اسم المستخدم في رأس الصفحة
        r = self.client.get("/pro/?aba=BCBA")
        self.assertContains(r, "ريم الحربي")
        self.assertNotContains(r, "خالد الزهراني")
        self.assertContains(r, "حاملو اعتماد BCBA")
        # غير موثّق بعد
        self.assertNotContains(self.client.get("/pro/?aba=BCBA&aba_verified=1"), "ريم الحربي")
        # مؤهَّل للإشراف: BCBA نعم، RBT لا
        r = self.client.get("/pro/?aba=supervisor")
        self.assertContains(r, "ريم الحربي")
        self.assertNotContains(r, "خالد الزهراني")
        # RBT منتهٍ: يظهر بلا «ساري» ويختفي معه
        self.assertContains(self.client.get("/pro/?aba=BACB"), "خالد الزهراني")
        self.assertNotContains(self.client.get("/pro/?aba=BACB&aba_valid=1"), "خالد الزهراني")
        # الشارة تظهر بعد التوثيق
        N.verify(c, self.sup, True)
        self.assertContains(self.client.get("/pro/?aba=BCBA&aba_verified=1"), "BCBA ✓")


class ProFieldsTiersTests(Base):
    def _pub(self, u, name, **kw):
        from . import network as N
        u.display_name = name
        u.save()
        p = N.profile_for(u)
        p.visibility = "public"
        for k, v in kw.items():
            setattr(p, k, v)
        p.save()
        return p

    def test_fields_save_and_advanced_search(self):
        self.login("th")
        self.client.post("/network/me/", {"action": "profile", "headline": "أخصائية تخاطب", "discipline": "slp",
                                          "employers": "مركز الأمل، مستشفى الملك فهد", "country": "SA", "city": "جدة",
                                          "degrees": ["bachelor", "master"], "major": "slp", "scopes": ["practice", "training"],
                                          "interests": ["pecs", "early"], "populations": ["autism", "language"],
                                          "visibility": "public", "languages": "العربية", "links": "https://example.com/me\nnot-a-link"})
        p = self.th.pro
        self.assertEqual((p.degrees, p.major, p.populations), (["bachelor", "master"], "slp", ["autism", "language"]))
        self.assertEqual(p.employer_list, ["مركز الأمل", "مستشفى الملك فهد"])
        self.assertEqual(p.link_list, ["https://example.com/me"])
        self._pub(self.sup, "خالد الزهراني", discipline="aba", degrees=["doctorate"], populations=["adhd"])
        self.client.logout()
        self.th.display_name = "ريم الحربي"
        self.th.save()
        r = self.client.get("/pro/?population=autism&degree=master&major=slp")
        self.assertContains(r, "ريم الحربي")
        self.assertNotContains(r, "خالد الزهراني")
        self.assertNotContains(self.client.get("/pro/?population=autism&degree=doctorate"), "ريم الحربي")
        self.assertContains(self.client.get("/pro/?interest=pecs&scope=training&country=SA"), "ريم الحربي")
        r = self.client.get(f"/p/{p.slug}/")
        self.assertContains(r, "اضطراب طيف التوحد")
        self.assertContains(r, "مستشفى الملك فهد")

    def test_premium_request_grant_order_and_views(self):
        from datetime import timedelta
        from django.utils import timezone
        a = self._pub(self.th, "ريم الحربي")
        b = self._pub(self.sup, "خالد الزهراني")
        a.updated_at = timezone.now() - timedelta(days=3)
        self.login("th")
        self.client.post("/network/me/", {"action": "premium_request"})
        a.refresh_from_db()
        self.assertIsNotNone(a.premium_requested_at)
        plat = User.objects.create_user("platp", password=PW, role="platform")
        self.client.force_login(plat)
        self.assertContains(self.client.get("/platform/network/verify/"), "طلبات الترقية")
        self.client.post("/platform/network/verify/", {"action": "premium_grant", "slug": a.slug, "months": "12"})
        a.refresh_from_db()
        self.assertTrue(a.is_premium)
        self.client.logout()
        r = self.client.get("/pro/").content.decode()
        self.assertLess(r.index("ريم الحربي"), r.index("خالد الزهراني"))
        # منتهٍ: يعود أساسياً
        a.premium_until = timezone.localdate() - timedelta(days=1)
        a.save()
        self.assertFalse(a.is_premium)
        # زيارة مركز آخر تظهر للمميز
        a.premium_until = None
        a.save()
        self.client.force_login(self.c2.users.get(username="other"))
        self.client.get(f"/p/{a.slug}/")
        self.client.force_login(self.th)
        self.assertContains(self.client.get("/network/me/"), self.c2.name)


class ProOrgsJobsEventsTests(Base):
    def _png(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        return SimpleUploadedFile("cr.png", b"\x89PNG\r\n\x1a\n" + b"0" * 100, content_type="image/png")

    def test_org_lifecycle_docs_team_jobs(self):
        from .models import Job, JobApplication, Organization, OrgMember
        self.login("sup")
        self.client.post("/network/orgs/", {"action": "create", "o-name": "مركز الضياء للتأهيل", "o-kind": "center",
                                           "o-sector": "private", "o-country": "SA", "o-city": "الرياض",
                                           "o-populations": ["autism"], "o-phone": "0112345678"})
        org = Organization.objects.get()
        self.assertEqual((org.status, org.owner, org.phone), ("pending", self.sup, "+966112345678"))
        # قيد المراجعة: مخفية عن الزائر
        self.client.logout()
        self.assertEqual(self.client.get(f"/pro/o/{org.slug}/").status_code, 404)
        self.assertNotContains(self.client.get("/pro/orgs/"), "مركز الضياء")
        # الوثائق: رفض الملفات غير المسموحة
        self.login("sup")
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.client.post(f"/network/orgs/{org.slug}/", {"action": "doc", "title": "x", "file": SimpleUploadedFile("a.exe", b"MZ..")})
        self.assertEqual(org.documents.count(), 0)
        self.client.post(f"/network/orgs/{org.slug}/", {"action": "doc", "title": "السجل التجاري", "file": self._png()})
        d = org.documents.get()
        self.assertEqual(self.client.get(f"/network/orgs/{org.slug}/doc/{d.pk}/")["Content-Type"], "image/png")
        self.login("th")
        self.assertEqual(self.client.get(f"/network/orgs/{org.slug}/doc/{d.pk}/").status_code, 403)
        # اعتماد من مدير المنصة
        plat = User.objects.create_user("plato", password=PW, role="platform")
        self.client.force_login(plat)
        self.assertContains(self.client.get("/platform/network/orgs/"), "مركز الضياء")
        self.client.post("/platform/network/orgs/", {"oid": org.pk, "action": "approve"})
        org.refresh_from_db()
        self.assertEqual(org.status, "approved")
        self.client.logout()
        self.assertContains(self.client.get("/pro/orgs/?population=autism"), "مركز الضياء")
        # طلب انضمام وقبول
        self.login("th")
        self.client.post(f"/pro/o/{org.slug}/join/", {"title": "أخصائي سلوك"})
        m = OrgMember.objects.get(org=org, user=self.th)
        self.assertEqual(m.status, "requested")
        self.login("sup")
        self.client.post(f"/network/orgs/{org.slug}/", {"action": "member_approve", "mid": m.pk})
        m.refresh_from_db()
        self.assertEqual(m.status, "approved")
        # الوظائف: مالكها في مركز بباقة فيها التوظيف
        self.c1.plan = "pro"
        self.c1.save()
        self.client.post(f"/network/orgs/{org.slug}/", {"action": "job", "j-title": "محلل سلوك معتمد", "j-discipline": "aba",
                                                        "j-employment": "full", "j-country": "SA", "j-city": "الرياض",
                                                        "j-aba_required": "BCBA", "j-description": "إشراف على برامج تحليل السلوك."})
        job = Job.objects.get()
        self.client.logout()
        self.assertContains(self.client.get("/pro/jobs/?aba=BCBA"), "محلل سلوك معتمد")
        self.assertContains(self.client.get(f"/pro/jobs/{job.pk}/"), "دخول للتقديم")
        self.client.force_login(self.c2.users.get(username="other"))
        self.client.post(f"/pro/jobs/{job.pk}/", {"note": "خبرة 5 سنوات"})
        self.assertTrue(JobApplication.objects.filter(job=job).exists())
        self.assertTrue(self.sup.notifications.filter(text__contains="متقدّم جديد").exists())

    def test_jobs_and_events_need_premium(self):
        from django.utils import timezone
        from .models import Event, Organization
        org = Organization.objects.create(owner=self.sup, name="جمعية النور", slug="o-nour", status="approved")
        self.c1.plan = "free"
        self.c1.save()
        self.login("sup")
        r = self.client.post(f"/network/orgs/{org.slug}/", {"action": "job", "j-title": "x", "j-description": "y",
                                                            "j-discipline": "aba", "j-employment": "full", "j-country": "SA"})
        self.assertEqual(r.status_code, 403)
        when = (timezone.localtime() + timezone.timedelta(days=5)).strftime("%Y-%m-%dT%H:%M")
        self.assertEqual(self.client.post(f"/network/orgs/{org.slug}/", {"action": "event", "e-title": "محاضرة",
                                                                         "e-kind": "lecture", "e-starts_at": when}).status_code, 403)
        org.is_featured = True
        org.save()
        self.client.post(f"/network/orgs/{org.slug}/", {"action": "event", "e-title": "محاضرة الدمج", "e-kind": "lecture",
                                                        "e-starts_at": when, "e-online": "on", "e-country": "SA", "e-is_free": "on"})
        self.assertTrue(Event.objects.filter(title="محاضرة الدمج").exists())
        self.client.logout()
        self.assertContains(self.client.get("/pro/events/"), "محاضرة الدمج")
        # فعالية فردية: للملف المميز فقط
        self.login("th")
        self.assertEqual(self.client.post("/network/orgs/", {"action": "event", "e-title": "x", "e-kind": "lecture",
                                                            "e-starts_at": when}).status_code, 403)


class ProSocialTests(Base):
    def setUp(self):
        super().setUp()
        for u, n in ((self.th, "نورة القحطاني"), (self.sup, "فهد العتيبي"), (self.other, "سارة الشهري")):
            u.display_name = n
            u.save()

    def test_posts_visibility_like_comment_report(self):
        from .models import ContentReport, Post
        self.login("th")
        r = self.client.post("/pro/posts/", {"p-kind": "case", "p-body": "حالة عن تعميم مهارة الطلب", "p-visibility": "public"})
        self.assertEqual(Post.objects.count(), 0)  # الحالة تحتاج تأكيد خلوها من البيانات المعرّفة
        self.assertContains(r, "دون أي بيانات تعرّف بالطفل")
        self.client.post("/pro/posts/", {"p-kind": "case", "p-body": "حالة عن تعميم مهارة الطلب", "p-visibility": "public", "p-deid": "on"})
        self.client.post("/pro/posts/", {"p-kind": "question", "p-body": "سؤال داخلي للأعضاء", "p-visibility": "members"})
        pub, mem = Post.objects.get(kind="case"), Post.objects.get(kind="question")
        self.client.logout()
        r = self.client.get("/pro/posts/")
        self.assertContains(r, "تعميم مهارة الطلب")
        self.assertNotContains(r, "سؤال داخلي للأعضاء")
        self.assertEqual(self.client.get(f"/pro/posts/{mem.pk}/").status_code, 302)
        # الأسرة لا تتفاعل
        self.login("par")
        self.assertEqual(self.client.post(f"/pro/posts/{pub.pk}/", {"action": "like"}).status_code, 403)
        self.login("other")
        self.client.post(f"/pro/posts/{pub.pk}/", {"action": "like"})
        self.client.post(f"/pro/posts/{pub.pk}/", {"action": "comment", "body": "شكراً على المشاركة"})
        self.assertEqual(pub.likes.count(), 1)
        self.assertTrue(self.th.notifications.filter(text__contains="أعجب").exists())
        self.assertTrue(self.th.notifications.filter(text__contains="علّق").exists())
        self.client.post(f"/pro/posts/{pub.pk}/", {"action": "like"})  # إلغاء الإعجاب
        self.assertEqual(pub.likes.count(), 0)
        # لا يحذف منشور غيره
        self.assertEqual(self.client.post(f"/pro/posts/{pub.pk}/", {"action": "delete"}).status_code, 403)
        self.client.post(f"/pro/posts/{pub.pk}/", {"action": "report", "reason": "مخالف"})
        rep = ContentReport.objects.get()
        self.client.force_login(self.owner)
        self.assertContains(self.client.get("/platform/network/reports/"), "مخالف")
        self.client.post("/platform/network/reports/", {"rid": rep.pk, "action": "hide"})
        pub.refresh_from_db()
        self.assertTrue(pub.hidden)
        self.client.logout()
        self.assertNotContains(self.client.get("/pro/posts/"), "تعميم مهارة الطلب")

    def test_groups_closed_membership(self):
        from .models import GroupMember, Post, ProGroup
        self.login("sup")
        self.client.post("/pro/groups/", {"g-name": "محللو السلوك في جدة", "g-discipline": "aba", "g-country": "SA",
                                          "g-city": "جدة", "g-privacy": "closed", "g-about": "تبادل خبرات"})
        g = ProGroup.objects.get()
        self.assertTrue(GroupMember.objects.filter(group=g, user=self.sup, is_admin=True).exists())
        self.client.post(f"/pro/g/{g.slug}/", {"action": "post", "p-kind": "article", "p-body": "لقاء الأعضاء الشهري", "p-visibility": "public"})
        self.assertEqual(Post.objects.filter(group=g).count(), 1)
        # غير الأعضاء لا يرون منشورات المجموعة الخاصة
        self.login("th")
        self.assertNotContains(self.client.get(f"/pro/g/{g.slug}/"), "لقاء الأعضاء الشهري")
        self.assertNotContains(self.client.get("/pro/posts/"), "لقاء الأعضاء الشهري")
        self.assertEqual(self.client.post(f"/pro/g/{g.slug}/", {"action": "post", "p-kind": "article", "p-body": "x",
                                                                 "p-visibility": "public"}).status_code, 403)
        self.client.post(f"/pro/g/{g.slug}/", {"action": "join"})
        m = GroupMember.objects.get(group=g, user=self.th)
        self.assertEqual(m.status, "requested")
        self.login("sup")
        self.client.post(f"/pro/g/{g.slug}/", {"action": "approve", "mid": m.pk})
        self.login("th")
        self.assertContains(self.client.get(f"/pro/g/{g.slug}/"), "لقاء الأعضاء الشهري")
        self.assertContains(self.client.get("/pro/posts/?tab=following"), "لقاء الأعضاء الشهري")

    def test_follow_and_endorse(self):
        from .network import profile_for
        p = profile_for(self.th)
        p.visibility, p.interests = "public", ["pecs"]
        p.save()
        self.login("other")
        self.client.post("/network/follow/", {"kind": "profile", "slug": p.slug})
        self.assertEqual(p.followers.count(), 1)
        self.assertTrue(self.th.notifications.filter(text__contains="متابعتك").exists())
        self.client.post(f"/network/endorse/{p.slug}/", {"skill": "pecs"})
        self.assertEqual(p.endorsements.filter(skill="pecs").count(), 1)
        self.assertContains(self.client.get(f"/p/{p.slug}/"), "1 تزكية")
        self.assertEqual(self.client.post(f"/network/endorse/{p.slug}/", {"skill": "bogus"}).status_code, 403)
        # منشوراته تظهر في «من أتابعهم»
        self.login("th")
        self.client.post("/pro/posts/", {"p-kind": "article", "p-body": "مقالة عن دعم السلوك الإيجابي", "p-visibility": "public"})
        self.assertEqual(self.client.post(f"/network/endorse/{p.slug}/", {"skill": "pecs"}).status_code, 403)  # لا يزكّي نفسه
        self.login("other")
        self.assertContains(self.client.get("/pro/posts/?tab=following"), "دعم السلوك الإيجابي")
        self.client.post("/network/follow/", {"kind": "profile", "slug": p.slug, "action": "unfollow"})
        self.assertEqual(p.followers.count(), 0)


class FamilyRatingTests(Base):
    """تقييم الأسر للأخصائيين: الأهلية، والتعديل، والتنبيه، والمتوسطات، والفرق، والخصوصية."""

    def setUp(self):
        super().setUp()
        self.c1.plan = "pro"
        self.c1.save()
        self.parent.display_name = "أم سارة"
        self.parent.save()

    def sessions(self, n, staff=None, start_days_ago=20):
        from .models import Session
        for i in range(n):
            at = timezone.now() - timedelta(days=start_days_ago - i)
            Session.objects.create(child=self.kid, therapist=staff or self.th, started_at=at)

    def rate(self, stars=5, staff=None, **extra):
        return self.client.post(f"/parent/child/{self.kid.pk}/rate/{(staff or self.th).pk}/", {"stars": stars, **extra})

    def test_rating_available_after_sessions_and_editable_for_a_week(self):
        from .models import FamilyRating
        self.login("par")
        self.sessions(2)
        r = self.client.get(f"/parent/child/{self.kid.pk}/")
        self.assertContains(r, "قيّموا فريق")
        self.assertContains(r, "يُتاح التقييم بعد جلستين")
        self.rate()
        self.assertEqual(FamilyRating.objects.count(), 0)
        self.sessions(2, start_days_ago=10)
        self.assertEqual(self.client.get(f"/parent/child/{self.kid.pk}/rate/{self.th.pk}/").status_code, 200)
        self.rate(4, comment="ممتازة في التواصل", communication=5)
        fr = FamilyRating.objects.get()
        self.assertEqual((fr.stars, fr.communication, fr.punctuality, fr.center), (4, 5, None, self.c1))
        self.rate(5)  # تعديل خلال 7 أيام، لا تقييم جديد
        self.assertEqual(FamilyRating.objects.count(), 1)
        self.assertEqual(FamilyRating.objects.get().stars, 5)
        FamilyRating.objects.update(created_at=timezone.now() - timedelta(days=8))
        self.rate(1)  # بعد القفل ولا جلسات جديدة: لا تقييم
        self.assertEqual(FamilyRating.objects.count(), 1)
        self.assertEqual(FamilyRating.objects.get().stars, 5)

    def test_cannot_rate_staff_who_did_not_work_with_child_or_other_center(self):
        from .models import FamilyRating
        self.sessions(4)
        self.login("par")
        self.rate(staff=self.th2)
        self.assertEqual(FamilyRating.objects.count(), 0)
        self.assertEqual(self.client.get(f"/parent/child/{self.kid2.pk}/rate/{self.th.pk}/").status_code, 404)
        self.rate(stars=9)
        self.assertEqual(FamilyRating.objects.count(), 0)

    def test_low_rating_alerts_managers(self):
        from .models import Notification
        self.sessions(4)
        self.login("par")
        self.rate(1, comment="تأخر متكرر")
        self.assertTrue(Notification.objects.filter(user=self.sup, text__contains="تقييم منخفض").exists())
        self.assertFalse(Notification.objects.filter(user=self.th).exists())

    def test_disabled_or_free_plan_hides_rating(self):
        from .models import RatingSettings
        self.sessions(4)
        RatingSettings.objects.create(center=self.c1, enabled=False)
        self.login("par")
        self.assertNotContains(self.client.get(f"/parent/child/{self.kid.pk}/"), "قيّموا فريق")
        self.assertEqual(self.rate().status_code, 403)

    def _bulk(self, n, stars, staff):
        from .models import FamilyRating
        for i in range(n):
            FamilyRating.objects.create(center=self.c1, child=self.kid, parent=self.parent, staff=staff, stars=stars)

    def test_overview_average_after_minimum_and_permissions(self):
        self._bulk(4, 4, self.th)
        self.login("sup")
        r = self.client.get("/ratings/")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "بعد تقييم واحد")
        self._bulk(1, 2, self.th)
        r = self.client.get("/ratings/")
        self.assertContains(r, "<b>3.6</b>")
        self.assertContains(r, self.parent.name)
        self.login("th")
        self.assertEqual(self.client.get("/ratings/").status_code, 403)
        r = self.client.get("/my/ratings/")
        self.assertContains(r, "3.6")
        self.assertNotContains(r, self.parent.name)
        self.assertEqual(self.client.get("/ratings/settings/").status_code, 403)

    def test_team_scope_custom_discipline_and_staff_only(self):
        from .models import RatingSettings, StaffTeam
        self._bulk(3, 5, self.th)
        self._bulk(3, 3, self.th2)
        admin = User.objects.create_user("adm", password=PW, role="center_admin", center=self.c1)
        self.client.force_login(admin)
        self.assertNotContains(self.client.get("/ratings/"), "الفرق <span")  # الأخصائيون فقط افتراضياً
        r = self.client.post("/ratings/settings/", {"enabled": "on", "trigger": "both", "scope": "teams", "team_by": "custom", "every_sessions": 4,
                                                    "min_count": 5, "alert_at": 2, "staff_sees": "on"})
        self.assertEqual(RatingSettings.objects.get(center=self.c1).scope, "teams")
        self.client.post("/ratings/settings/", {"action": "team_add", "name": "الفريق الصباحي", "members": [self.th.pk, self.th2.pk]})
        self.assertEqual(StaffTeam.objects.get().members.count(), 2)
        r = self.client.get("/ratings/")
        self.assertContains(r, "الفريق الصباحي")
        self.assertContains(r, "<b>4.0</b>")
        self.th.discipline, self.th2.discipline = "aba", "slp"
        self.th.save(), self.th2.save()
        RatingSettings.objects.filter(center=self.c1).update(team_by="discipline", min_count=3)
        r = self.client.get("/ratings/")
        self.assertContains(r, "تحليل السلوك التطبيقي")
        self.assertContains(r, "<b>5.0</b>")
        self.assertContains(r, "<b>3.0</b>")
        # فريق مركز آخر لا يُعدَّل
        other_team = StaffTeam.objects.create(center=self.c2, name="س")
        self.assertEqual(self.client.post("/ratings/settings/", {"action": "team_delete", "team": other_team.pk}).status_code, 404)


class PackageRatingTests(Base):
    """طلب التقييم عند نهاية الباقة: إيميل بنجوم، ورابط بلا تسجيل دخول، وتذكير واحد، ونسبة الاستجابة."""

    def setUp(self):
        super().setUp()
        self.c1.plan = "pro"
        self.c1.features_override = {"attendance": True}
        self.c1.save()
        self.parent.email, self.parent.display_name = "mom@example.com", "أم سارة"
        self.parent.save()

    def finish_package(self, size=2):
        from datetime import date
        from .models import Appointment, SessionPackage
        from . import notify as N
        p = SessionPackage.objects.create(child=self.kid, size=size, therapist=self.th)
        for i in range(size):
            a = Appointment.objects.create(package=p, child=self.kid, therapist=self.th, date=date.today() - timedelta(days=size - i),
                                           status="attended", counts=True)
            N.status_changed(a)
        return p

    def link_from_mail(self, body):
        import re
        return re.search(r"https?://\S+/rate/[^/\s]+/", body).group(0).split("://", 1)[1].split("/", 1)[1]

    def test_package_end_sends_email_with_stars_and_link_rating_works_without_login(self):
        from django.core import mail
        from .models import FamilyRating, RatingRequest
        p = self.finish_package()
        rated = [m for m in mail.outbox if "?stars=" in m.alternatives[0][0]]
        self.assertEqual(len(rated), 1)  # الإيميل الآخر: تنبيه اقتراب انتهاء الباقة
        m = rated[0]
        self.assertIn(self.th.name, m.subject)
        html = m.alternatives[0][0]
        self.assertEqual(html.count("?stars="), 5)
        path = "/" + self.link_from_mail(m.body)
        self.finish_package()  # باقة أخرى = طلب آخر، لكن الباقة نفسها لا تُرسل مرتين
        self.assertEqual(RatingRequest.objects.count(), 2)
        from . import notify as N
        N.status_changed(p.appointments.first())
        self.assertEqual(RatingRequest.objects.filter(package=p).count(), 1)
        # فتح الرابط لا يحفظ شيئاً، والنجمة المضغوطة مختارة
        r = self.client.get(path + "?stars=4")
        self.assertContains(r, 'value="4" checked')
        self.assertEqual(FamilyRating.objects.count(), 0)
        r = self.client.post(path, {"stars": 4, "comment": "باقة ممتازة"})
        self.assertContains(r, "شكراً لكم")
        fr = FamilyRating.objects.get()
        self.assertEqual((fr.stars, fr.staff, fr.package, fr.parent), (4, self.th, p, self.parent))
        self.assertEqual(RatingRequest.objects.get(package=p).rating, fr)
        self.client.post(path, {"stars": 5})  # تعديل خلال 7 أيام
        self.assertEqual(FamilyRating.objects.count(), 1)
        self.assertEqual(FamilyRating.objects.get().stars, 5)
        self.assertEqual(self.client.get("/rate/bad-token/").status_code, 404)

    def test_portal_shows_open_package_request_and_reminder_once(self):
        from django.core import mail
        from . import ratings as R
        from .models import RatingRequest
        self.finish_package()
        self.login("par")
        self.assertContains(self.client.get(f"/parent/child/{self.kid.pk}/"), "قيّموا الباقة")
        self.assertEqual(R.send_reminders(), 0)  # قبل 3 أيام
        RatingRequest.objects.update(created_at=timezone.now() - timedelta(days=4))
        self.assertEqual(R.send_reminders(), 1)
        self.assertEqual(R.send_reminders(), 0)
        self.assertIn("تذكير", mail.outbox[-1].subject)

    def test_sessions_only_trigger_and_response_rate(self):
        from .models import RatingRequest, RatingSettings
        rs = RatingSettings.objects.create(center=self.c1, trigger="sessions")
        self.finish_package()
        self.assertEqual(RatingRequest.objects.count(), 0)
        rs.trigger = "package"
        rs.save()
        self.finish_package()
        self.assertEqual(RatingRequest.objects.count(), 1)
        self.login("sup")
        r = self.client.get("/ratings/")
        self.assertContains(r, "0 من 1")
        self.assertContains(r, "قُيّم منها 0")


class FieldworkTests(Base):
    """سجل الخبرة الميدانية: العقد، والفترة وفحص معايير البورد، والتوقيع داخلياً وبرابط، والمرفقات، والتقدّم."""

    def setUp(self):
        super().setUp()
        self.c1.plan = "pro"
        self.c1.save()
        from . import fieldwork as F
        F.ensure_tracks(self.c1)
        from .models import FieldworkTrack
        self.qba = FieldworkTrack.objects.get(center=self.c1, key="qba")

    def contract(self, **kw):
        from datetime import date
        self.login("th")
        data = {"track": self.qba.pk, "supervisor": self.sup.pk, "start_date": date(2026, 1, 1).isoformat(), **kw}
        r = self.client.post("/fieldwork/new/", data)
        from .models import FieldworkContract
        return FieldworkContract.objects.latest("id"), r

    def add(self, c, day, minutes, kind, live=True):
        from datetime import date
        return self.client.post(f"/fieldwork/{c.pk}/", {"action": "entry_add", "date": date(2026, 1, day).isoformat(), "minutes": minutes,
                                                        "kind": kind, **({"live": "on"} if live else {}), "activity": "نشاط"})

    def test_presets_match_qaba(self):
        from .models import FieldworkTrack
        q = FieldworkTrack.objects.get(center=self.c1, key="qasp_s")
        self.assertEqual((self.qba.total_hours, self.qba.min_indirect_pct, self.qba.month_min, self.qba.month_max, self.qba.period_days),
                         (2000, 60, 20, 140, 30))
        self.assertEqual((q.total_hours, q.pct_base), (1000, "total"))

    def test_period_checks_submit_and_supervisor_signs(self):
        from .models import FieldworkPeriod, Notification
        c, r = self.contract()
        p = c.periods.get()
        self.assertEqual(((p.end - p.start).days + 1), 30)
        self.add(c, 5, 600, "direct")         # 10 ساعات مباشر
        self.add(c, 6, 480, "indirect")       # 15 ساعة غير مباشر
        self.add(c, 10, 420, "indirect")
        self.add(c, 7, 30, "sup_group")       # 0.5 جماعي
        from . import fieldwork as F
        s = F.period_summary(p)
        self.assertEqual((s["A"], s["B"], s["independent"], s["supervised"]), (10, 15, 25, 0.5))
        bad = {x["key"] for x in s["checks"] if not x["ok"]}
        self.assertEqual(bad, {"pct", "group", "live"})
        self.assertEqual(s["counted"], 0)
        self.add(c, 8, 60, "sup_ind")         # ساعة فردية مباشرة: 1.5 = 6% والجماعي 33%
        s = F.period_summary(p)
        self.assertTrue(s["ok"], s["checks"])
        self.assertEqual(s["counted"], 25)
        self.assertEqual(self.add(c, 20, 30, "direct").status_code, 302)
        self.assertEqual(self.client.post(f"/fieldwork/{c.pk}/", {"action": "entry_add", "date": "2026-03-01", "minutes": 30,
                                                                   "kind": "direct"}).status_code, 200)  # خارج الفترة
        self.client.post(f"/fieldwork/{c.pk}/", {"action": "period_submit", "period": p.pk})
        p.refresh_from_db()
        self.assertEqual(p.status, "submitted")
        self.assertTrue(Notification.objects.filter(user=self.sup, text__contains="لتوقيعك").exists())
        self.add(c, 9, 60, "direct")  # الفترة مقفلة ولا فترة مفتوحة
        self.assertEqual(F.period_summary(p)["n"], 6)
        # المرشح لا يوقّع لنفسه
        self.assertEqual(self.client.post(f"/fieldwork/{c.pk}/", {"action": "sign", "period": p.pk, "name": "x", "rating": "satisfactory",
                                                                   "attest": "1"}).status_code, 403)
        self.login("sup")
        self.client.post(f"/fieldwork/{c.pk}/", {"action": "sign", "period": p.pk, "name": "نورة المشرفة", "rating": "satisfactory", "attest": "1"})
        p.refresh_from_db()
        self.assertEqual((p.status, p.signed_name, p.summary["counted"]), ("signed", "نورة المشرفة", 25.5))
        self.assertEqual(F.progress(c)["usable"], 25.5)
        self.assertEqual(self.client.get(f"/fieldwork/period/{p.pk}/print/").status_code, 200)
        self.login("th2")
        self.assertEqual(self.client.get(f"/fieldwork/{c.pk}/").status_code, 404)

    def test_external_supervisor_signs_by_email_link_and_month_cap(self):
        from django.core import mail
        import re
        c, r = self.contract(supervisor="", ext_name="د. خالد", ext_email="khaled@example.com", sup_credential="BCBA")
        self.assertIsNone(c.supervisor)
        p = c.periods.get()
        for d in range(2, 22):
            self.add(c, d, 480, "indirect")   # 160 ساعة > 140
        self.add(c, 22, 600, "sup_ind")       # 10 ساعات = 6.25% من 160
        self.client.post(f"/fieldwork/{c.pk}/", {"action": "period_submit", "period": p.pk})
        self.assertEqual(len(mail.outbox), 1)
        path = "/" + re.search(r"https?://[^/]+/(fieldwork/sign/[^/\s]+/)", mail.outbox[0].body).group(1)
        self.client.logout()
        self.assertContains(self.client.get(path), "توقيع الفترة")
        self.client.post(path, {"action": "sign", "name": "خالد", "rating": "needs_improvement", "attest": "1"})
        p.refresh_from_db()
        self.assertEqual((p.status, p.rating, p.summary["counted"]), ("signed", "needs_improvement", 140))
        self.assertContains(self.client.get(path), "تمت معالجة")
        self.assertEqual(self.client.get("/fieldwork/sign/bad/").status_code, 404)

    def test_files_and_tracks_permissions(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        c, r = self.contract()
        pdf = SimpleUploadedFile("c.pdf", b"%PDF-1.4 test", content_type="application/pdf")
        self.client.post(f"/fieldwork/{c.pk}/", {"action": "file_upload", "kind": "contract", "title": "العقد", "file": pdf})
        f = c.files.get()
        self.assertEqual(self.client.get(f"/fieldwork/file/{f.pk}/").content, b"%PDF-1.4 test")
        bad = SimpleUploadedFile("x.exe", b"MZ....", content_type="application/octet-stream")
        self.client.post(f"/fieldwork/{c.pk}/", {"action": "file_upload", "kind": "other", "file": bad})
        self.assertEqual(c.files.count(), 1)
        self.assertEqual(self.client.get("/fieldwork/tracks/").status_code, 403)
        self.login("sup")
        self.assertEqual(self.client.get("/fieldwork/tracks/").status_code, 200)
        self.assertContains(self.client.get("/fieldwork/"), self.th.name)
        self.login("other")
        self.assertEqual(self.client.get(f"/fieldwork/file/{f.pk}/").status_code, 404)
