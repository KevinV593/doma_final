"""La comisión del administrador externo es parte del contrato de renta temporal: ahí es obligatoria
(20, 25 o 30 %) y en renta fija o anticresis no existe. Reemplaza la regla «porcentaje solo con
administrador externo».

Como en 0003, la regla se agrega como NOT VALID para no hacer fallar la migración con contratos anteriores.
Esos contratos se listan en la terminal: complétales el porcentaje desde Comisiones antes de editarlos,
renovarlos o terminarlos. Si no queda ninguno, la regla se valida al momento.
"""

from django.db import migrations, models

NOMBRE = "contrato_comision_segun_modalidad"
CONDICION = (
    # IS NOT NULL explícito: un CHECK con NULL se considera cumplido.
    "(modalidad = 'renta_temporal' AND porcentaje_comision IS NOT NULL AND porcentaje_comision IN (20, 25, 30)) "
    "OR (modalidad <> 'renta_temporal' AND porcentaje_comision IS NULL)"
)
REGLA = models.Q(
    models.Q(("modalidad", "renta_temporal"), ("porcentaje_comision__isnull", False), ("porcentaje_comision__in", (20, 25, 30))),
    models.Q(models.Q(("modalidad", "renta_temporal"), _negated=True), ("porcentaje_comision__isnull", True)),
    _connector="OR",
)


def avisar_contratos_que_no_cumplen(apps, schema_editor):
    Contrato = apps.get_model("contratos", "Contrato")
    incoherentes = Contrato.objects.exclude(REGLA).select_related("propiedad")
    if not incoherentes.exists():
        with schema_editor.connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE contratos_contrato VALIDATE CONSTRAINT {NOMBRE}")
        return
    print(
        "\n  Aviso: estos contratos no cumplen la regla «renta temporal con comisión de 20, 25 o 30 %; las demás "
        "modalidades sin comisión». Complétalos en Comisiones (o corrígelos en el admin) antes de editarlos:"
    )
    for c in incoherentes:
        porcentaje = f"{c.porcentaje_comision} %" if c.porcentaje_comision is not None else "sin porcentaje"
        print(f"    - Contrato {c.pk} · {c.propiedad.codigo} · {c.modalidad} · {porcentaje} · desde {c.fecha_inicio:%d/%m/%Y}")


class Migration(migrations.Migration):

    dependencies = [
        ("contratos", "0003_contraparte_segun_modalidad"),
    ]

    operations = [
        migrations.RemoveConstraint(model_name="contrato", name="contrato_porcentaje_solo_admin_externo"),
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AddConstraint(
                    model_name="contrato", constraint=models.CheckConstraint(condition=REGLA, name=NOMBRE)
                ),
            ],
            database_operations=[
                migrations.RunSQL(
                    f"ALTER TABLE contratos_contrato ADD CONSTRAINT {NOMBRE} CHECK ({CONDICION}) NOT VALID",
                    f"ALTER TABLE contratos_contrato DROP CONSTRAINT {NOMBRE}",
                ),
            ],
        ),
        migrations.RunPython(avisar_contratos_que_no_cumplen, migrations.RunPython.noop),
    ]
