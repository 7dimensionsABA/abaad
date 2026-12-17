from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from . import models as m


@admin.register(m.User)
class UAdmin(UserAdmin):
    list_display = ["username", "display_name", "role", "center", "is_active", "last_login"]
    list_filter = ["role", "center", "is_active"]
    search_fields = ["username", "display_name", "email"]
    fieldsets = UserAdmin.fieldsets + (("أبعاد", {"fields": ("center", "role", "display_name", "phone")}),)
    add_fieldsets = UserAdmin.add_fieldsets + (("أبعاد", {"fields": ("center", "role", "display_name")}),)


@admin.register(m.Center)
class CenterAdmin(admin.ModelAdmin):
    list_display = ["name", "city", "plan", "max_children", "subscription_ends", "is_active"]
    list_filter = ["plan", "is_active"]
    search_fields = ["name", "city"]


class SkillInline(admin.TabularInline):
    model = m.Skill
    extra = 1


@admin.register(m.SkillDomain)
class DomainAdmin(admin.ModelAdmin):
    list_display = ["name", "center", "order"]
    inlines = [SkillInline]


@admin.register(m.Child)
class ChildAdmin(admin.ModelAdmin):
    list_display = ["name", "code", "center", "is_active"]
    list_filter = ["center", "is_active"]
    search_fields = ["name", "code"]


@admin.register(m.AuditLog)
class AuditAdmin(admin.ModelAdmin):
    list_display = ["at", "center", "user", "action", "target"]
    list_filter = ["center", "action"]
    readonly_fields = [f.name for f in m.AuditLog._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(m.Branch)
class BranchAdmin(admin.ModelAdmin):
    list_display = ["name", "center", "city"]
    list_filter = ["center"]


for model in [m.Goal, m.TrialRecord, m.BehaviorRecord, m.BehaviorPlan, m.MonthlyReport, m.Session, m.IEP, m.IOARecord, m.FamilyGoal, m.FamilyPractice, m.FamilyEngagement, m.GoalProbe, m.CompetencyAssessment, m.Notification, m.CompetencyFramework]:
    admin.site.register(model)


@admin.register(m.SurveyResponse)
class SurveyAdmin(admin.ModelAdmin):
    """مرجع تقييمات المستخدمين: للعرض فقط، مع تصدير CSV."""
    list_display = ["user", "center", "role_label", "status", "nps", "avg_rating", "submitted_at"]
    list_filter = ["status", "role", "center", ("submitted_at", admin.DateFieldListFilter)]
    search_fields = ["user__username", "user__display_name", "center__name"]
    date_hierarchy = "created_at"
    readonly_fields = ["user", "center", "role", "status", "nps", "snoozes", "snooze_until", "created_at",
                       "submitted_at", "answers_table"]
    exclude = ["answers"]
    actions = ["export_csv"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    @admin.display(description="الدور")
    def role_label(self, obj):
        return dict(m.User.ROLES).get(obj.role, obj.role)

    @admin.display(description="متوسط التقييم (من 5)")
    def avg_rating(self, obj):
        from . import survey
        keys = survey.all_keys()
        vals = [v for k, v in (obj.answers or {}).items() if k in keys and keys[k][1] == "rate" and isinstance(v, int)]
        return round(sum(vals) / len(vals), 2) if vals else "—"

    @admin.display(description="الإجابات")
    def answers_table(self, obj):
        from django.utils.html import format_html, format_html_join
        from . import survey
        titles = {s[0]: s[1] for s in survey.SECTIONS}
        keys = survey.all_keys()
        rows = [(titles.get(keys[k][2], ""), keys[k][0], f"{v} / 5" if keys[k][1] == "rate" else v)
                for k, v in (obj.answers or {}).items() if k in keys]
        if not rows:
            return "—"
        return format_html('<table style="min-width:520px"><tr><th>المحور</th><th>السؤال</th><th>الإجابة</th></tr>{}</table>',
                           format_html_join("", "<tr><td>{}</td><td>{}</td><td><b>{}</b></td></tr>", rows))

    @admin.action(description="تصدير المحدد إلى CSV")
    def export_csv(self, request, queryset):
        import csv
        from django.http import HttpResponse
        from . import survey
        keys = survey.all_keys()
        resp = HttpResponse(content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = 'attachment; filename="abaad-survey.csv"'
        resp.write("﻿")
        w = csv.writer(resp)
        w.writerow(["المستخدم", "المركز", "الدور", "الحالة", "تاريخ الإرسال", "التوصية (0-10)"] + [v[0] for v in keys.values()])
        for r in queryset.select_related("user", "center"):
            w.writerow([r.user.username, r.center.name if r.center_id else "", self.role_label(r), r.get_status_display(),
                        r.submitted_at.strftime("%Y-%m-%d") if r.submitted_at else "", "" if r.nps is None else r.nps]
                       + [(r.answers or {}).get(k, "") for k in keys])
        return resp


@admin.register(m.SessionPackage)
class PackageAdmin(admin.ModelAdmin):
    list_display = ["child", "size", "start_date", "expires_on", "therapist", "is_active"]
    list_filter = ["is_active", "size", "child__center"]
    search_fields = ["child__name"]


@admin.register(m.Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = ["child", "date", "time", "therapist", "status", "reason", "terms", "counts"]
    list_filter = ["status", "reason", "terms", "counts", "child__center"]
    search_fields = ["child__name"]
    date_hierarchy = "date"


class CredentialInline(admin.TabularInline):
    model = m.Credential
    extra = 0
    fields = ["kind", "title", "issuer", "year", "number", "verify_url", "status", "review_note"]


@admin.register(m.ProProfile)
class ProProfileAdmin(admin.ModelAdmin):
    list_display = ["user", "headline", "discipline", "city", "visibility", "founder_no", "is_featured", "updated_at"]
    list_filter = ["discipline", "visibility", "is_featured", "open_to_work", "offers_supervision"]
    search_fields = ["user__username", "user__display_name", "headline", "city"]
    inlines = [CredentialInline]


@admin.register(m.Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ["name", "kind", "sector", "city", "status", "is_featured", "premium_until", "owner", "created_at"]
    list_filter = ["status", "kind", "sector", "is_featured"]
    search_fields = ["name", "city", "owner__username", "owner__email"]


@admin.register(m.Job)
class JobAdmin(admin.ModelAdmin):
    list_display = ["title", "org", "discipline", "employment", "city", "is_open", "created_at"]
    list_filter = ["is_open", "discipline", "employment"]
    search_fields = ["title", "org__name"]


@admin.register(m.Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ["title", "kind", "starts_at", "org", "organizer", "cancelled"]
    list_filter = ["kind", "cancelled", "online"]
    search_fields = ["title"]


@admin.register(m.Post)
class PostAdmin(admin.ModelAdmin):
    list_display = ["id", "author", "kind", "title", "group", "org", "visibility", "hidden", "created_at"]
    list_filter = ["kind", "visibility", "hidden"]
    search_fields = ["title", "body", "author__username"]


@admin.register(m.ProGroup)
class ProGroupAdmin(admin.ModelAdmin):
    list_display = ["name", "discipline", "city", "privacy", "hidden", "owner", "created_at"]
    list_filter = ["privacy", "hidden", "discipline"]
    search_fields = ["name"]


@admin.register(m.ContentReport)
class ContentReportAdmin(admin.ModelAdmin):
    list_display = ["id", "reporter", "post", "comment", "resolved", "created_at"]
    list_filter = ["resolved"]
