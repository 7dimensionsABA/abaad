"""يُشغَّل كل 15 دقيقة من مهمة مجدولة: تذكيرات المواعيد للأسر، والملخص اليومي للأخصائيين، وتنبيهات فريق الحالة.

آمن للتكرار: كل تذكير وملخص يُرسل مرة واحدة فقط (NotifyLog).
"""
from django.core.management.base import BaseCommand

from core import notify as N


class Command(BaseCommand):
    help = "إرسال تذكيرات المواعيد والملخصات اليومية المستحقة"

    def handle(self, *args, **opts):
        r = N.send_reminders()
        d = N.send_daily()
        pr = N.send_prep()
        c = N.send_continuity()
        a = N.send_achievements()
        ct = N.send_case()
        self.stdout.write(f"reminders={r} daily={d} prep={pr} continuity={c} achievements={a} case={ct}")
