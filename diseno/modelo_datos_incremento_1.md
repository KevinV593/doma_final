# Modelo de datos propuesto · Incremento 1

Sistema web de gestión inmobiliaria · Primera revisión cerrada (16/12/2026)

Fuentes revisadas: `referencias/RF de gestión inmobiliaria.docx` (RF-01 a RF-56), `referencias/entidad_relacion.pdf` y `referencias/referencia_doma_2026-12-15_solo_estructura.sql`. Cuando difieren, mandan los RF. El docx de requisitos ya incluye los cambios acordados (sección 7); la versión anterior quedó como `referencias/RF de gestión inmobiliaria (original antes de revisión 2026-12-16).docx`. La sección 1 compara contra los RF originales.

Este documento es solo diseño. No crea tablas ni código. Los nombres de tablas son provisionales (sin prefijos de aplicación) y los tipos indicados son los de PostgreSQL 17.

---

## Diagrama entidad–relación

Para verlo como imagen, abre `diagrama_er_incremento_1.pdf` o `diagrama_er_incremento_1.png` (en esta misma carpeta) con doble clic. El bloque siguiente es el mismo diagrama en Mermaid: se dibuja solo en GitHub y en la vista previa de VS Code (Ctrl+Shift+V) con la extensión «Markdown Preview Mermaid Support».

```mermaid
erDiagram
    USUARIO ||--o{ TITULARIDAD : "es titular"
    PROPIEDAD ||--|{ TITULARIDAD : "tiene"
    PROPIEDAD ||--|| INVENTARIO : "tiene"
    INVENTARIO ||--o{ ZONA : "organiza"
    INVENTARIO ||--o{ BIEN : "contiene"
    ZONA |o--o{ BIEN : "agrupa"
    PROPIEDAD ||--o{ CONTRATO : "tiene"
    INQUILINO |o--o{ CONTRATO : "firma"
    ADMINISTRADOR_EXTERNO |o--o{ CONTRATO : "gestiona"
    CONTRATO ||--|{ VERSION_CONTRATO : "tiene"
    PROPIEDAD ||--o{ INCIDENCIA : "registra"
    BIEN |o--o{ INCIDENCIA : "afecta"
    VERSION_CONTRATO |o--o{ INCIDENCIA : "vigente en"
    PROPIEDAD ||--o{ PERIODO : "tiene"
    PERIODO ||--o{ MOVIMIENTO : "agrupa"
    PROPIEDAD ||--o{ MOVIMIENTO : "registra"
    CONTRATO |o--o{ MOVIMIENTO : "cobro de alquiler"
    CONTRATO ||--o{ LIQUIDACION_COMISION : "genera"
    PERIODO ||--o{ LIQUIDACION_COMISION : "incluye"
    TITULARIDAD ||--o{ CONTRATO : "registrado en"
    TITULARIDAD ||--o{ VERSION_CONTRATO : "registrada en"
    TITULARIDAD ||--o{ INCIDENCIA : "registrada en"
    TITULARIDAD ||--o{ MOVIMIENTO : "registrado en"

    USUARIO {
        bigint id PK
        varchar cedula UK
        varchar nombres
        varchar apellidos
        varchar correo UK
        varchar contrasenia_hash
        enum rol "administrador | propietario | contador"
        boolean activo
    }
    PROPIEDAD {
        bigint id PK
        varchar codigo UK "CAS-001, DEP-001, LOC-001"
        enum tipo "fijo: casa | departamento | local_comercial"
        varchar direccion
        boolean es_unidad
        varchar identificador_unidad "si es_unidad"
        numeric superficie_m2 "mayor que 0"
        numeric valor_adquisicion
        smallint anio_adquisicion
        enum estado "activa | baja"
        date fecha_baja
        bigint baja_por FK
    }
    TITULARIDAD {
        bigint id PK
        bigint propiedad_id FK
        bigint propietario_id FK
        timestamptz inicio
        timestamptz fin "NULL = vigente"
        date fecha_efectiva
    }
    INVENTARIO {
        bigint id PK
        bigint propiedad_id FK,UK
        enum estado "pendiente_revision | sin_bienes | con_bienes"
    }
    ZONA {
        bigint id PK
        bigint inventario_id FK
        varchar nombre "unico por inventario"
    }
    BIEN {
        bigint id PK
        bigint inventario_id FK
        bigint zona_id FK "NULL = sin zona"
        varchar nombre
        int cantidad "mayor que 0"
        enum estado_conservacion "nuevo | bueno | regular | malo"
        numeric valor_unitario
        jsonb atributos
        timestamptz retirado_en "solo con incidencias"
    }
    INQUILINO {
        bigint id PK
        varchar nombre
        varchar nombre_normalizado UK
    }
    ADMINISTRADOR_EXTERNO {
        bigint id PK
        varchar nombre
        varchar nombre_normalizado UK
    }
    CONTRATO {
        bigint id PK
        bigint propiedad_id FK
        bigint titularidad_id FK
        enum modalidad "renta_fija | renta_temporal | anticresis"
        enum tipo_contraparte "inquilino | administrador_externo"
        bigint inquilino_id FK "uno de los dos"
        bigint administrador_externo_id FK "uno de los dos"
        date fecha_inicio
        date fecha_fin "vigente"
        numeric monto_anticresis
        int plazo_meses
        numeric porcentaje_comision "20 | 25 | 30"
        timestamptz terminado_en
    }
    VERSION_CONTRATO {
        bigint id PK
        bigint contrato_id FK
        bigint titularidad_id FK
        int numero
        date fecha_efectiva
        date fecha_fin
        varchar documento_ruta "PDF"
        enum entrega "con_entrega | sin_entrega"
        boolean inventario_pendiente
    }
    INCIDENCIA {
        bigint id PK
        bigint propiedad_id FK
        bigint titularidad_id FK
        bigint bien_id FK "si afecta a un bien"
        bigint version_contrato_id FK "segun la fecha"
        date fecha_ocurrencia
        text descripcion
        enum afecta "inmueble | bien"
        varchar responsable
        numeric monto_danio
        varchar factura_ruta
        enum estado "activa | anulada"
        text motivo_anulacion
    }
    PERIODO {
        bigint id PK
        bigint propiedad_id FK
        date mes "unico por propiedad"
        timestamptz cerrado_en "NULL = abierto"
        bigint cerrado_por FK
        numeric ingresos_brutos
        numeric egresos_operativos
        numeric comisiones
        numeric utilidad_neta
    }
    MOVIMIENTO {
        bigint id PK
        bigint propiedad_id FK
        bigint periodo_id FK
        bigint titularidad_id FK
        bigint contrato_id FK "solo cobro de alquiler"
        enum tipo "ingreso | egreso"
        boolean es_cobro_alquiler
        date fecha
        varchar concepto
        numeric monto "mayor que 0"
        varchar comprobante_ruta
    }
    LIQUIDACION_COMISION {
        bigint id PK
        bigint contrato_id FK
        bigint periodo_id FK
        numeric base
        numeric porcentaje
        numeric comision
        enum estado "vigente | pendiente_recalculo"
    }
```

