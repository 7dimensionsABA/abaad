from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import path

from core import views as v
from core import views_parents as vp
from core import views_board as vb
from core import views_security as sec

admin.site.site_header = "أبعاد — إدارة المنصة"
admin.site.site_title = "أبعاد"
admin.site.index_title = "لوحة التحكم"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("login/", auth_views.LoginView.as_view(template_name="core/login.html", redirect_authenticated_user=True), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("password/", auth_views.PasswordChangeView.as_view(template_name="core/form_page.html", success_url="/", extra_context={"title": "تغيير كلمة المرور"}), name="password_change"),
    path("2fa/", sec.security, name="security"),
    path("2fa/setup/", sec.setup, name="two_factor_setup"),
    path("2fa/verify/", sec.verify, name="two_factor_verify"),
    path("2fa/codes/", sec.regenerate_codes, name="two_factor_codes"),
    path("2fa/disable/", sec.disable, name="two_factor_disable"),
    path("staff/<int:uid>/reset-2fa/", sec.reset_user, name="staff_reset_2fa"),
    path("", v.home, name="home"),
    path("dashboard/", v.dashboard, name="dashboard"),
    path("children/", v.children_list, name="children"),
    path("children/new/", v.child_edit, name="child_new"),
    path("children/<int:pk>/", v.child_detail, name="child"),
    path("children/<int:pk>/edit/", v.child_edit, name="child_edit"),
    path("children/<int:pk>/assessment/new/", v.assessment_edit, name="assessment_new"),
    path("children/<int:pk>/assessment/<int:aid>/", v.assessment_edit, name="assessment_edit"),
    path("children/<int:pk>/iep/", v.iep_create, name="iep_create"),
    path("children/<int:pk>/goals/new/", v.goal_create, name="goal_create"),
    path("goals/<int:gid>/", v.goal_update, name="goal_update"),
    path("children/<int:pk>/live/", v.live_session, name="live"),
    path("api/children/<int:pk>/session/", v.live_save, name="live_save"),
    path("api/children/<int:pk>/behavior/", v.behavior_save, name="behavior_save"),
    path("behavior/<int:rid>/delete/", v.behavior_delete, name="behavior_delete"),
    path("children/<int:pk>/bip/new/", v.bip_edit, name="bip_new"),
    path("children/<int:pk>/bip/<int:plan_id>/", v.bip_edit, name="bip_edit"),
    path("children/<int:pk>/bip/<int:plan_id>/print/", v.bip_print, name="bip_print"),
    path("children/<int:pk>/report/", v.report_edit, name="report"),
    path("children/<int:pk>/report/print/", v.report_print, name="report_print"),
    path("children/<int:pk>/progress/print/", v.progress_print, name="progress_print"),
    path("children/<int:pk>/export.xlsx", v.export_xlsx, name="export"),
    path("children/<int:pk>/family-report/", v.family_report, name="family_report"),
    path("children/<int:pk>/ioa/", v.ioa_save, name="ioa_save"),
    path("ioa/<int:rid>/delete/", v.ioa_delete, name="ioa_delete"),
    path("children/<int:pk>/preferences/new/", v.pref_new, name="pref_new"),
    path("api/children/<int:pk>/preferences/", v.pref_save, name="pref_save"),
    path("preferences/<int:aid>/delete/", v.pref_delete, name="pref_delete"),
    path("children/<int:pk>/notes/", v.note_add, name="note_add"),
    path("settings/", v.center_settings, name="settings"),
    path("staff/", v.staff_list, name="staff"),
    path("staff/new/", v.staff_edit, name="staff_new"),
    path("staff/<int:uid>/", v.staff_edit, name="staff_edit"),
    path("skills/", v.skills_bank, name="skills_bank"),
    path("audit/", v.audit_log, name="audit"),
    path("permissions/", v.permissions_page, name="permissions"),
    path("children/<int:pk>/parents/invite/", vp.invite_create, name="invite_create"),
    path("children/<int:pk>/parents/<int:uid>/unlink/", vp.parent_unlink, name="parent_unlink"),
    path("children/<int:pk>/board/", vb.board_edit, name="board_edit"),
    path("api/children/<int:pk>/board/", vb.board_card_save, name="board_card_save"),
    path("api/cards/<int:cid>/delete/", vb.board_card_delete, name="board_card_delete"),
    path("api/cards/<int:cid>/audio/", vb.board_card_audio, name="board_card_audio"),
    path("invites/<int:iid>/send/", vp.invite_send, name="invite_send"),
    path("invites/<int:iid>/revoke/", vp.invite_revoke, name="invite_revoke"),
    path("invite/<str:token>/", vp.invite_accept, name="invite_accept"),
    path("parent/", v.parent_home, name="parent_home"),
    path("parent/child/<int:pk>/", v.parent_child, name="parent_child"),
    path("parent/child/<int:pk>/report/<int:rid>/", v.parent_report, name="parent_report"),
    path("parent/child/<int:pk>/family-report/", v.parent_family_report, name="parent_family_report"),
    path("platform/", v.platform_home, name="platform_home"),
    path("platform/centers/new/", v.platform_center, name="platform_center_new"),
    path("platform/centers/<int:cid>/", v.platform_center, name="platform_center"),
    path("platform/enter/<int:cid>/", v.platform_enter, name="platform_enter"),
    path("platform/exit/", v.platform_exit, name="platform_exit"),
]
