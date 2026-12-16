# Análisis de la arquitectura de despliegue frente al modelo de datos

Fuente: `referencias/arquitectura_de_despliegue.jpg` (PROY-INM-2026-G2). Revisión del 16/12/2026. Solo es un análisis: no se creó código ni base de datos.

## 1. Qué define la arquitectura

| Capa | Contenido |
|---|---|
| Frontend | Navegador (Chrome, Firefox, Brave). Plantillas HTML renderizadas por Django, con Bootstrap 5 como archivos estáticos locales. Seis módulos: Usuarios, Propiedades, Contratos, Inventario, Finanzas y Reportes |
| Comunicación | Docker Compose con red interna. Navegador → Apache2 por HTTPS (VM: 8443 u 8080; producción prevista 80/443); Apache2 → Gunicorn (`web:8000`); Gunicorn → Django por WSGI; Django → PostgreSQL (`db:5432`) |
| Backend | Contenedor `apache` (proxy inverso, termina HTTPS y sirve estáticos) y contenedor `web` (Gunicorn + Django 5.2). Django organizado en URLs/vistas, plantillas, seguridad y permisos (RNF-01: rol y titularidad), módulos, servicios de negocio en `services.py` (RN-01 a RN-12: comisión, utilidad y cierre), ORM y gestor de PDF (RNF-05) |
| Datos | Contenedor `db` con PostgreSQL 17 y su volumen; volumen `static_files` (collectstatic, montado en solo lectura en Apache); volumen de PDF (contratos y comprobantes) al que solo se accede a través de Django |
| Entorno | VM de pruebas Ubuntu Server 22.04, Docker Engine y Compose, 1 vCPU, 1 GB de RAM, 25 GB de SSD |

## 2. Cómo encaja el modelo acordado

### Apps de Django y tablas

| App | Tablas del modelo | Herramientas que nombra la arquitectura |
|---|---|---|
| usuarios | usuario (modelo propio de usuario) | `django.contrib.auth`, Group, Permission, sesiones |
| propiedades | propiedad, titularidad | ORM, ModelForm, `transaction.atomic()` |
| inventario | inventario, zona, bien, incidencia | ModelForm, ForeignKey, DecimalField, gestor de PDF |
| contratos | inquilino, administrador_externo, contrato, version_contrato | ORM, FileField, gestor de PDF |
| finanzas | periodo, movimiento, liquidacion_comision | `Decimal`, DecimalField, `Sum`, `transaction.atomic()`, `select_for_update()` |
| reportes | ninguna (solo consultas) | plantillas, csv, ReportLab, openpyxl opcional |

Las dependencias van en un solo sentido: propiedades ← inventario, contratos ← finanzas; inventario depende de contratos solo por `incidencia.version_contrato_id`. No hay ciclos.

### Reglas: qué declara Django y qué va en SQL dentro de migraciones

| Regla | Dónde |
|---|---|
| `CHECK`, únicos, únicos parciales (un titular vigente, un inventario por propiedad, una liquidación por contrato y mes) | `Meta.constraints` de Django (`CheckConstraint`, `UniqueConstraint(condition=...)`) |
| Sin solapes de titularidad y de contratos | `ExclusionConstraint` de `django.contrib.postgres` + extensión `btree_gist` (operación `BtreeGistExtension`) |
| Normalizar nombres de inquilino y administrador externo | extensión `unaccent` (`UnaccentExtension`) + trigger, o cálculo en `save()` |
| Valores de lista (tipo, estado, modalidad…) | `TextChoices` + `CheckConstraint`, en lugar de tipos `ENUM` de PostgreSQL |
| FK compuestas (zona del mismo inventario; contrato de la misma propiedad) y `ON DELETE SET NULL (zona_id)` | Django 5.2 no las declara: `RunSQL` en una migración |
| Triggers (período cerrado, pendiente de recálculo, versión de la incidencia, fecha no anterior a la titularidad, código inmutable) | `RunSQL` en migraciones; se mantienen los dos triggers de cierre del SQL anterior, adaptados |
| Permisos por rol y titularidad (RF-18), flujos atómicos, cálculos del resumen | Django: capa de seguridad y `services.py`, como indica la arquitectura |

Archivos PDF: las columnas `*_ruta` del modelo serán `FileField` (guardan la ruta en el volumen de PDF); la descarga pasa por una vista de Django que revisa permisos.

## 3. Diferencias y preguntas antes de implementar

1. **Numeración de RF desactualizada.** Las tarjetas citan la numeración antigua (por ejemplo, Contratos «RF-09 a RF-13», Finanzas «RF-21 a RF-29»). Con el docx actual sería: Propiedades RF-01 a RF-18 y RF-30; Inventario RF-19 a RF-29 e incidencias RF-41 a RF-47; Contratos RF-31 a RF-40 y RF-57; Finanzas RF-48 a RF-56. ¿Actualizas el diagrama?
2. **Informe externo.** Finanzas menciona «informe externo manual», que dejamos fuera del incremento 1 porque ningún RF lo pide. ¿Se queda fuera o hay un RF que falta?
3. **Reportes.** No hay RF de reportes en el docx actual; RF-50 y RF-56 solo piden el resumen mensual en pantalla. ¿El módulo Reportes (CSV, PDF, Excel) entra en el incremento 1?
4. **«Modalidades» en Propiedades.** En el modelo, la modalidad está en el contrato y no en la propiedad. Solo hay que ajustar el texto de la tarjeta.
5. **Roles.** La arquitectura usa Group y Permission; el modelo tenía una columna `rol`. Recomiendo un modelo de usuario propio con `cedula` y `rol`, y un grupo por rol para los permisos. El modelo de usuario propio tiene que existir antes de la primera migración.
6. **RNF y RN.** La arquitectura cita RNF-01 a RNF-06 y RN-01 a RN-12, que no están en `referencias/`. ¿Me los pasas para revisar si cambian algo del modelo?
7. **Zona horaria.** La fecha efectiva de la titularidad y la terminación del contrato son «el día de la confirmación». Hay que fijar `TIME_ZONE = "America/Guayaquil"` y `USE_TZ = True`.
8. **Memoria de la VM.** Con 1 GB de RAM corren PostgreSQL, Gunicorn y Apache a la vez. Conviene 2 workers de Gunicorn y una configuración pequeña de PostgreSQL.
9. **Bootstrap local.** Para cambiar colores sin compilar Sass basta un `custom.css` que redefina las variables CSS de Bootstrap 5.3 (`--bs-primary`, etc.). Si quieres cambiar más cosas, se instala con npm y se compila el Sass.
10. **«Seis pantallas».** La tarjeta de Bootstrap dice que «las seis pantallas» usan su CSS y JS; parece referirse a los seis módulos.

## 4. Decisiones (16/12/2026)

| # | Decisión |
|---|---|
| A-1 | La numeración de RF del diagrama de arquitectura es la antigua y se queda así; el diagrama solo sirve de referencia. |
| A-2 | El informe externo manual del administrador queda fuera del incremento 1. |
| A-3 | Las exportaciones CSV, PDF y Excel del módulo Reportes quedan fuera del incremento 1. |
| A-4 | Los RNF y las RN no se consideran por ahora. |
| A-5 | Usuario propio de Django con `cedula` y `rol`, y un grupo de Django por rol (Administrador, Propietario, Contador) con sus permisos. Al guardar el usuario, el sistema lo deja solo en el grupo de su rol, para que rol y grupo no se contradigan. |
| A-6 | El usuario inicia sesión con su cédula y contraseña (`USERNAME_FIELD = "cedula"`); el correo queda como dato único. |