---

## 1. Diferencias encontradas que afectan el diseño

| # | Dónde | Qué tiene la base anterior | Qué piden los RF | RF |
|---|---|---|---|---|
| D1 | Propiedad | `nombre`, `infraestructura`; no tiene dirección, identificador de unidad ni código | Dirección, identificador de unidad opcional, código único automático e inmutable | RF-02, RF-05, RF-09, RF-10 |
| D2 | Propiedad | `anio_adquisicion >= 0`; superficie sin control | Superficie > 0; mismas validaciones al editar | RF-03, RF-04, RF-11 |
| D3 | Titularidad | Índice único `(propietario_id, propiedad_id) WHERE fecha_fin IS NULL`: permite dos titulares vigentes distintos a la vez. Fechas de tipo `date` | Un solo titular vigente; cambio inmediato en una operación; no se distingue qué titularidad generó cada registro | RF-14, RF-15, RF-17, RF-18, RF-30 |
| D4 | Inventario | `propiedad_id` sin restricción única (puede haber varios por propiedad) y `contrato_id` único (inventario atado a un contrato); sin estado | Un único inventario actual por propiedad, con estado «Pendiente de revisión / Sin bienes / Con bienes» | RF-20, RF-21, RF-23, RF-28, RF-29 |
| D5 | Bien | `zona_id NOT NULL`; `cantidad >= 0`; sin atributos | Bien sin zona permitido; cantidad > 0; atributos nombre/valor | RF-23, RF-24, RF-25, RF-27 |
| D6 | Contrato | `contraparte` como texto libre; `amoblado`, `inspeccion`, `estado_devolucion`; sin control de fechas ni superposición | Tipo de contraparte (Inquilino / Administrador externo) + nombre, sin cuenta; fin ≥ inicio; sin superposición en la misma propiedad | RF-32, RF-33 |
| D7 | Versión de contrato | `vigente_hasta`; no hay fecha efectiva ni detalle de entrega | Fecha efectiva por versión, decisión de entrega y copia fiel de los bienes entregados | RF-36 a RF-40 |
| D8 | Incidencia | Sin fecha ni estado; `bien_id` apunta al bien vivo (si el bien cambia o se borra, se pierde el historial) | Fecha de ocurrencia, estado Activa/Anulada con motivo, quién y cuándo; vínculo con la versión contractual y el bien entregado | RF-41 a RF-47 |
| D9 | Movimiento | Solo cuelga del período; no distingue cobro de alquiler ni egreso operativo; no se vincula a contrato; comprobante obligatorio; monto sin control | Cobro de alquiler vinculado al contrato; egresos operativos identificados; monto > 0; comprobante opcional | RF-48, RF-49, RF-50 |
| D10 | Comisión | `configuracioncomision` única por propiedad; `liquidacion` única por período (propiedad y mes) | Porcentaje (20/25/30) por contrato con administrador externo; una liquidación por contrato y mes; estado «pendiente de recálculo» | RF-53, RF-54, RF-55 |
| D11 | Cierre | Triggers que bloquean cambios en período cerrado (se conservan); totales obligatorios aunque el período esté abierto | Cierre solo si no hay comisiones pendientes; guarda totales, fecha y usuario | RF-56 |
| D12 | Fuera de alcance | `informeexterno`, `reservaexterna`, `historialestado`; en el ER, `CATEGORIAS`/`CLASIFICA` | Ningún RF del incremento 1 los usa (INQUILINOS y ADMIN_EXTER se conservan como `inquilino` y `administrador_externo`, ver 2.3) | — |

---

## 2. Entidades

Convenciones: PK `id bigint GENERATED ALWAYS AS IDENTITY`; dinero `numeric(14,2)`; marcas de tiempo `timestamptz`. «Obl.» = NOT NULL. Todas las tablas que registran acciones llevan `registrado_por` (FK usuario) y `registrado_en`; se omiten en las tablas siguientes para abreviar.

