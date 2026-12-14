"""ينشئ حساب مدير المنصة من متغيرات البيئة عند أول تشغيل، ولا يغيّر كلمة المرور إذا كان الحساب موجوداً.
PLATFORM_ADMIN_USERNAME و PLATFORM_ADMIN_PASSWORD و PLATFORM_ADMIN_EMAIL (اختياري).
PLATFORM_ADMIN_RENAME_FROM (اختياري): اسم حساب مدير منصة موجود يُعاد تسميته إلى PLATFORM_ADMIN_USERNAME
مع تحديث البريد، دون تغيير كلمة المرور. احذف المتغير بعد نجاح التغيير."""
import os

from django.contrib.auth.password_validation import validate_password
from django.core.management.base import BaseCommand

from core.models import User


class Command(BaseCommand):
    help = "إنشاء مدير المنصة من متغيرات البيئة إن لم يكن موجوداً"

    def handle(self, *a, **kw):
        username = os.environ.get("PLATFORM_ADMIN_USERNAME", "").strip()
        password = os.environ.get("PLATFORM_ADMIN_PASSWORD", "")
        if not username or not password:
            self.stdout.write("PLATFORM_ADMIN_USERNAME/PASSWORD غير مضبوطة؛ تم التخطي.")
            return
        rename_from = os.environ.get("PLATFORM_ADMIN_RENAME_FROM", "").strip()
        if rename_from and rename_from != username and not User.objects.filter(username=username).exists():
            old = User.objects.filter(username=rename_from, role="platform").first()
            if old:
                old.username = username
                email = os.environ.get("PLATFORM_ADMIN_EMAIL", "").strip()
                if email:
                    old.email = email
                old.save(update_fields=["username", "email"])
                self.stdout.write(self.style.SUCCESS(f"أُعيدت تسمية مدير المنصة إلى {username}. احذف PLATFORM_ADMIN_RENAME_FROM."))
                return
        if User.objects.filter(username=username).exists():
            self.stdout.write(f"الحساب {username} موجود؛ لم يتغير شيء.")
            return
        u = User(username=username, email=os.environ.get("PLATFORM_ADMIN_EMAIL", ""), role="platform",
                 is_superuser=True, is_staff=True, display_name="مدير المنصة")
        validate_password(password, u)
        u.set_password(password)
        u.save()
        self.stdout.write(self.style.SUCCESS(f"أُنشئ مدير المنصة {username}. سيُطلب منه تفعيل التحقق الثنائي عند أول دخول."))
