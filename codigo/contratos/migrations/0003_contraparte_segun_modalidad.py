"""La modalidad define el tipo de contraparte: renta fija y anticresis con inquilino, renta temporal con
administrador externo.

La regla se agrega como NOT VALID: se exige en todo contrato nuevo o editado, pero no hace fallar la migración
si ya hay contratos guardados que no la cumplen. Esos contratos se listan en la terminal para corregirlos;
cuando no quede ninguno, la regla puede validarse con
    ALTER TABLE contratos_contrato VALIDATE CONSTRAINT contrato_contraparte_segun_modalidad;
"""

from django.db import migrations, models

NOMBRE = "contrato_contraparte_segun_modalidad"
CONDICION = (
    "(modalidad IN ('renta_fija', 'anticresis') AND tipo_contraparte = 'inquilino') "
    "OR (modalidad = 'renta_temporal' AND tipo_contraparte = 'administrador_externo')"
)


def avisar_contratos_que_no_cumplen(apps, schema_editor):
    Contrato = apps.get_model("contratos", "Contrato")
    incoherentes = Contrato.objects.exclude(
        models.Q(modalidad__in=["renta_fija", "anticresis"], tipo_contraparte="inquilino")
        | models.Q(modalidad="renta_temporal", tipo_contraparte="administrador_externo")
    ).select_related("propiedad")
    if not incoherentes.exists():
        with schema_editor.connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE contratos_contrato VALIDATE CONSTRAINT {NOMBRE}")
        return
    print(
        "\n  Aviso: estos contratos no cumplen la regla «renta fija y anticresis con inquilino, renta temporal "
        "con administrador externo». Los contratos nuevos ya la cumplen; corrige estos desde el admin:"
    )
    for c in incoherentes:
        print(f"    - Contrato {c.pk} · {c.propiedad.codigo} · {c.modalidad} con {c.tipo_contraparte} desde {c.fecha_inicio:%d/%m/%Y}")


class Migration(migrations.Migration):

    dependencies = [
        ("contratos", "0002_reglas_sql"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AddConstraint(
                    model_name="contrato",
                    constraint=models.CheckConstraint(
                        condition=models.Q(
                            models.Q(("modalidad__in", ["renta_fija", "anticresis"]), ("tipo_contraparte", "inquilino")),
                            models.Q(("modalidad", "renta_temporal"), ("tipo_contraparte", "administrador_externo")),
                            _connector="OR",
                        ),
                        name=NOMBRE,
                    ),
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
