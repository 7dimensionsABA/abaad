"""الدخول باسم المستخدم أو رقم الجوال أو البريد الإلكتروني."""
from django.contrib.auth.backends import ModelBackend

from .invites import normalize_phone
from .models import User


class PhoneEmailBackend(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        if not username or not password:
            return None
        ident = username.strip()
        users = []
        if "@" in ident:
            users = list(User.objects.filter(email__iexact=ident, is_active=True))
        else:
            phone = normalize_phone(ident)
            if phone:
                users = [u for u in User.objects.filter(phone__endswith=phone[-9:], is_active=True) if normalize_phone(u.phone) == phone]
        if len(users) != 1:  # غير موجود أو مكرر: لا نخمّن
            return None
        u = users[0]
        if u.check_password(password) and self.user_can_authenticate(u):
            return u
        return None
