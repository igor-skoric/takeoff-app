from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("quickmanage", "0005_trip_assigned_truck_ids"),
    ]

    operations = [
        migrations.AddField(
            model_name="trip",
            name="assigned_driver_ids",
            field=models.JSONField(
                blank=True,
                default=list,
                help_text="Distinct non-nil stops[].assigned_drivers[].id values on this trip.",
            ),
        ),
    ]