### 2.1 Se conservan (con ajustes)

**usuario** (ER: USUARIOS con especialización Administrador / Propietario / Contador)

| Atributo | Obl. | Nota |
|---|---|---|
| cedula | sí | única |
| nombres, apellidos | sí | |
| correo | sí | único (sin distinguir mayúsculas) |
| contrasenia_hash | sí | |
| rol | sí | `administrador`, `propietario`, `contador` (especialización total y disjunta en una sola tabla) |
| activo | sí | |

**propiedad** (ER: PROPIEDADES)

| Atributo | Obl. | Nota |
|---|---|---|
| codigo | sí | único, generado al insertar, inmutable (RF-05). Prefijo por tipo + correlativo por tipo de al menos 3 dígitos: `CAS-001`, `DEP-004`, `LOC-012` (D-17) |
| tipo | sí | `casa`, `departamento`, `local_comercial` (RF-01). No se edita después del alta (RF-11, D-17) |
| direccion | sí | RF-02 |
| es_unidad | sí | indica si es unidad dentro de edificio o conjunto (RF-02) |
| identificador_unidad | condicional | obligatorio si `es_unidad` (ej. «4B», «Local 3») |
| superficie_m2 | sí | `numeric(12,2) > 0` (RF-04) |
| valor_adquisicion | sí | USD, ≥ 0 (RF-03) |
| anio_adquisicion | sí | entre un mínimo razonable y el año actual (RF-03) |
| estado | sí | `activa`, `baja` (RF-13) |
| fecha_baja, baja_por | condicional | obligatorios si `estado = baja` |

Se quitan `nombre` e `infraestructura` (no los pide ningún RF).

**titularidad** (ER: relación TITULARIDAD Propietario–Propiedad)

| Atributo | Obl. | Nota |
|---|---|---|
| propiedad_id | sí | FK |
| propietario_id | sí | FK usuario con rol `propietario` (RF-07, RF-14) |
| inicio | sí | `timestamptz`, instante de confirmación (RF-30) |
| fin | no | NULL = vigente |
| fecha_efectiva | sí | `date` de solo lectura que se muestra al usuario (día de `inicio`) |

Cambio clave: se usa el instante (`timestamptz`) y no solo la fecha, para que dos titularidades del mismo día no se solapen y cada registro quede asignado sin ambigüedad. Además, **cada registro histórico guarda `titularidad_id`** (ver 2.4).

**inventario** (ER: INVENTARIO) · el «registro actual de bienes»

| Atributo | Obl. | Nota |
|---|---|---|
| propiedad_id | sí | **único**: un inventario por propiedad (RF-20); se crea con la propiedad |
| estado | sí | `pendiente_revision`, `sin_bienes`, `con_bienes` (RF-21, RF-23, RF-28, RF-29) |

Se quita `contrato_id`: la relación con el contrato pasa a ser una copia por versión (2.2). «Eliminar el registro actual» (RF-29) borra zonas y bienes y devuelve el estado a `pendiente_revision`; la fila del inventario se conserva. Los bienes marcados como retirados no cuentan para el estado ni para los totales del inventario (D-8).

**zona** (ER: ZONA)

| Atributo | Obl. | Nota |
|---|---|---|
| inventario_id | sí | FK |
| nombre | sí | único por inventario sin distinguir mayúsculas (RF-22, RF-26) |

Las sugerencias por tipo de propiedad (RF-22) son un catálogo fijo de la aplicación, no una tabla. Se quita `tipo_zona`/`descripcion` del ER.

**bien** (ER: ITEMS)

| Atributo | Obl. | Nota |
|---|---|---|
| inventario_id | sí | FK; el bien pertenece a la propiedad a través de su inventario |
| zona_id | no | NULL = sin zona (RF-24, RF-27). FK compuesta `(zona_id, inventario_id)` para que la zona sea del mismo inventario; `ON DELETE SET NULL (zona_id)` |
| nombre | sí | |
| cantidad | sí | entero > 0 (RF-23) |
| estado_conservacion | sí | `nuevo`, `bueno`, `regular`, `malo` (D-10) |
| valor_unitario | sí | USD ≥ 0. El valor total (cantidad × valor) se calcula, no se guarda (RF-24) |
| retirado_en, retirado_por | no | solo para bienes con incidencias: al retirarlos se marcan y salen del inventario actual en vez de borrarse (D-8) |
| atributos | sí | `jsonb` objeto `{nombre: valor}`, vacío por defecto (RF-23, RF-25). Alternativa en 2.4 |

**contrato** (ER: CONTRATOS)

| Atributo | Obl. | Nota |
|---|---|---|
| propiedad_id | sí | FK |
| titularidad_id | sí | titularidad vigente al registrarlo |
| modalidad | sí | `renta_fija`, `renta_temporal`, `anticresis` (RF-32) |
| tipo_contraparte | sí | `inquilino`, `administrador_externo` (RF-32). No se elige: lo define la modalidad (renta fija y anticresis → `inquilino`; renta temporal → `administrador_externo`) |
| inquilino_id | condicional | FK a `inquilino`; obligatorio si y solo si `tipo_contraparte = inquilino` (D-9) |
| administrador_externo_id | condicional | FK a `administrador_externo`; obligatorio si y solo si `tipo_contraparte = administrador_externo` (D-9) |
| fecha_inicio | sí | |
| fecha_fin | condicional | obligatoria en anticresis o si el contrato tiene vencimiento; ≥ inicio (RF-33). Es la fecha de fin vigente: se actualiza con cada renovación (D-7) o al terminar el contrato (D-3) |
| monto_anticresis, plazo_meses | condicional | obligatorios y > 0 solo en anticresis (RF-33). En anticresis `fecha_fin` = inicio + plazo en meses, calculada por el sistema y de solo lectura (D-13) |
| porcentaje_comision | no | 20, 25 o 30; solo si la contraparte es administrador externo (RF-53) |
| terminado_en, terminado_por | no | se llenan al terminar el contrato; la fecha de fin pasa a ser el día de la terminación (decisión D-3) |

