# Catálogo de sugerencias de área telefónica

Verificado el **12 de diciembre de 2026**. El archivo [areas_sms.json](../visual-panel/web/areas_sms.json) contiene una copia local de códigos geográficos para el formulario SMS: **378 de Estados Unidos y sus territorios** y **67 DDD de Brasil**. Las sugerencias no requieren conexión a un servicio externo ni envían el número escrito a terceros.

La región indica la zona asignada al código telefónico. No identifica la ubicación actual de la persona, su operador ni la existencia de su línea. Un número con estructura válida no se rechaza sólo porque su área no figure en esta copia: el catálogo puede recibir actualizaciones después de la fecha de verificación.

## Estados Unidos

Fuente: [NANPA, NPA Reports](https://nanpa.com/reports/npa-reports), enlace **NPA Database** al [CSV oficial](https://reports.nanpa.com/public/npa_report.csv). La primera línea del archivo descargado indica `File Date,12/11/2026`, interpretado como **2026-12-11**.

De sus 800 filas se seleccionan `COUNTRY == "US"`, `USE == "G"` e `IN_SERVICE == "Y"`. Resultan **372 códigos de los 50 estados y el Distrito de Columbia**, más **6 códigos de territorios estadounidenses**: Puerto Rico (787, 939), Islas Vírgenes de EE. UU. (340), Guam (671), Islas Marianas del Norte (670) y Samoa Americana (684). Canadá y los demás países que comparten +1 quedan fuera.

`NPA_ID` se conserva como texto y `LOCATION` se expande a un nombre legible de estado o territorio. `AREA_SERVED` no está completado de forma uniforme; por eso el panel no inventa ciudades para cada código. El [diccionario oficial de campos](https://nanpa.com/sites/default/files/2024-10/AreaCodeDatabaseDefinitions.xlsx) distingue `IN_SERVICE`, que indica servicio, de `STATUS`, que describe la planificación de nuevos códigos. Un valor `Suspended` en `STATUS` no significa que el número telefónico esté suspendido y no se usa como filtro.

## Brasil

Fuente: [Anatel, CN — Áreas de Numeração](https://informacoes.anatel.gov.br/paineis/areas-tarifarias/codigos-nacionais), enlace **Dados Brutos** al [ZIP PGCN](https://www.anatel.gov.br/dadosabertos/paineis_de_dados/areastarifarias/pgcn.zip). La cabecera HTTP `Last-Modified` del archivo consultado fue `2026-12-07T11:30:03Z`.

Se lee `Codigos_Nacionais.csv` en UTF-8 con BOM. De sus **5585 filas**, se conservan las **5571** con `VIGENTE == "Sim"`. Se agrupan las unidades federativas distintas de `SG_UF` por `CN`, obteniendo 67 códigos. Las siglas se expanden a sus nombres; el orden de las regiones es estable.

Se conservan los casos que incluyen más de una unidad federativa: **42, 47 y 49** agrupan Paraná / Santa Catarina, y **61** agrupa Distrito Federal / Goiás. No se sustituye esa relación por un único estado a partir de una lista simplificada.

## Actualización

La validación del celular brasileño distingue longitud de asignación: la [Resolución Anatel 749, art. 12](https://informacoes.anatel.gov.br/legislacao/resolucoes/2022/1641-resolucao-749) contempla los inicios 7, 8 y 9 para SMP y exceptúa 700 para satélite. El formulario geográfico acepta esa estructura y excluye 700; no acredita que una línea esté asignada. La [Resolución 777, art. 22](https://informacoes.anatel.gov.br/legislacao/resolucoes/2025/2022-resolucao-777/) anuncia otra distribución con vigencia indicada para el 1 de marzo de 2027. Revisar ese cambio junto con el catálogo antes de esa fecha.

1. Descargar nuevamente los dos archivos enlazados desde sus páginas oficiales. No utilizar capturas ni catálogos comerciales como reemplazo silencioso.
2. Revisar las fechas y columnas. Aplicar exactamente los filtros indicados arriba; si cambia el esquema, detener la generación y revisar la fuente.
3. Generar `{codigo, region}` para cada código, sin duplicados, y ordenar por `codigo`. Los códigos deben tener dos dígitos en Brasil y tres en EE. UU.
4. Revisar diferencias con el catálogo anterior, especialmente códigos nuevos o retirados. Actualizar los nombres de regiones sólo si la fuente lo justifica.
5. Sustituir las listas `BR` y `US`, actualizar `_meta` con fecha de verificación, fechas informadas por las fuentes, cantidades y SHA-256 de los archivos descargados. Los hashes permiten identificar la versión exacta usada.
6. Verificar que `20` sugiera áreas estadounidenses como 201 y 202, sin incluir el 204 de Canadá, y que el DDD brasileño 61 conserve ambas unidades federativas. Ejecutar las pruebas de composición y sugerencias del formulario antes de recompilar.

El catálogo publica únicamente códigos y zonas geográficas. Los archivos originales descargados para esta revisión se mantuvieron fuera de los archivos versionados del producto.
