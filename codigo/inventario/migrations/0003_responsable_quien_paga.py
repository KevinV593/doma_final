"""«Responsable» pasa de texto libre a quién paga el daño: inquilino o propietario.

Los textos existentes se convierten: los que mencionan «inquilino» quedan como inquilino, los que
mencionan «propietario» como propietario y el resto queda vacío. Para poder convertir incidencias
de titularidades anteriores se suspenden un momento los triggers de la tabla (RF-18) y se reactivan
al terminar.
"""

from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contratos", "0002_reglas_sql"),
        ("inventario", "0002_reglas_sql"),
        ("propiedades", "0002_reglas_sql"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RunSQL(
            r"""
            ALTER TABLE inventario_incidencia DISABLE TRIGGER USER;
            UPDATE inventario_incidencia SET responsable = CASE
                WHEN unaccent(lower(responsable)) LIKE '%inquilino%' THEN 'inquilino'
                WHEN unaccent(lower(responsable)) LIKE '%propietario%' THEN 'propietario'
                ELSE '' END;
            ALTER TABLE inventario_incidencia ENABLE TRIGGER USER;
            """,
            migrations.RunSQL.noop,
        ),
        migrations.AlterField(
            model_name="incidencia",
            name="responsable",
            field=models.CharField(
                blank=True,
                choices=[("inquilino", "Inquilino"), ("propietario", "Propietario")],
                default="",
                max_length=11,
            ),
        ),
        migrations.AddConstraint(
            model_name="incidencia",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("responsable__in", ["", "inquilino", "propietario"])
                ),
                name="incidencia_responsable_valido",
            ),
        ),
        migrations.AddConstraint(
            model_name="incidencia",
            constraint=models.UniqueConstraint(
                fields=("id", "propiedad"), name="incidencia_id_propiedad_unico"
            ),
        ),
    ]
