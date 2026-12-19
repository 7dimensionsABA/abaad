from django.db import migrations


def to_symbol(level, target):
    if level >= target:
        return "+"
    return "P+" if level > 0 else "-"


def forwards(apps, schema_editor):
    """إيقاف «مستوى المساعدة»: تتحول الأهداف والمهارات إلى محاولات منفصلة (+ − P+ P−).
    أعداد السجلات لا تتغير (المستقل = صحيح، المساعدة الجزئية = تلقين صحيح، المساعدة الكاملة = خطأ)،
    ويُعاد كتابة تسلسل المحاولات بالرموز نفسها حتى يظهر صحيحاً في الجلسة والملاحظات."""
    Goal = apps.get_model("core", "Goal")
    Skill = apps.get_model("core", "Skill")
    TrialRecord = apps.get_model("core", "TrialRecord")
    Skill.objects.filter(kind="assist").update(kind="dtt")
    for g in Goal.objects.filter(kind="assist"):
        tgt = g.assist_target or 5
        for r in TrialRecord.objects.filter(goal=g):
            parts = [p for p in (r.sequence or "").split() if len(p) == 2 and p[0] == "A" and p[1] in "012345"]
            if parts:
                r.sequence = " ".join(to_symbol(int(p[1]), tgt) for p in parts)[:500]
                r.save(update_fields=["sequence"])
        g.kind = "dtt"
        g.save(update_fields=["kind"])


class Migration(migrations.Migration):
    dependencies = [("core", "0054_center_trial_used")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
