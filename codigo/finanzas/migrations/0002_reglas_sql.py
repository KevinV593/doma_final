"""Reglas de integridad en PostgreSQL para finanzas.

- El movimiento cae en el período de su propiedad y mes; el período se crea si no existe (RF-49).
- Fecha no anterior a la titularidad vigente (D-1); el cobro de alquiler es de un contrato de la
  misma propiedad, que no es anticresis y que ya había iniciado (RF-48, D-11).
- Nada cambia en un período cerrado: movimientos ni liquidaciones (RF-49, RF-51, RF-52, RF-56).
- Registrar, corregir o borrar un cobro, o cambiar el porcentaje, deja la liquidación pendiente de
  recálculo (RF-55, D-12).
- No se cierra un período con comisiones pendientes de liquidar o recalcular; un período cerrado no
  se modifica ni se reabre (RF-56, D-4, D-14).
"""
from django.db import migrations

SQL = r"""
ALTER TABLE finanzas_movimiento
    ADD CONSTRAINT movimiento_contrato_de_la_misma_propiedad
    FOREIGN KEY (contrato_id, propiedad_id) REFERENCES contratos_contrato (id, propiedad_id);

-- Movimiento ---------------------------------------------------------------------------

CREATE FUNCTION movimiento_asignar_periodo() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    v_mes date := date_trunc('month', NEW.fecha)::date;
BEGIN
    INSERT INTO finanzas_periodo (propiedad_id, mes) VALUES (NEW.propiedad_id, v_mes)
        ON CONFLICT (propiedad_id, mes) DO NOTHING;
    SELECT id INTO NEW.periodo_id FROM finanzas_periodo WHERE propiedad_id = NEW.propiedad_id AND mes = v_mes;
    RETURN NEW;
END;
$$;

CREATE TRIGGER movimiento_a_asignar_periodo BEFORE INSERT OR UPDATE ON finanzas_movimiento
    FOR EACH ROW EXECUTE FUNCTION movimiento_asignar_periodo();

CREATE FUNCTION movimiento_validar_reglas() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    v_efectiva date;
    v_contrato record;
BEGIN
    SELECT fecha_efectiva INTO v_efectiva FROM propiedades_titularidad
        WHERE propiedad_id = NEW.propiedad_id AND fin IS NULL;
    IF v_efectiva IS NOT NULL AND NEW.fecha < v_efectiva THEN
        RAISE EXCEPTION 'La fecha del movimiento no puede ser anterior a la fecha efectiva de la titularidad vigente (%)', v_efectiva
            USING ERRCODE = '23514';
    END IF;

    IF NEW.es_cobro_alquiler THEN
        SELECT modalidad, fecha_inicio INTO v_contrato FROM contratos_contrato WHERE id = NEW.contrato_id;
        IF v_contrato.modalidad = 'anticresis' THEN
            RAISE EXCEPTION 'No se registran cobros de alquiler en un contrato de anticresis' USING ERRCODE = '23514';
        END IF;
        IF NEW.fecha < v_contrato.fecha_inicio THEN
            RAISE EXCEPTION 'El cobro no puede ser anterior al inicio del contrato' USING ERRCODE = '23514';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER movimiento_b_validar_reglas BEFORE INSERT OR UPDATE ON finanzas_movimiento
    FOR EACH ROW EXECUTE FUNCTION movimiento_validar_reglas();

CREATE TRIGGER movimiento_c_titularidad BEFORE INSERT OR UPDATE OR DELETE ON finanzas_movimiento
    FOR EACH ROW EXECUTE FUNCTION proteger_titularidad_anterior();

-- Período abierto (adaptado de la base anterior) ------------------------------------------

CREATE FUNCTION finanzas_proteger_registro_mensual() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    v_anterior bigint;
    v_siguiente bigint;
    v_periodo record;
BEGIN
    IF TG_OP <> 'INSERT' THEN v_anterior := OLD.periodo_id; END IF;
    IF TG_OP <> 'DELETE' THEN v_siguiente := NEW.periodo_id; END IF;
    FOR v_periodo IN
        SELECT cerrado_en FROM finanzas_periodo WHERE id IN (v_anterior, v_siguiente) ORDER BY id FOR UPDATE
    LOOP
        IF v_periodo.cerrado_en IS NOT NULL THEN
            RAISE EXCEPTION 'El período está cerrado' USING ERRCODE = '23514';
        END IF;
    END LOOP;
    IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER movimiento_d_periodo_abierto BEFORE INSERT OR UPDATE OR DELETE ON finanzas_movimiento
    FOR EACH ROW EXECUTE FUNCTION finanzas_proteger_registro_mensual();

CREATE TRIGGER liquidacion_a_periodo_abierto BEFORE INSERT OR UPDATE OR DELETE ON finanzas_liquidacioncomision
    FOR EACH ROW EXECUTE FUNCTION finanzas_proteger_registro_mensual();

-- Pendiente de recálculo -------------------------------------------------------------------

CREATE FUNCTION movimiento_marcar_recalculo() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE'
       AND (OLD.monto, OLD.fecha, OLD.contrato_id, OLD.es_cobro_alquiler, OLD.periodo_id)
           IS NOT DISTINCT FROM (NEW.monto, NEW.fecha, NEW.contrato_id, NEW.es_cobro_alquiler, NEW.periodo_id) THEN
        RETURN NULL;
    END IF;
    IF TG_OP <> 'INSERT' AND OLD.es_cobro_alquiler THEN
        UPDATE finanzas_liquidacioncomision SET estado = 'pendiente_recalculo'
            WHERE contrato_id = OLD.contrato_id AND periodo_id = OLD.periodo_id AND estado = 'vigente';
    END IF;
    IF TG_OP <> 'DELETE' AND NEW.es_cobro_alquiler THEN
        UPDATE finanzas_liquidacioncomision SET estado = 'pendiente_recalculo'
            WHERE contrato_id = NEW.contrato_id AND periodo_id = NEW.periodo_id AND estado = 'vigente';
    END IF;
    RETURN NULL;
END;
$$;

CREATE TRIGGER movimiento_e_marcar_recalculo AFTER INSERT OR UPDATE OR DELETE ON finanzas_movimiento
    FOR EACH ROW EXECUTE FUNCTION movimiento_marcar_recalculo();

CREATE FUNCTION contrato_porcentaje_marcar_recalculo() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.porcentaje_comision IS DISTINCT FROM OLD.porcentaje_comision THEN
        UPDATE finanzas_liquidacioncomision l SET estado = 'pendiente_recalculo'
            FROM finanzas_periodo p
            WHERE l.periodo_id = p.id AND p.cerrado_en IS NULL
              AND l.contrato_id = NEW.id AND l.estado = 'vigente';
    END IF;
    RETURN NULL;
END;
$$;

CREATE TRIGGER contrato_b_porcentaje_recalculo AFTER UPDATE OF porcentaje_comision ON contratos_contrato
    FOR EACH ROW EXECUTE FUNCTION contrato_porcentaje_marcar_recalculo();

-- Liquidación -----------------------------------------------------------------------------

CREATE FUNCTION liquidacion_validar() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM contratos_contrato c JOIN finanzas_periodo p ON p.propiedad_id = c.propiedad_id
        WHERE c.id = NEW.contrato_id AND p.id = NEW.periodo_id AND c.tipo_contraparte = 'administrador_externo'
    ) THEN
        RAISE EXCEPTION 'La liquidación debe ser de un contrato con administrador externo y de un período de la misma propiedad'
            USING ERRCODE = '23514';
    END IF;
    IF NEW.comision <> round(NEW.base * NEW.porcentaje / 100, 2) THEN
        RAISE EXCEPTION 'La comisión debe ser base × porcentaje / 100' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER liquidacion_b_validar BEFORE INSERT OR UPDATE ON finanzas_liquidacioncomision
    FOR EACH ROW EXECUTE FUNCTION liquidacion_validar();

-- Cierre del período ------------------------------------------------------------------------

CREATE FUNCTION finanzas_proteger_cierre() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.cerrado_en IS NOT NULL THEN
        RAISE EXCEPTION 'El período está cerrado' USING ERRCODE = '23514';
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    IF NEW.cerrado_en IS NOT NULL THEN
        IF EXISTS (
            SELECT 1 FROM finanzas_liquidacioncomision WHERE periodo_id = NEW.id AND estado = 'pendiente_recalculo'
        ) THEN
            RAISE EXCEPTION 'Hay comisiones pendientes de recálculo en el período' USING ERRCODE = '23514';
        END IF;
        IF EXISTS (
            SELECT 1
            FROM finanzas_movimiento m
            JOIN contratos_contrato c ON c.id = m.contrato_id
            WHERE m.periodo_id = NEW.id AND m.es_cobro_alquiler
              AND c.tipo_contraparte = 'administrador_externo'
              AND NOT EXISTS (
                  SELECT 1 FROM finanzas_liquidacioncomision l WHERE l.periodo_id = NEW.id AND l.contrato_id = c.id
              )
        ) THEN
            RAISE EXCEPTION 'Hay comisiones pendientes de liquidar en el período' USING ERRCODE = '23514';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER periodo_proteger_cierre BEFORE UPDATE OR DELETE ON finanzas_periodo
    FOR EACH ROW EXECUTE FUNCTION finanzas_proteger_cierre();
"""

