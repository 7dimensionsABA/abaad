from django.db import migrations, models


def forwards(apps, schema_editor):
    """التسجيلات بعد تاريخ بدء التدخل في خطة السلوك نفسه تُعلَّم «بعد التدخل»."""
    Plan = apps.get_model("core", "BehaviorPlan")
    Record = apps.get_model("core", "BehaviorRecord")
    for p in Plan.objects.exclude(intervention_start=None):
        Record.objects.filter(child_id=p.child_id, behavior=p.behavior, recorded_at__date__gte=p.intervention_start).exclude(
            measure="abc").update(phase="intervention")


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0002_plans_permissions"),
    ]

    operations = [
        migrations.AddField(
            model_name="behaviorrecord",
            name="phase",
            field=models.CharField(choices=[("baseline", "قبل التدخل"), ("intervention", "بعد التدخل")], default="baseline",
                                   max_length=12, verbose_name="المرحلة"),
        ),
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
