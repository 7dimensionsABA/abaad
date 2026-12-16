from django.db import migrations, models


def fill(apps, schema_editor):
    Child = apps.get_model("core", "Child")
    User = apps.get_model("core", "User")
    last = {}
    for c in Child.objects.filter(seq__isnull=True).order_by("center_id", "pk"):
        last[c.center_id] = last.get(c.center_id, 0) + 1
        c.seq = last[c.center_id]
        c.save(update_fields=["seq"])
    last = {}
    for u in User.objects.filter(seq__isnull=True, center__isnull=False,
                                 role__in=["center_admin", "supervisor", "therapist"]).order_by("center_id", "pk"):
        last[u.center_id] = last.get(u.center_id, 0) + 1
        u.seq = last[u.center_id]
        u.save(update_fields=["seq"])


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0025_trials_planned"),
    ]

    operations = [
        migrations.AddField(
            model_name="center",
            name="prefix",
            field=models.CharField(blank=True, help_text="حروف إنجليزية أو أرقام (2–6)، مثل 7D. تبدأ به رموز الأطفال (7D-C-0001) والموظفين (7D-S-001).", max_length=6, null=True, unique=True, verbose_name="رمز المركز"),
        ),
        migrations.AddField(
            model_name="child",
            name="seq",
            field=models.PositiveIntegerField(blank=True, editable=False, null=True, verbose_name="تسلسل الطفل في المركز"),
        ),
        migrations.AddField(
            model_name="user",
            name="seq",
            field=models.PositiveIntegerField(blank=True, editable=False, null=True, verbose_name="تسلسل الموظف في المركز"),
        ),
        migrations.RunPython(fill, migrations.RunPython.noop),
    ]
