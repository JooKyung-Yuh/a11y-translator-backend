from django.db import migrations

# issues.category -> default work role for auto-assignment
RULES = [
    ('color_contrast', 'designer'),
    ('alt_text', 'developer'),
    ('keyboard', 'developer'),
    ('form_label', 'developer'),
    ('other', 'pm'),
]


def seed(apps, schema_editor):
    RoleRule = apps.get_model('tasks', 'RoleRule')
    for category, work_role in RULES:
        RoleRule.objects.update_or_create(category=category, defaults={'work_role': work_role})


def unseed(apps, schema_editor):
    apps.get_model('tasks', 'RoleRule').objects.filter(category__in=[c for c, _ in RULES]).delete()


class Migration(migrations.Migration):
    dependencies = [('tasks', '0001_initial')]
    operations = [migrations.RunPython(seed, unseed)]