Se quitan `amoblado`, `inspeccion`, `estado_devolucion` (no están en los RF de este incremento).

**version_contrato** (ER: HISTORIAL)

| Atributo | Obl. | Nota |
|---|---|---|
| contrato_id | sí | FK |
| numero | sí | ≥ 1, único por contrato |
| fecha_efectiva | sí | la versión 1 = fecha de inicio del contrato (RF-40); única por contrato y creciente con `numero` |
| documento_ruta, documento_nombre, sha256 | sí | PDF notarizado (RF-34, RF-40) |
| fecha_fin | no | fecha de fin pactada en esta versión; al confirmarla se copia a `contrato.fecha_fin` y se vuelve a validar la superposición (D-7) |
| entrega | sí | `con_entrega` (se entregan los bienes del inventario) o `sin_entrega` (RF-36, RF-40, D-6). El detalle de lo entregado consta en el PDF (D-16) |
| inventario_pendiente | sí | `true` si el inventario estaba «Pendiente de revisión» al confirmar (RF-36, RF-39) |
| titularidad_id | sí | titularidad vigente al registrar la versión (RF-18, RF-40) |

Se quita `vigente_hasta`: se deduce de la fecha efectiva de la versión siguiente. La renovación no cambia el porcentaje de comisión (D-7).

**incidencia** (ER: DANIOS)

| Atributo | Obl. | Nota |
|---|---|---|
| propiedad_id | sí | FK |
| titularidad_id | sí | |
| fecha_ocurrencia | sí | ≤ hoy (RF-41) |
| descripcion | sí | |
| afecta | sí | `inmueble`, `bien` (RF-41) |
| version_contrato_id | no | versión vigente en la fecha de ocurrencia, si había contrato; la asigna un trigger y se recalcula si cambia la fecha (RF-42, RF-46) |
| bien_id | condicional | obligatorio si `afecta = bien`; se elige del inventario de la propiedad (RF-42). FK `ON DELETE RESTRICT`: un bien con incidencias no se borra, se marca como retirado (D-8) |
| responsable, monto_danio, factura_ruta | no | se completan después (RF-43); monto ≥ 0 |
| estado | sí | `activa`, `anulada` (RF-44, RF-47) |
| motivo_anulacion, anulada_por, anulada_en | condicional | obligatorios si `anulada` (RF-47) |

La incidencia muestra los datos actuales del bien; no guarda una copia (D-8, D-16).

**periodo** (ER: CIERRE_MENSUAL) · período mensual por propiedad

| Atributo | Obl. | Nota |
|---|---|---|
| propiedad_id | sí | |
| mes | sí | primer día del mes; único con `propiedad_id` |
| cerrado_en, cerrado_por | no | NULL = abierto (RF-56) |
| ingresos_brutos, egresos_operativos, comisiones, utilidad_neta | no | se guardan **al cerrar** (RF-56); mientras está abierto se calculan |

El período se crea al registrar el primer movimiento o liquidación de ese mes (un mes sin fila se considera abierto).

**movimiento** (ER: MOV_FINANCIERO)

| Atributo | Obl. | Nota |
|---|---|---|
| propiedad_id | sí | FK |
| periodo_id | sí | período de la propiedad y del mes de `fecha` (RF-49) |
| titularidad_id | sí | |
| tipo | sí | `ingreso`, `egreso`. Todo egreso es operativo (decisión D-5) |
| es_cobro_alquiler | sí | solo puede ser verdadero en ingresos (RF-48) |
| contrato_id | condicional | obligatorio si y solo si `es_cobro_alquiler`; FK compuesta `(contrato_id, propiedad_id)` para que el contrato sea de la misma propiedad. El contrato no puede ser de anticresis y su inicio debe ser ≤ fecha del cobro, aunque ya haya terminado (D-11) |
| fecha | sí | fecha del cobro o pago; no anterior a la fecha efectiva de la titularidad vigente (decisión D-1) |
| concepto | sí | |
| monto | sí | > 0 (RF-48) |
| comprobante_ruta | no | PDF opcional (RF-48) |

**liquidacion_comision** (ER: COMISIONES; SQL: `finanzas_liquidacion`)

| Atributo | Obl. | Nota |
|---|---|---|
| contrato_id | sí | contrato con administrador externo (RF-53) |
| periodo_id | sí | período de la propiedad del contrato y del mes liquidado |
| base | sí | suma de cobros de alquiler del contrato en el mes (RF-54) |
| porcentaje | sí | porcentaje aplicado (copia del pactado) |
| comision | sí | base × porcentaje / 100 |
| estado | sí | `vigente`, `pendiente_recalculo` (RF-55) |
| calculada_por, calculada_en | sí | se actualizan en cada recálculo |

