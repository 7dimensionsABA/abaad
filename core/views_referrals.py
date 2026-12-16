"""صفحات الإحالة: صفحة الرابط العامة، وقائمة الإحالات في لوحة المنصة."""
from django.contrib import messages
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from . import referrals as R
from .access import platform_required
from .forms import ReferralLeadForm
from .models import Center, ReferralLead


def landing(request, code):
    """رابط الإحالة العام: نموذج طلب تجربة يصل لفريق أبعاد مع اسم المركز المُحيل."""
    referrer = Center.objects.filter(referral_code=(code or "").upper(), is_active=True).first()
    if not referrer:
        raise Http404
    form = ReferralLeadForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if form.cleaned_data.get("company"):  # فخ البرامج الآلية: نتظاهر بالنجاح
            return render(request, "core/referral_thanks.html", {"referrer": referrer})
        lead = form.save(commit=False)
        lead.referrer = referrer
        lead.save()
        R.notify_lead(lead)
        return render(request, "core/referral_thanks.html", {"referrer": referrer})
    return render(request, "core/referral_landing.html", {"form": form, "referrer": referrer,
                                                          "reward_months": R.REWARD_DAYS // 30})


def center_card(request, center):
    """بيانات بطاقة «ادعُ مركزاً» في الإعدادات."""
    R.ensure_code(center)
    link = request.build_absolute_uri(reverse("referral_landing", args=[center.referral_code]))
    joined = center.referrals.all()
    return {
        "link": link, "code": center.referral_code,
        "leads": center.referral_leads.count(), "joined": joined.count(),
        "rewarded": joined.exclude(referral_rewarded_at=None).count(),
        "credit": center.referral_credit_days, "reward_months": R.REWARD_DAYS // 30,
        "share_text": f"نستخدم أبعاد لمتابعة بيانات الأطفال وتقاريرهم. سجّل مركزك من هنا واحصل على شهرين مجاناً: {link}",
    }


@platform_required
def platform_list(request):
    leads = ReferralLead.objects.select_related("referrer", "converted_center")[:300]
    top = (Center.objects.annotate(n_leads=Count("referral_leads", distinct=True), n_joined=Count("referrals", distinct=True),
                                   n_rewarded=Count("referrals", filter=~Q(referrals__referral_rewarded_at=None), distinct=True))
           .filter(Q(n_leads__gt=0) | Q(n_joined__gt=0)).order_by("-n_rewarded", "-n_joined", "-n_leads"))
    return render(request, "core/platform_referrals.html", {"leads": leads, "top": top, "nav": "platform",
                                                            "reward_days": R.REWARD_DAYS})


@platform_required
def lead_dismiss(request, lid):
    lead = get_object_or_404(ReferralLead, pk=lid)
    if request.method == "POST":
        lead.delete()
        messages.success(request, "حُذف الطلب")
    return redirect("platform_referrals")
