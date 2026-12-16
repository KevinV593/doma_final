"""Fotografía opcional del bien en lugar de los atributos nombre/valor (RF-23, RF-25 revisados).

Se elimina la columna `atributos` con su contenido. Ninguna otra tabla la usaba.
"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventario", "0003_responsable_quien_paga"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="bien",
            name="bien_atributos_objeto",
        ),
        migrations.RemoveField(
            model_name="bien",
            name="atributos",
        ),
        migrations.AddField(
            model_name="bien",
            name="fotografia",
            field=models.ImageField(blank=True, upload_to="bienes/%Y/%m/"),
        ),
    ]