Única por `(contrato_id, periodo_id)` (RF-55). «Pendiente de liquidar» no se guarda: es un contrato con administrador externo que tiene cobros en el mes y aún no tiene liquidación. Si el contrato no tuvo cobros en el mes, no hay liquidación, la comisión es cero y no bloquea el cierre (decisión D-4). Si se eliminan todos los cobros de un mes ya liquidado, la liquidación queda pendiente de recálculo y al recalcular se elimina.

### 2.2 Entidad descartada: `bien_entregado` (decisión D-16)

Se propuso una copia de los bienes por versión de contrato, pero se descartó para simplificar. Los bienes viven solo en el inventario de la propiedad y se editan. Cada versión guarda solo si hubo entrega y si el inventario estaba pendiente; el detalle de lo entregado es el que consta en el PDF notarizado de la versión. Se pierde la posibilidad de consultar en el sistema qué bienes y cantidades se entregaron en una versión después de editar el inventario. Los RF-29, RF-36 a RF-40, RF-42, RF-45 y RF-46 se reescribieron en ese sentido.

### 2.3 Entidades nuevas acordadas: `inquilino` y `administrador_externo` (decisión D-9)

Retoman las entidades INQUILINOS y ADMIN_EXTER del ER anterior. En el incremento 1 las dos tienen la misma estructura, pero quedan separadas porque en el incremento 2 cada una tendrá datos y relaciones propias (por ejemplo, datos de contacto del inquilino, o informes y comisiones del administrador externo).

| Atributo (ambas tablas) | Obl. | Nota |
|---|---|---|
| nombre | sí | como lo escribió el usuario |
| nombre_normalizado | sí | minúsculas, sin tildes y sin espacios repetidos; `UNIQUE`. Lo calcula un trigger (la función `unaccent` no se puede usar en una columna generada) |

- Ninguna tiene cuenta de acceso (RF-32).
- Flujo (RF-32): el usuario elige el tipo, escribe el nombre y el sistema sugiere los registros existentes de la tabla de ese tipo. Si elige uno, se reutiliza. Si el nombre normalizado no coincide, se crea en la misma transacción del contrato. «Juan  Pérez» y «juan perez» se toman como la misma persona.
- En el contrato: `CHECK ((tipo_contraparte = 'inquilino' AND inquilino_id IS NOT NULL AND administrador_externo_id IS NULL) OR (tipo_contraparte = 'administrador_externo' AND administrador_externo_id IS NOT NULL AND inquilino_id IS NULL))`. El porcentaje de comisión (20, 25 o 30 %) es obligatorio en renta temporal y no existe en las demás modalidades: `CHECK ((modalidad = 'renta_temporal' AND porcentaje_comision IS NOT NULL AND porcentaje_comision IN (20, 25, 30)) OR (modalidad <> 'renta_temporal' AND porcentaje_comision IS NULL))`, agregado como `NOT VALID`.
- En el contrato: `CHECK ((modalidad IN ('renta_fija', 'anticresis') AND tipo_contraparte = 'inquilino') OR (modalidad = 'renta_temporal' AND tipo_contraparte = 'administrador_externo'))`. Se agregó como `NOT VALID` para no romper bases con contratos anteriores; la migración los lista y valida la regla cuando no queda ninguno.
- Si la misma persona es inquilino en un contrato y administrador externo en otro, queda un registro en cada tabla.
- **Límite conocido:** dos personas distintas con el mismo nombre se tratarían como una. Si eso llega a ser un problema, se agrega cédula o RUC en el incremento 2.
- **RF que las justifica:** RF-32 (seleccionar o registrar la contraparte) y RF-53 (identificar al administrador externo). Un texto libre en cada contrato no permite reconocer a la misma contraparte en varios contratos.

### 2.4 Cómo se identifica la titularidad de cada registro histórico

`contrato`, `version_contrato`, `incidencia` y `movimiento` guardan `titularidad_id` = titularidad vigente en el momento de registrarlos. Con eso:

- se consulta el historial por titular sin depender de comparar fechas (RF-17);
- la regla RF-18 queda en una sola condición: el titular vigente solo modifica registros cuya `titularidad_id` es la vigente;
- un contrato firmado con el titular anterior sigue siendo de esa titularidad, pero sus nuevas versiones, cobros e incidencias registrados después del cambio pertenecen a la nueva.

El inventario actual y sus bienes **no** llevan titularidad: siguen con la propiedad y el nuevo titular los puede editar (RF-17).

**Quién ve y quién edita cada registro (decisión D-2):**

| Usuario | Ve | Edita |
|---|---|---|
| Administrador | todo el historial de todas las propiedades | solo registros de la titularidad vigente (RF-18 aplica a todos) |
| Contador | movimientos, liquidaciones y cierres de todas las propiedades | nada |
| Titular vigente | todo el historial de su propiedad, incluido el de titulares anteriores, en solo lectura | solo registros cuyo `titularidad_id` es su titularidad vigente |
| Titular anterior | nada de esa propiedad desde el cambio | nada |

No requiere tablas nuevas: la aplicación filtra por la titularidad vigente de la propiedad y compara `titularidad_id` antes de editar o eliminar.

### 2.5 Entidades que no se llevan al incremento 1

