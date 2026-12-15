from django.db import migrations


class Migration(migrations.Migration):
    """دمج فرعَي الترحيل 0013 (تخصيص تقييم الكفاءة + طرق تقييم التفضيلات) اللذين دُمجا في الوقت نفسه."""

    dependencies = [
        ("core", "0013_competency_framework"),
        ("core", "0013_preference_methods"),
    ]

    operations = []
