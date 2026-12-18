from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("quickmanage", "0004_entities_and_dispatcher_fk"),
    ]

    operations = [
        migrations.AddField(
            model_name="trip",
            name="assigned_truck_ids",
            field=models.JSONField(
                blank=True,
                default=list,
                help_text="Distinct non-nil stops[].assigned_truck.id values on this trip.",
            ),
        ),
    ]