| Entidad | Origen | Propuesta | Motivo |
|---|---|---|---|
| configuracioncomision | SQL | Eliminar; pasa a `contrato.porcentaje_comision` | RF-53 fija el porcentaje por contrato, no por propiedad |
| historialestado | SQL | Eliminar; quedan `propiedad.estado`, `fecha_baja`, `baja_por` | Ningún RF pide historial de estados; la baja (RF-13) se cubre con esos campos |
| informeexterno, reservaexterna | SQL / ER (INFORMES) | Dejar para otro incremento | Ningún RF del 01 al 56 los menciona |
| CATEGORIAS / CLASIFICA | ER | No crear; la modalidad es atributo del contrato | RF-32 guarda la modalidad en el contrato; la modalidad «actual» de la propiedad es la del contrato vigente (RF-05) |
| atributo_bien (alternativa) | — | No crear salvo que prefieras tabla | Los atributos se guardan como `jsonb` en `bien`. Una tabla `atributo_bien (bien_id, nombre, valor)` normaliza mejor, pero agrega una tabla más |

---

## 3. Relaciones

| Relación | Cardinalidad | Regla |
|---|---|---|
| usuario (propietario) – titularidad – propiedad | 1 propiedad : N titularidades; exactamente 1 vigente si la propiedad está activa | RF-06, RF-07, RF-15 |
| propiedad – inventario | 1 : 1 | RF-20 |
| inventario – zona | 1 : N | RF-22 |
| inventario – bien | 1 : N | RF-23 |
| zona – bien | 0..1 : N (bien sin zona permitido) | RF-24, RF-27 |
| propiedad – contrato | 1 : N, sin vigencias superpuestas | RF-33 |
| inquilino – contrato | 0..1 : N | RF-32 |
| administrador_externo – contrato | 0..1 : N (cada contrato tiene exactamente una de las dos) | RF-32, RF-53 |
| contrato – version_contrato | 1 : N (≥ 1) | RF-34, RF-40 |
| propiedad – incidencia | 1 : N | RF-41 |
| bien – incidencia | 0..1 : N | RF-42 |
| version_contrato – incidencia | 0..1 : N | RF-42 |
| propiedad – periodo | 1 : N (uno por mes) | RF-49, RF-56 |
| periodo – movimiento | 1 : N | RF-49 |
| contrato – movimiento (cobro de alquiler) | 0..1 : N | RF-48 |
| contrato – liquidacion_comision – periodo | una por contrato y mes | RF-55 |
| titularidad – contrato / versión / incidencia / movimiento | 1 : N | RF-17, RF-18 |

---

## 4. Tablas que respaldan cada bloque de RF

| Bloque | RF | Tablas |
|---|---|---|
| Registro y consulta de propiedades | RF-01 a RF-10 | propiedad, titularidad, inventario (creado vacío), usuario |
| Edición y baja | RF-11 a RF-13 | propiedad (+ consultas a contrato, movimiento, incidencia, titularidad, zona, bien) |
| Cambio de titularidad | RF-14 a RF-18, RF-30 | titularidad; `titularidad_id` en contrato, version_contrato, incidencia, movimiento |
| Inventario | RF-19 a RF-29 | inventario, zona, bien |
| Contratos y entrega de bienes | RF-31 a RF-40 | inquilino, administrador_externo, contrato, version_contrato |
| Incidencias | RF-41 a RF-47 | incidencia, bien, version_contrato |
| Ingresos y egresos | RF-48 a RF-52 | movimiento, periodo |
| Comisiones y cierre | RF-53 a RF-56 | contrato (porcentaje), liquidacion_comision, movimiento, periodo |

---

## 5. Reglas de integridad: dónde garantizarlas

### En PostgreSQL

| Regla | Mecanismo | RF |
|---|---|---|
| Código de propiedad por tipo, único e inmutable; tipo inmutable | una secuencia por tipo; trigger `BEFORE INSERT` que arma el código y trigger que impide cambiar `codigo` o `tipo`; `UNIQUE` | RF-05, RF-11 (D-17) |
| Identificador de unidad obligatorio si es unidad | `CHECK (NOT es_unidad OR identificador_unidad IS NOT NULL)` | RF-02 |
| Superficie > 0, cantidad > 0, montos > 0 o ≥ 0 | `CHECK` | RF-04, RF-23, RF-48 |
| Un solo titular vigente y sin solapes | índice único parcial `(propiedad_id) WHERE fin IS NULL` + `EXCLUDE USING gist (propiedad_id WITH =, tstzrange(inicio, fin) WITH &&)` (extensión `btree_gist`) | RF-15 |
| Un inventario por propiedad | `UNIQUE (propiedad_id)` | RF-20 |
| Zona del mismo inventario que el bien; borrar zona deja el bien sin zona | FK compuesta con `ON DELETE SET NULL (zona_id)` | RF-27 |
| Contrato: fin ≥ inicio; campos de anticresis; porcentaje solo con administrador externo y en {20, 25, 30} | `CHECK` | RF-33, RF-53 |
| Inquilinos y administradores externos sin duplicados; contrato con exactamente una contraparte coherente con su tipo | `UNIQUE (nombre_normalizado)` en cada tabla + trigger de normalización + `CHECK` en contrato | RF-32 (D-9) |
| Un bien con incidencias no se borra físicamente | FK `ON DELETE RESTRICT`; la aplicación lo marca como retirado | RF-28, RF-29 (D-8) |
| Contratos de una propiedad sin superposición | `EXCLUDE USING gist (propiedad_id WITH =, daterange(fecha_inicio, fecha_fin, '[]') WITH &&)` | RF-33 |
| Versión: número y fecha efectiva únicos por contrato | `UNIQUE` | RF-40 |
| Incidencia: coherencia entre `afecta` y el bien; datos de anulación completos | `CHECK` | RF-41, RF-47 |
| Versión contractual de la incidencia = la vigente en la fecha de ocurrencia; bien de la misma propiedad | trigger (también al editar la fecha) | RF-42, RF-46 |
| Cobro de alquiler ⇔ contrato, solo en ingresos, y contrato de la misma propiedad | `CHECK` + FK compuesta | RF-48 |
| Fecha del movimiento no anterior a la fecha efectiva de la titularidad vigente | trigger al insertar o cambiar la fecha | RF-18, RF-48 (D-1) |
| Cobro de alquiler: contrato no de anticresis e iniciado a la fecha del cobro | trigger en `movimiento` | RF-48 (D-11) |
| Cambio de porcentaje marca pendientes de recálculo las liquidaciones del contrato en períodos abiertos | trigger en `contrato` | RF-53, RF-55 (D-12) |
| Anticresis: `fecha_fin = fecha_inicio + plazo_meses` | `CHECK` | RF-33 (D-13) |
| Período cerrado no se reabre | trigger `finanzas_proteger_cierre` (se conserva) | RF-56 (D-14) |
| Terminar contrato: fecha de fin = día de terminación, no anterior al inicio | `CHECK (fecha_fin >= fecha_inicio)`; la aplicación fija la fecha | RF-13 (D-3) |
| Movimiento en el período de su mes y propiedad | trigger que asigna o valida `periodo_id` | RF-49 |
| Nada cambia en un período cerrado (movimientos y liquidaciones, incluido mover un movimiento entre meses) | se conservan los triggers `finanzas_proteger_registro_mensual` y `finanzas_proteger_cierre` | RF-49, RF-51, RF-52, RF-56 |
| Una liquidación por contrato y mes | `UNIQUE (contrato_id, periodo_id)` | RF-55 |
| Registrar, corregir o borrar un cobro marca la liquidación afectada como pendiente de recálculo (mes y contrato anterior y nuevo) | trigger en `movimiento` | RF-55 |
| No cerrar con comisiones pendientes de liquidar o recalcular | trigger al fijar `cerrado_en` | RF-56 |

