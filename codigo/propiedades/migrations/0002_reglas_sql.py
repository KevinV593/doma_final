"""Reglas de integridad en PostgreSQL para propiedades y titularidades.

- Código legible por tipo (CAS-001, DEP-001, LOC-001), único e inmutable (RF-05, D-17).
- El tipo no cambia después del alta (RF-11, D-17).
- El titular debe tener rol Propietario (RF-07, RF-14).
- Función común que protege los registros de titularidades anteriores (RF-18, D-2).
"""
from django.db import migrations

SQL = r"""
CREATE SEQUENCE propiedad_codigo_casa_seq;
CREATE SEQUENCE propiedad_codigo_departamento_seq;
CREATE SEQUENCE propiedad_codigo_local_comercial_seq;

CREATE FUNCTION propiedad_asignar_codigo() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    numero bigint;
    prefijo text;
BEGIN
    CASE NEW.tipo
        WHEN 'casa' THEN prefijo := 'CAS'; numero := nextval('propiedad_codigo_casa_seq');
        WHEN 'departamento' THEN prefijo := 'DEP'; numero := nextval('propiedad_codigo_departamento_seq');
        WHEN 'local_comercial' THEN prefijo := 'LOC'; numero := nextval('propiedad_codigo_local_comercial_seq');
        ELSE RAISE EXCEPTION 'Tipo de propiedad no válido: %', NEW.tipo USING ERRCODE = '23514';
    END CASE;
    NEW.codigo := prefijo || '-' || CASE WHEN numero < 1000 THEN lpad(numero::text, 3, '0') ELSE numero::text END;
    RETURN NEW;
END;
$$;

CREATE TRIGGER propiedad_a_asignar_codigo BEFORE INSERT ON propiedades_propiedad
    FOR EACH ROW EXECUTE FUNCTION propiedad_asignar_codigo();

CREATE FUNCTION propiedad_proteger_codigo_tipo() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.codigo IS DISTINCT FROM OLD.codigo THEN
        RAISE EXCEPTION 'El código de la propiedad no se puede modificar' USING ERRCODE = '23514';
    END IF;
    IF NEW.tipo IS DISTINCT FROM OLD.tipo THEN
        RAISE EXCEPTION 'El tipo de la propiedad no se puede modificar después del alta' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER propiedad_b_proteger_codigo_tipo BEFORE UPDATE ON propiedades_propiedad
    FOR EACH ROW EXECUTE FUNCTION propiedad_proteger_codigo_tipo();

CREATE FUNCTION titularidad_validar_propietario() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM usuarios_usuario WHERE id = NEW.propietario_id AND rol = 'propietario') THEN
        RAISE EXCEPTION 'El titular debe ser un usuario con rol Propietario' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER titularidad_validar_propietario BEFORE INSERT OR UPDATE OF propietario_id ON propiedades_titularidad
    FOR EACH ROW EXECUTE FUNCTION titularidad_validar_propietario();

CREATE FUNCTION titularidad_vigente(p_propiedad bigint) RETURNS bigint LANGUAGE sql STABLE AS $$
    SELECT id FROM propiedades_titularidad WHERE propiedad_id = p_propiedad AND fin IS NULL;
$$;

-- Protege los registros de titularidades anteriores (RF-18). Se usa desde contratos, inventario y finanzas.
-- Argumento opcional 'solo_alta': solo exige la titularidad vigente al insertar (lo usa contrato,
-- que puede terminarse o cambiar su porcentaje después de un cambio de titular).
CREATE FUNCTION proteger_titularidad_anterior() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    v_propiedad bigint;
    v_vigente bigint;
    v_solo_alta boolean := TG_NARGS > 0 AND TG_ARGV[0] = 'solo_alta';
BEGIN
    IF TG_TABLE_NAME = 'contratos_versioncontrato' THEN
        IF TG_OP = 'DELETE' THEN
            SELECT propiedad_id INTO v_propiedad FROM contratos_contrato WHERE id = OLD.contrato_id;
        ELSE
            SELECT propiedad_id INTO v_propiedad FROM contratos_contrato WHERE id = NEW.contrato_id;
        END IF;
    ELSIF TG_OP = 'DELETE' THEN
        v_propiedad := OLD.propiedad_id;
    ELSE
        v_propiedad := NEW.propiedad_id;
    END IF;

    v_vigente := titularidad_vigente(v_propiedad);

    IF TG_OP = 'INSERT' THEN
        IF NEW.titularidad_id IS DISTINCT FROM v_vigente THEN
            RAISE EXCEPTION 'El registro debe pertenecer a la titularidad vigente de la propiedad' USING ERRCODE = '23514';
        END IF;
        RETURN NEW;
    END IF;

    IF TG_OP = 'UPDATE' AND NEW.titularidad_id IS DISTINCT FROM OLD.titularidad_id THEN
        RAISE EXCEPTION 'No se puede cambiar la titularidad de un registro' USING ERRCODE = '23514';
    END IF;

    IF NOT v_solo_alta AND OLD.titularidad_id IS DISTINCT FROM v_vigente THEN
        RAISE EXCEPTION 'El registro pertenece a una titularidad anterior y solo puede consultarse (RF-18)' USING ERRCODE = '23514';
    END IF;

    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$;
"""

REVERSO = r"""
DROP FUNCTION IF EXISTS proteger_titularidad_anterior() CASCADE;
DROP FUNCTION IF EXISTS titularidad_vigente(bigint);
DROP TRIGGER IF EXISTS titularidad_validar_propietario ON propiedades_titularidad;
DROP FUNCTION IF EXISTS titularidad_validar_propietario();
DROP TRIGGER IF EXISTS propiedad_b_proteger_codigo_tipo ON propiedades_propiedad;
DROP FUNCTION IF EXISTS propiedad_proteger_codigo_tipo();
DROP TRIGGER IF EXISTS propiedad_a_asignar_codigo ON propiedades_propiedad;
DROP FUNCTION IF EXISTS propiedad_asignar_codigo();
DROP SEQUENCE IF EXISTS propiedad_codigo_casa_seq;
DROP SEQUENCE IF EXISTS propiedad_codigo_departamento_seq;
DROP SEQUENCE IF EXISTS propiedad_codigo_local_comercial_seq;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("propiedades", "0001_initial"),
        ("usuarios", "0001_initial"),
    ]

    operations = [migrations.RunSQL(SQL, REVERSO)]
