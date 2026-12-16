from django.db import migrations


def enable(apps, schema_editor):
    """سجل الحضور ميزة تجريبية: تُفعّل لمركز الأبعاد السبعة (أول مركز) فقط."""
    Center = apps.get_model("core", "Center")
    c = Center.objects.filter(name__icontains="الأبعاد السبعة").order_by("pk").first() or Center.objects.order_by("pk").first()
    if c:
        ov = dict(c.features_override or {})
        ov["attendance"] = True
        c.features_override = ov
        c.save(update_fields=["features_override"])


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0031_center_country"),
    ]

    operations = [migrations.RunPython(enable, migrations.RunPython.noop)]
