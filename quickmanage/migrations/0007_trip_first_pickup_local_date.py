from django.db import migrations, models
from django.utils import timezone


def backfill_first_pickup_local_date(apps, schema_editor):
    Trip = apps.get_model("quickmanage", "Trip")
    from quickmanage.import_trips import first_pickup_local_date_from_stops

    batch = []
    for trip in Trip.objects.all().iterator(chunk_size=500):
        pickup = None
        raw = trip.raw if isinstance(trip.raw, dict) else None
        if raw is not None:
            pickup = first_pickup_local_date_from_stops(raw.get("stops"))
        if pickup is None and trip.schedule_date is not None:
            stamp = trip.schedule_date
            if timezone.is_aware(stamp):
                pickup = timezone.localtime(stamp).date()
            else:
                pickup = stamp.date()
        if pickup is None:
            continue
        trip.first_pickup_local_date = pickup
        batch.append(trip)
        if len(batch) >= 500:
            Trip.objects.bulk_update(batch, ["first_pickup_local_date"])
            batch = []
    if batch:
        Trip.objects.bulk_update(batch, ["first_pickup_local_date"])


def noop_reverse(apps, schema_editor):
    return None


class Migration(migrations.Migration):

    dependencies = [
        ("quickmanage", "0006_trip_assigned_driver_ids"),
    ]

    operations = [
        migrations.AddField(
            model_name="trip",
            name="first_pickup_local_date",
            field=models.DateField(
                blank=True,
                help_text="Local date of the first pickup stop appointment.",
                null=True,
            ),
        ),
        migrations.AddIndex(
            model_name="trip",
            index=models.Index(
                fields=["first_pickup_local_date"],
                name="quickmanage_first_p_7c1a2e_idx",
            ),
        ),
        migrations.RunPython(backfill_first_pickup_local_date, noop_reverse),
    ]
