"""Reglas de integridad en PostgreSQL para inventario e incidencias.

- La zona de un bien es del mismo inventario; al borrar la zona, el bien queda sin zona (RF-27).
- La incidencia se registra con la titularidad vigente y no se modifica si es de una anterior (RF-18).
- El bien afectado es de la misma propiedad, y la versión contractual se asigna según la fecha
  de ocurrencia (RF-42, RF-46).
"""
from django.db import migrations

SQL = r"""
ALTER TABLE inventario_bien
    ADD CONSTRAINT bien_zona_del_mismo_inventario
    FOREIGN KEY (zona_id, inventario_id) REFERENCES inventario_zona (id, inventario_id)
    ON DELETE SET NULL (zona_id);

CREATE TRIGGER incidencia_a_titularidad BEFORE INSERT OR UPDATE OR DELETE ON inventario_incidencia
    FOR EACH ROW EXECUTE FUNCTION proteger_titularidad_anterior();

CREATE FUNCTION incidencia_bien_y_version() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.bien_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM inventario_bien b JOIN inventario_inventario i ON i.id = b.inventario_id
        WHERE b.id = NEW.bien_id AND i.propiedad_id = NEW.propiedad_id
    ) THEN
        RAISE EXCEPTION 'El bien afectado no pertenece a la propiedad de la incidencia' USING ERRCODE = '23514';
    END IF;

    IF TG_OP = 'INSERT' OR NEW.fecha_ocurrencia IS DISTINCT FROM OLD.fecha_ocurrencia
       OR NEW.propiedad_id IS DISTINCT FROM OLD.propiedad_id THEN
        NEW.version_contrato_id := (
            SELECT v.id
            FROM contratos_versioncontrato v
            JOIN contratos_contrato c ON c.id = v.contrato_id
            WHERE c.propiedad_id = NEW.propiedad_id
              AND c.fecha_inicio <= NEW.fecha_ocurrencia
              AND (c.fecha_fin IS NULL OR c.fecha_fin >= NEW.fecha_ocurrencia)
              AND v.fecha_efectiva <= NEW.fecha_ocurrencia
            ORDER BY v.fecha_efectiva DESC
            LIMIT 1
        );
    ELSE
        NEW.version_contrato_id := OLD.version_contrato_id;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER incidencia_b_bien_y_version BEFORE INSERT OR UPDATE ON inventario_incidencia
    FOR EACH ROW EXECUTE FUNCTION incidencia_bien_y_version();
"""

REVERSO = r"""
DROP TRIGGER IF EXISTS incidencia_b_bien_y_version ON inventario_incidencia;
DROP FUNCTION IF EXISTS incidencia_bien_y_version();
DROP TRIGGER IF EXISTS incidencia_a_titularidad ON inventario_incidencia;
ALTER TABLE inventario_bien DROP CONSTRAINT IF EXISTS bien_zona_del_mismo_inventario;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("inventario", "0001_initial"),
        ("contratos", "0002_reglas_sql"),
    ]

    operations = [migrations.RunSQL(SQL, REVERSO)]
