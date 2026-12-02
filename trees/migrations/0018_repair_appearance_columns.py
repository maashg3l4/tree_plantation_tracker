from django.db import migrations


def repair_appearance_columns(apps, schema_editor):
    connection = schema_editor.connection
    fields = (
        ("Profile", "appearance_preferences"),
        ("Tree", "color_tag"),
    )

    for model_name, field_name in fields:
        model = apps.get_model("trees", model_name)
        with connection.cursor() as cursor:
            existing_columns = {
                column.name
                for column in connection.introspection.get_table_description(
                    cursor, model._meta.db_table
                )
            }

        field = model._meta.get_field(field_name)
        if field.column not in existing_columns:
            schema_editor.add_field(model, field)


class Migration(migrations.Migration):

    dependencies = [
        ("trees", "0017_profile_appearance_preferences_tree_color_tag"),
    ]

    operations = [
        migrations.RunPython(
            repair_appearance_columns,
            reverse_code=migrations.RunPython.noop,
        ),
    ]
