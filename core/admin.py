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
