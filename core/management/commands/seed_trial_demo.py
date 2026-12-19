"""إضافة البيانات التجريبية (5 أطفال و5 موظفين) لمركز في التجربة، أو حذفها.

python manage.py seed_trial_demo --center 12
python manage.py seed_trial_demo --all-trials
python manage.py seed_trial_demo --center 12 --remove
"""
from django.core.management.base import BaseCommand, CommandError

from core import demo
from core import permissions as P
from core.models import Center


class Command(BaseCommand):
    help = "إضافة البيانات التجريبية لمراكز التجربة أو حذفها"

    def add_arguments(self, p):
        p.add_argument("--center", help="رقم المركز أو اسمه")
        p.add_argument("--all-trials", action="store_true", help="كل المراكز في تجربة جارية")
        p.add_argument("--remove", action="store_true", help="حذف البيانات التجريبية بدل إضافتها")
        p.add_argument("--backfill", action="store_true",
                       help="لمراكز تجربة المحترف الجارية التي لم تُضف لها من قبل ولم يحذفها مديرها (يُشغَّل عند كل تشغيل)")

    def handle(self, *a, center=None, all_trials=False, remove=False, backfill=False, **kw):
        if backfill:
            try:
                n = demo.backfill()
                self.stdout.write(f"البيانات التجريبية: أُضيفت لـ{n} مركز")
            except Exception as e:  # التشغيل لا يتوقف بسببها
                self.stderr.write(f"تعذّرت إضافة البيانات التجريبية: {e}")
            return
        if center:
            qs = Center.objects.filter(pk=int(center)) if str(center).isdigit() else Center.objects.filter(name=center)
        elif all_trials:
            qs = Center.objects.filter(plan__in=P.TRIAL_PLANS, subscription_ends__isnull=False)
        else:
            raise CommandError("حدد --center أو --all-trials")
        for c in qs:
            if remove:
                kids, users = demo.remove(c)
                self.stdout.write(f"{c.name}: حُذف {kids} أطفال و{users} موظفين تجريبيين")
            else:
                self.stdout.write(f"{c.name}: " + ("أُضيفت البيانات التجريبية" if demo.seed(c) else "موجودة مسبقاً"))