REVERSO = r"""
DROP TRIGGER IF EXISTS periodo_proteger_cierre ON finanzas_periodo;
DROP FUNCTION IF EXISTS finanzas_proteger_cierre();
DROP TRIGGER IF EXISTS liquidacion_b_validar ON finanzas_liquidacioncomision;
DROP FUNCTION IF EXISTS liquidacion_validar();
DROP TRIGGER IF EXISTS contrato_b_porcentaje_recalculo ON contratos_contrato;
DROP FUNCTION IF EXISTS contrato_porcentaje_marcar_recalculo();
DROP TRIGGER IF EXISTS movimiento_e_marcar_recalculo ON finanzas_movimiento;
DROP FUNCTION IF EXISTS movimiento_marcar_recalculo();
DROP TRIGGER IF EXISTS liquidacion_a_periodo_abierto ON finanzas_liquidacioncomision;
DROP TRIGGER IF EXISTS movimiento_d_periodo_abierto ON finanzas_movimiento;
DROP FUNCTION IF EXISTS finanzas_proteger_registro_mensual();
DROP TRIGGER IF EXISTS movimiento_c_titularidad ON finanzas_movimiento;
DROP TRIGGER IF EXISTS movimiento_b_validar_reglas ON finanzas_movimiento;
DROP FUNCTION IF EXISTS movimiento_validar_reglas();
DROP TRIGGER IF EXISTS movimiento_a_asignar_periodo ON finanzas_movimiento;
DROP FUNCTION IF EXISTS movimiento_asignar_periodo();
ALTER TABLE finanzas_movimiento DROP CONSTRAINT IF EXISTS movimiento_contrato_de_la_misma_propiedad;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("finanzas", "0001_initial"),
        ("contratos", "0002_reglas_sql"),
    ]

    operations = [migrations.RunSQL(SQL, REVERSO)]