### En la aplicación

- Permisos por rol y por titularidad vigente (RF-09, RF-11, RF-14, RF-19, RF-50) y la regla RF-18 comparando `titularidad_id`. Se podría reforzar con un trigger, pero depende del usuario conectado, que la base no conoce si la aplicación usa un solo usuario de conexión.
- Operaciones atómicas en una transacción: alta de propiedad + titularidad + inventario (RF-06, RF-07); cambio de titularidad (RF-15); contrato + versión 1 + copia de bienes (RF-37).
- Transiciones de estado del inventario (RF-21, RF-23, RF-28, RF-29). Opcional en la base: trigger diferido que verifique que `con_bienes` tiene bienes y los otros dos no.
- Condiciones de eliminación de propiedad (RF-12) y de baja sin contrato vigente (RF-13).
- Validar el PDF (RF-34, RF-43, RF-48), sugerencias de zonas (RF-22), año de adquisición no futuro (RF-03), fecha de incidencia no futura (RF-41).
- Cálculos de presentación: valor total del bien e inventario (RF-24), resumen mensual y utilidad provisional (RF-50).

---

## 6. Decisiones tomadas (16/12/2026)

| # | Pregunta | Decisión | Efecto en el modelo |
|---|---|---|---|
| D-1 | ¿Se registran movimientos con fecha anterior al cambio de titular? (RF-17, RF-18, RF-48) | No. Ningún usuario registra ni corrige un movimiento con fecha anterior a la fecha efectiva de la titularidad vigente | Trigger en `movimiento`. Como el cambio es inmediato, un movimiento del mismo día del cambio pertenece al titular nuevo |
| D-2 | ¿Quién ve el historial de titulares anteriores? (RF-13, RF-17, RF-50) | Confirmada: el titular vigente ve todo el historial de su propiedad en solo lectura; el titular anterior deja de verla; RF-18 se aplica también al Administrador | Sin tablas nuevas; se resuelve con `titularidad_id` (ver 2.4) |
| D-3 | Contrato sin fecha de fin (RF-13, RF-33) | Al terminar el contrato, su fecha de fin es el día actual. RF-13 sigue impidiendo la baja con contrato vigente; primero se termina el contrato y luego se da de baja la propiedad | `contrato.terminado_en`, `terminado_por`; la aplicación fija `fecha_fin = hoy` |
| D-4 | Mes sin cobros de un contrato con administrador externo (RF-54, RF-56) | Si no hay cobros no se liquida; la comisión es cero y no impide el cierre | Ninguna columna nueva; regla en el trigger de cierre |
| D-5 | Egresos no operativos (RF-48, RF-50) | Confirmada: todos los egresos son operativos (reparaciones, mantenimiento, servicios, impuestos, etc.) y se restan en la utilidad | Se quita la clasificación de egresos; queda `es_cobro_alquiler` para ingresos |
| D-6 | Entrega parcial (RF-36, RF-40) | Confirmada: se entregan todos los bienes del inventario o ninguno. Si falta algo, se corrige antes el inventario | Ninguna columna nueva |
| D-7 | Renovación (RF-33, RF-40) | Confirmada: la nueva versión puede fijar otra fecha de fin; se revalida la superposición. El porcentaje de comisión no cambia con la renovación | `version_contrato.fecha_fin`; `contrato.fecha_fin` guarda la vigente |
| D-8 | Daño a un bien no entregado que luego se retira (RF-29, RF-41) | Confirmada: no se copia el bien en la incidencia; un bien con incidencias no se borra, al retirarlo se marca como retirado y sale del inventario actual | `bien.retirado_en`, `retirado_por`; FK `ON DELETE RESTRICT` desde incidencia |
| D-10 | Estado de conservación (RF-23) | Confirmada: lista fija Nuevo, Bueno, Regular, Malo | enum en `bien` |
| D-11 | Cobros fuera de vigencia y anticresis (RF-48) | Confirmada: se aceptan pagos atrasados de contratos terminados si la fecha del cobro es ≥ inicio; no hay cobros de alquiler en anticresis | trigger en `movimiento` |
| D-12 | Cambio de porcentaje (RF-53, RF-55) | Confirmada: las liquidaciones del contrato en meses abiertos quedan pendientes de recálculo; las cerradas no cambian | trigger en `contrato` |
| D-13 | Anticresis, plazo y fecha de fin (RF-33) | Confirmada: el sistema calcula la fecha de fin desde el plazo y la muestra de solo lectura | `CHECK` en `contrato` |
| D-14 | Reapertura y orden de cierres (RF-56) | Confirmada: no se reabre; los meses se pueden cerrar en cualquier orden | se conserva el trigger actual |
| D-15 | «Sin bienes» y eliminación (RF-12) | Confirmada: marcar «Sin bienes» no impide eliminar la propiedad | regla de aplicación |
| D-16 | Copia de bienes por versión (RF-36 a RF-40, RF-42) | Confirmada: no se guarda copia; el inventario solo está enlazado a la propiedad y el PDF de cada versión es el respaldo de lo entregado | se elimina `bien_entregado`; incidencia apunta a `bien` y a `version_contrato` |
| D-17 | Código legible por tipo (RF-05, RF-11) | Confirmada: CAS/DEP/LOC + correlativo por tipo; los números de propiedades eliminadas no se reutilizan. El tipo queda fijo después del alta | secuencias por tipo y triggers en `propiedad` |
| D-9 | Contraparte (RF-32) | Confirmada: se selecciona una existente o se escribe un nombre nuevo, que se registra si no coincide. Inquilinos y administradores externos en tablas separadas, pensando en el incremento 2 | Nuevas tablas `inquilino` y `administrador_externo` (2.3) |

