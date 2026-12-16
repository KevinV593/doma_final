"""Reglas de integridad en PostgreSQL para contrapartes, contratos y versiones.

- Nombre normalizado de inquilinos y administradores externos (RF-32, D-9).
- Contrato y versiones se registran con la titularidad vigente; las versiones de una titularidad
  anterior no se modifican (RF-18).
- La versión 1 surte efecto en el inicio del contrato; las siguientes van en orden (RF-40).
- Una renovación con nueva fecha de fin actualiza la fecha de fin del contrato (D-7).
"""
from django.db import migrations

SQL = r"""
CREATE FUNCTION contraparte_normalizar_nombre() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    NEW.nombre := regexp_replace(btrim(NEW.nombre), '\s+', ' ', 'g');
    NEW.nombre_normalizado := lower(unaccent(NEW.nombre));
    IF NEW.nombre = '' THEN
        RAISE EXCEPTION 'El nombre de la contraparte es obligatorio' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER inquilino_normalizar_nombre BEFORE INSERT OR UPDATE ON contratos_inquilino
    FOR EACH ROW EXECUTE FUNCTION contraparte_normalizar_nombre();
CREATE TRIGGER administradorexterno_normalizar_nombre BEFORE INSERT OR UPDATE ON contratos_administradorexterno
    FOR EACH ROW EXECUTE FUNCTION contraparte_normalizar_nombre();

CREATE TRIGGER contrato_a_titularidad BEFORE INSERT OR UPDATE ON contratos_contrato
    FOR EACH ROW EXECUTE FUNCTION proteger_titularidad_anterior('solo_alta');

CREATE TRIGGER versioncontrato_a_titularidad BEFORE INSERT OR UPDATE OR DELETE ON contratos_versioncontrato
    FOR EACH ROW EXECUTE FUNCTION proteger_titularidad_anterior();

CREATE FUNCTION versioncontrato_validar_orden() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    v_inicio date;
    v_ultima record;
BEGIN
    SELECT fecha_inicio INTO v_inicio FROM contratos_contrato WHERE id = NEW.contrato_id;
    SELECT numero, fecha_efectiva INTO v_ultima FROM contratos_versioncontrato
        WHERE contrato_id = NEW.contrato_id ORDER BY numero DESC LIMIT 1;
    IF v_ultima IS NULL THEN
        IF NEW.numero <> 1 OR NEW.fecha_efectiva <> v_inicio THEN
            RAISE EXCEPTION 'La primera versión debe ser la número 1 y surtir efecto en el inicio del contrato' USING ERRCODE = '23514';
        END IF;
    ELSIF NEW.numero <> v_ultima.numero + 1 OR NEW.fecha_efectiva <= v_ultima.fecha_efectiva THEN
        RAISE EXCEPTION 'La nueva versión debe ser la siguiente en número y surtir efecto después de la anterior' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER versioncontrato_b_validar_orden BEFORE INSERT ON contratos_versioncontrato
    FOR EACH ROW EXECUTE FUNCTION versioncontrato_validar_orden();

CREATE FUNCTION versioncontrato_actualizar_fin() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.fecha_fin IS NOT NULL THEN
        UPDATE contratos_contrato SET fecha_fin = NEW.fecha_fin
            WHERE id = NEW.contrato_id AND fecha_fin IS DISTINCT FROM NEW.fecha_fin;
    END IF;
    RETURN NULL;
END;
$$;

CREATE TRIGGER versioncontrato_c_actualizar_fin AFTER INSERT ON contratos_versioncontrato
    FOR EACH ROW EXECUTE FUNCTION versioncontrato_actualizar_fin();
"""

REVERSO = r"""
DROP TRIGGER IF EXISTS versioncontrato_c_actualizar_fin ON contratos_versioncontrato;
DROP FUNCTION IF EXISTS versioncontrato_actualizar_fin();
DROP TRIGGER IF EXISTS versioncontrato_b_validar_orden ON contratos_versioncontrato;
DROP FUNCTION IF EXISTS versioncontrato_validar_orden();
DROP TRIGGER IF EXISTS versioncontrato_a_titularidad ON contratos_versioncontrato;
DROP TRIGGER IF EXISTS contrato_a_titularidad ON contratos_contrato;
DROP TRIGGER IF EXISTS administradorexterno_normalizar_nombre ON contratos_administradorexterno;
DROP TRIGGER IF EXISTS inquilino_normalizar_nombre ON contratos_inquilino;
DROP FUNCTION IF EXISTS contraparte_normalizar_nombre();
"""


class Migration(migrations.Migration):
    dependencies = [
        ("contratos", "0001_initial"),
        ("propiedades", "0002_reglas_sql"),
    ]

    operations = [migrations.RunSQL(SQL, REVERSO)]
