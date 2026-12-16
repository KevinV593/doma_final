"""Pago del daño de una incidencia registrado como movimiento.

- El pago es de la misma propiedad que la incidencia (referencia compuesta).
- El tipo sale de quién paga: inquilino → ingreso, propietario → egreso.
- No se enlazan pagos a incidencias anuladas o sin responsable.
- Si la incidencia ya tiene pagos, su responsable no cambia.
"""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

SQL = r"""
ALTER TABLE finanzas_movimiento
    ADD CONSTRAINT movimiento_incidencia_de_la_misma_propiedad
    FOREIGN KEY (incidencia_id, propiedad_id) REFERENCES inventario_incidencia (id, propiedad_id);

CREATE FUNCTION movimiento_validar_pago_incidencia() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    v_incidencia record;
BEGIN
    IF NEW.incidencia_id IS NULL THEN
        RETURN NEW;
    END IF;
    SELECT estado, responsable INTO v_incidencia FROM inventario_incidencia WHERE id = NEW.incidencia_id;
    IF TG_OP = 'INSERT' OR NEW.incidencia_id IS DISTINCT FROM OLD.incidencia_id THEN
        IF v_incidencia.estado = 'anulada' THEN
            RAISE EXCEPTION 'No se registran pagos de una incidencia anulada' USING ERRCODE = '23514';
        END IF;
        IF v_incidencia.responsable = '' THEN
            RAISE EXCEPTION 'Indica en la incidencia quién paga el daño antes de registrar el pago' USING ERRCODE = '23514';
        END IF;
    END IF;
    IF (v_incidencia.responsable = 'inquilino' AND NEW.tipo <> 'ingreso')
       OR (v_incidencia.responsable = 'propietario' AND NEW.tipo <> 'egreso') THEN
        RAISE EXCEPTION 'El pago de una incidencia es ingreso si paga el inquilino y egreso si paga el propietario'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER movimiento_f_pago_incidencia BEFORE INSERT OR UPDATE ON finanzas_movimiento
    FOR EACH ROW EXECUTE FUNCTION movimiento_validar_pago_incidencia();

CREATE FUNCTION incidencia_responsable_con_pagos() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.responsable IS DISTINCT FROM OLD.responsable
       AND EXISTS (SELECT 1 FROM finanzas_movimiento WHERE incidencia_id = NEW.id) THEN
        RAISE EXCEPTION 'La incidencia ya tiene pagos registrados: no se puede cambiar quién paga'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER incidencia_c_responsable_con_pagos BEFORE UPDATE OF responsable ON inventario_incidencia
    FOR EACH ROW EXECUTE FUNCTION incidencia_responsable_con_pagos();
"""

REVERSO = r"""
DROP TRIGGER IF EXISTS incidencia_c_responsable_con_pagos ON inventario_incidencia;
DROP FUNCTION IF EXISTS incidencia_responsable_con_pagos();
DROP TRIGGER IF EXISTS movimiento_f_pago_incidencia ON finanzas_movimiento;
DROP FUNCTION IF EXISTS movimiento_validar_pago_incidencia();
ALTER TABLE finanzas_movimiento DROP CONSTRAINT IF EXISTS movimiento_incidencia_de_la_misma_propiedad;
"""


class Migration(migrations.Migration):

    dependencies = [
        ("contratos", "0002_reglas_sql"),
        ("finanzas", "0002_reglas_sql"),
        ("inventario", "0003_responsable_quien_paga"),
        ("propiedades", "0002_reglas_sql"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="movimiento",
            name="incidencia",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="pagos",
                to="inventario.incidencia",
            ),
        ),
        migrations.AddConstraint(
            model_name="movimiento",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("incidencia__isnull", True),
                    ("es_cobro_alquiler", False),
                    _connector="OR",
                ),
                name="movimiento_pago_de_incidencia_no_es_cobro",
            ),
        ),
        migrations.RunSQL(SQL, REVERSO),
    ]