## 7. Cambios aplicados al docx de requisitos (16/12/2026)

Se aplicaron en `referencias/RF de gestión inmobiliaria.docx`, conservando el formato. Copia del original: `referencias/RF de gestión inmobiliaria (original antes de revisión 2026-12-16).docx`.

| RF | Cambio | Decisión |
|---|---|---|
| RF-05 | Código con prefijo por tipo (CAS, DEP, LOC) y correlativo por tipo | D-17 |
| RF-11 | El tipo deja de ser editable; si se registró mal, se elimina (RF-12) y se registra de nuevo | D-17 |
| RF-12 | Marcar «Sin bienes» no impide eliminar la propiedad | D-15 |
| RF-18 | La protección aplica a cualquier usuario, incluido el Administrador; el titular vigente consulta en solo lectura y el anterior pierde acceso | D-2 |
| RF-23 | Estado de conservación: Nuevo, Bueno, Regular o Malo | D-10 |
| RF-28 | Un bien con incidencias se marca como retirado en lugar de borrarse | D-8 |
| RF-29 | Última oración reemplazada por la regla de bienes retirados | D-8, D-16 |
| RF-32 | Seleccionar la contraparte o escribir un nombre nuevo, que se registra si no coincide | D-9 |
| RF-33 | En anticresis, la fecha de fin se calcula a partir del plazo | D-13 |
| RF-36 | Solo se registra si hubo entrega y si el inventario estaba pendiente; el detalle consta en el PDF | D-6, D-16 |
| RF-37 | «referencia al listado revisado» → «indicación de entrega» | D-16 |
| RF-38 | Reemplazado: los bienes solo están en el inventario; no hay copia por versión | D-16 |
| RF-39 | La consulta de versiones muestra PDF, indicación de entrega y si el inventario estaba pendiente | D-16 |
| RF-40 | La renovación puede fijar nueva fecha de fin; opciones de entrega simplificadas; no cambia el porcentaje | D-7, D-16 |
| RF-57 (nuevo, tras RF-40) | Terminar un contrato: fecha de fin = día de la confirmación | D-3 |
| RF-42 | El bien se elige del inventario; la incidencia se vincula a la versión vigente en su fecha | D-16 |
| RF-45 | Se consulta la versión asociada y su PDF | D-16 |
| RF-46 | Al cambiar la fecha se actualiza la versión asociada | D-16 |
| RF-48 | Reglas del cobro de alquiler; todos los egresos son operativos; fecha no anterior a la titularidad vigente | D-1, D-5, D-11 |
| RF-50 | El Propietario ve también los movimientos de titularidades anteriores, en solo lectura | D-2 |
| RF-51 | La fecha corregida tampoco puede ser anterior a la titularidad vigente | D-1 |
| RF-54 | Sin cobros en el mes no hay liquidación | D-4 |
| RF-55 | Cambiar el porcentaje deja pendientes de recálculo las liquidaciones abiertas | D-12 |
| RF-56 | Un período cerrado no se reabre; los meses se cierran en cualquier orden | D-14 |

En RF-50 se mantuvo el término «egresos operativos», porque RF-48 ahora dice que todos los egresos son operativos.

## 8. Preguntas abiertas

Ninguna. Primera revisión cerrada el 16/12/2026. Siguiente paso: conversar el modelo antes de crear las tablas.
