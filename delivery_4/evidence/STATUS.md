# Delivery 4 — estado de cierre

## Hecho

- Se completaron el resumen ejecutivo, descripción del prototipo, escenarios A/B/C,
  arquitectura cloud revisada, análisis cuantitativo, costos, lecciones y conclusiones.
- Se actualizaron el resumen ejecutivo y la evidencia de carga para explicitar la desviación
  Learner Lab/Floci, la procedencia informada de la aprobación y los límites de saturación.
- Se remaquetó el flujo de comunicación de la sección 05b y se ajustó la columna de fuentes
  cuantitativas; el contenido técnico del flujo no cambió.
- SLA acordado para el informe: 99.999% principal (WL-05, D1 p. 25) y 99.99% como
  sensibilidad (NFR-06, D1 p. 24).
- Las mediciones Floci están identificadas como locales. El fallback de fraud-scoring
  se describe como fallback, no como scoring exitoso.
- La evidencia B explica por qué el p95 de línea base reportado es 9,495 ms: tres probes
  iniciados después del evento de terminación de Lambda se clasificaron como baseline por
  la frontera que registra el script tras `docker kill`. La ventana de línea base está
  contaminada; no se presenta como medición saludable.
- Aritmética B revisada contra `probe.csv` y la función `p95` de `scenario_b.sh`: baseline =
  24 probes; 3 probes tardíos (10,643 ms: HTTP 000/10,002 ms; 11,149 ms: HTTP 000/10,003 ms;
  11,654 ms: HTTP 503/9,495 ms). El script selecciona `sorted(xs)[int(0.95*n)-1]`:
  n=24 da 9,495 ms; excluyendo esos tres, n=21 y el p95 da 40 ms. La contaminación explica
  numéricamente el valor publicado.
- Métodos de percentil distintos: la función B selecciona el rango 22 para n=24 y reporta
  9,495 ms; `prototype/client/loadtest.py` usa nearest-rank (`ceil(0.95*n)-1`), que sobre
  los mismos 24 valores selecciona el rango 23 y da 10,002 ms. La nota añadida a la sección
  B conserva ambas cifras y advierte que no son directamente comparables.
- Auditoría de costos D3: README §8 incluye los totales y enlaces a ambos estimados del AWS
  Pricing Calculator; el PDF D3 contiene Tablas 51--52 de supuestos de recursos, Tabla 61
  con costos por categoría y Figuras 10--11 con capturas parciales. No se encontró exportación
  independiente ni desglose verificable por recurso; los enlaces no exponen el detalle en la
  lectura disponible.
- Se generó `figures/load-latency.png` con matplotlib a partir de CSV existentes de
  Delivery 4. La gráfica presenta percentiles locales; no es una medición AWS.
- El equipo informó que el profesor aprobó el uso de Floci. No hay documento de evidencia en el repositorio. Si más adelante se aporta una constancia, se archivará en `delivery_4/evidence/` y se actualizará esta línea.
- No se encontró una plantilla TeX de D3 en el historial consultado; se conserva el estilo
  provisional de D4.
- La suite P4 del cliente pasó en esta sesión: 7 pruebas, `OK`.
- `terraform init` y `terraform validate` pasaron con `TF_VAR_use_emulator=false` y sin
  credenciales AWS; la salida está en `evidence/terraform-validate.txt`. No se ejecutó
  `terraform plan`.
- No se editó `prototype/README.md`.
- No se hicieron operaciones Git de escritura.

## Saturación local autorizada — parcial, no certificada

Evidencia guardada en `saturation-20261202-1929/`, incluidos CSV, logs, Docker stats y
salidas de `make status`.

| Nivel | Resultado capturado | Estado |
|---|---|---|
| Calentamiento 20 req/s | 4/20 éxito, 16 fallos; p95 30,017 ms | Fallido; no fue un calentamiento válido |
| 20 req/s, Run 1 | 200/200 HTTP 201; p95 12,047 ms | Medido localmente |
| 20 req/s, Run 2 | 200/200 HTTP 201; p95 10,621 ms | Medido localmente |
| 20 req/s, Run 3 | 200/200 HTTP 201; p95 9,882 ms | Medido localmente |
| Calentamiento 40 req/s | 40/40 éxito; p50 21,115 ms | Sin estabilidad; no demuestra régimen caliente |
| 40 req/s, Run 1 | 235/400 éxito; 41.25% fallo; p95 30,048 ms | Degradación local |
| 40 req/s, Run 2 | 7/400 éxito; 98.25% fallo; p95 238,562 ms | Degradación local; sólo dos corridas de tres |
| 40 req/s, Run 3 | No ejecutado | Bloqueado al detenerse los servicios |
| 80 req/s | No ejecutado | Bloqueado al detenerse los servicios |

Estos resultados muestran degradación del prototipo local durante la secuencia, pero el
protocolo no completó calentamientos estables y tres repeticiones por nivel. No se afirma
un umbral reproducible de saturación, capacidad máxima de laptop ni capacidad AWS.

Durante esa ventana, `t5-floci`, `t5-postgres` y `t5-webhook-receiver` terminaron con
código 137; Docker reportó `OOMKilled=false`. Los eventos muestran solicitudes de parada,
pero no se determinó quién o qué inició la parada ni su causa. No reiniciar los servicios
sin autorización del usuario.

Se eliminaron 214 contenedores efímeros detenidos de invocaciones `floci-aws-t5-*`.
Se conservaron los tres contenedores base del prototipo (detenidos) y cinco contenedores
ajenos (`lab-*`, `costos-*`), que no se eliminaron por estar fuera del proyecto.

## Pendiente / bloqueado

- La revisión final de formato queda registrada al final de este archivo. Persisten cinco
  avisos `Underfull \hbox`; no hay desbordamientos `Overfull` ni figuras demasiado grandes.
- `make test-infra` está bloqueado hasta que el usuario autorice recuperar/iniciar Floci,
  PostgreSQL y el receptor de webhooks. El último inventario encontró los tres detenidos.
- La ejecución en esta sesión falló en el primer request a Floci: `ConnectionRefusedError:
  [Errno 111] Connection refused`, propagado como
  `urllib.error.URLError: <urlopen error [Errno 111] Connection refused>`; `make` terminó
  con `Error 1`. No se reiniciaron servicios.
- Los archivos no rastreados `saturation-20261202-2038/` y `saturation-restored-floci/`
  no se usan como resultados medidos: el primer conjunto registra HTTP 404 en las corridas
  inspeccionadas y `QueueDoesNotExist`; el segundo solo tiene un calentamiento de una
  petición, dos corridas completas y un log vacío para la tercera. No se pudo establecer
  la invocación/origen de esos archivos.
- `setup-floci-20261202-2038.txt`, también no rastreado, registra contenedores base en
  estado `Running` y `Terraform (use_emulator=true)`. No se ejecutó ese setup en esta
  sesión ni se verificó el estado actual de Docker.
- No hay captura de consola en `evidence/screenshots/`; el informe incluye un marcador
  visual opcional que no rompe la compilación si falta el archivo.
- No hay exportación detallada del Pricing Calculator. Multi-AZ Aurora, RDS Proxy y N$-$1
  aparecen como decisiones del diseño D3, pero no se pueden aislar como partidas de costo
  desde el agregado por categoría; en particular, el importe del Proxy no queda identificado
  en los artefactos consultados. Los deltas de ARC, game days y Provisioned Concurrency no
  están cuantificados. P1 debe aportar exportación completa de los dos estimados y sus
  supuestos; para los deltas, configuración/región de ARC, acciones/duración/frecuencia de
  los game days y memoria/concurrencia/horas/perfil de uso de Lambda Provisioned Concurrency.
- Producción AWS: quedan por validar p95, RTO/RPO, failover por AZ, recuperación de
  servicios regionales y los cambios de resiliencia mediante un despliegue y game days.
- Section 12 — **P1 owner validation pending** for all three neutral evidence-based lessons:
  (1) host-side `TABLE_WEBHOOK_DELIVERIES` prerequisite and generated environment contract;
  (2) Scenario B's local simulation boundary versus an AWS AZ failure; (3) D3 N$-$1 sizing
  versus incomplete local stepped-load evidence.
- Section 12 — **P2 owner validation pending** for all three neutral evidence-based lessons:
  (1) same-key retry/idempotency interpretation in Scenario A; (2) fraud-scoring timeout and
  `allow` fallback versus warmed successful scoring; (3) user-facing HTTP 503 behavior during
  the local database outage. The risk policy remains a product decision; see
  `issue-draft-p2-fraud-fail-open.md`. No P2 source code was changed.
- Section 12 — **P3 owner validation pending** for all three neutral evidence-based lessons:
  (1) outbox recovery after the local outage; (2) ledger deduplication by `event_id`; and
  (3) queue/DLQ results for the single recorded outage duration. None establishes AWS behavior.
- AWS behavior not covered by the prototype: Scenario B Table 1 — ALB/ARC convergence, actual
  Aurora failover, RDS Proxy reconnection, DynamoDB, SQS/MSK, ElastiCache, zonal networking,
  and CloudHSM/KMS recovery. Table 2 — Aurora AWS RPO/quorum, DynamoDB, SQS, MSK replication/
  acknowledgments, and cache-loss tolerance. Each cell states: "Not covered by the prototype;
  to be validated with AWS Fault Injection Service / a Learner Lab deployment."
- Scenario C does not validate Aurora's AWS RPO/quorum or RDS Proxy reconnection; both remain
  production-validation items, despite the local PostgreSQL recovery and queue-drain evidence.
- P1 debe revisar las secciones 9 y 11, confirmar que los supuestos de D3 siguen siendo los
  acordados y facilitar los datos de costos desglosados indicados arriba. No se concluye que
  las opciones adicionales sean costo-efectivas mientras falten esos importes.

## Plantilla y artefactos

- No hay `.gitignore` en la raíz ni en `delivery_4/report/`; no se editó ninguno.
- Los PDF de los bloques compilados se generaron fuera del repositorio:
  `/tmp/d4-block-a/group5_delivery4.pdf`, `/tmp/d4-block-b/group5_delivery4.pdf` y
  `/tmp/d4-block-c/group5_delivery4.pdf`, `/tmp/d4-block-d-final-check/group5_delivery4.pdf`.
- Los borradores P1/P2/P3 de lecciones quedan únicamente en este STATUS, pendientes de
  validación de sus respectivos dueños.

## Compilación del bloque (a)

Comando: `cd delivery_4/report && latexmk -pdf -interaction=nonstopmode -halt-on-error
-file-line-error -jobname=group5_delivery4 -outdir=/tmp/d4-block-a main.tex`

- Resultado del bloque (a): PDF de 26 páginas en `/tmp/d4-block-a/group5_delivery4.pdf`.
- Errores LaTeX: 0. Referencias sin resolver: 0.
- Warnings del log de este bloque: 19 `Overfull \hbox`, 121 `Underfull \hbox`, 2 warnings de
  fuentes (`OMS/cmtt/m/n` no disponible y sustitución de formas). La compilación terminó
  correctamente, pero se recomienda revisar visualmente los desbordamientos tipográficos.

## Compilación del bloque (b)

Comando: `cd delivery_4/report && latexmk -pdf -interaction=nonstopmode -halt-on-error
-file-line-error -jobname=group5_delivery4 -outdir=/tmp/d4-block-b main.tex`

- Resultado del bloque (b): PDF de 27 páginas en `/tmp/d4-block-b/group5_delivery4.pdf`.
- Errores LaTeX: 0. Referencias sin resolver: 0. Floats demasiado grandes: 0.
- Warnings del log: 23 `Overfull \hbox`, 186 `Underfull \hbox` y 2 warnings de fuentes
  (`OMS/cmtt/m/n` no disponible y sustitución de formas). La compilación terminó correctamente;
  la corrección tipográfica está pendiente para el bloque de formato.

## Compilación del bloque (c)

Comando: `cd delivery_4/report && latexmk -pdf -interaction=nonstopmode -halt-on-error
-file-line-error -jobname=group5_delivery4 -outdir=/tmp/d4-block-c main.tex`

- Resultado del bloque (c): PDF de 27 páginas en `/tmp/d4-block-c/group5_delivery4.pdf`.
- Errores LaTeX: 0. Referencias sin resolver: 0. Floats demasiado grandes: 0.
- Warnings del log: 23 `Overfull \hbox`, 199 `Underfull \hbox` y 2 warnings de fuentes
  (`OMS/cmtt/m/n` no disponible y sustitución de formas). La compilación terminó correctamente;
  la corrección tipográfica sigue pendiente para el bloque de formato.

## Compilación del bloque (d)

Comando: `cd delivery_4/report && latexmk -cd -pdf -interaction=nonstopmode -halt-on-error
-file-line-error -jobname=group5_delivery4 -outdir=/tmp/d4-block-d-final main.tex`

- Resultado del bloque (d): PDF de 28 páginas en
  `/tmp/d4-block-d-final-check/group5_delivery4.pdf`; latexmk ejecutó tres pasadas de pdflatex.
- Errores LaTeX: 0. Referencias sin resolver: 0. Floats demasiado grandes: 0.
- Warnings del log: 29 `Overfull \hbox`, 199 `Underfull \hbox` y 2 warnings de fuentes
  (`OMS/cmtt/m/n` no disponible y sustitución de formas). La compilación terminó correctamente;
  la revisión de desbordamientos y fuentes queda para el bloque de formato.

## Bloque (e): prototipo, evidencia y análisis cuantitativo

- Se reemplazó el diagrama ASCII de la sección 2 por una figura TikZ del flujo vertical y
  se añadió el mapeo Floci-local a servicios de producción D3. Se documentó que no habrá
  cuenta AWS/AWS Academy, que el equipo reporta aprobación del profesor y que no existe
  constancia archivada en el repositorio.
- La sección 3 distingue Run 1 y Run 2 de Scenario A, identifica los programas que generaron
  las salidas de demo y escenarios, y conserva extractos sin credenciales. Las tres capturas
  opcionales esperadas son `screenshots/floci-console.png`,
  `screenshots/payment-response.png` y `screenshots/webhook-delivery.png`; la carpeta no
  contiene esos archivos y el PDF usa recuadros alternativos.
- Gráfica local regenerada con `figures/plot_latency.py` desde los CSV de procedencia
  explícita indicados en el script. Muestra nearest-rank p95 por corrida; para niveles con
  varias corridas, el marcador es la mediana de esos p95 y las barras muestran mínimo y
  máximo. Incluye latencias de solicitudes fallidas y excluye 80 req/s (no medido) y los
  archivos con origen de invocación no verificado.
- El script se ejecutó con `/home/arlo/venv-report/bin/python` (Python 3.12.3) y
  Matplotlib 3.11.2 instalado fuera del repositorio. La primera invocación dio
  `ModuleNotFoundError: No module named 'matplotlib'`; la importación posterior con el mismo
  intérprete y la regeneración completa pasaron. No se determinó la causa de la primera
  falla; no se modificaron `prototype/client/.venv` ni `requirements.txt`.
- Se contrastaron las cifras de carga, p95, instancias y req/hora contra los CSV y las
  referencias D1/D3 revisadas; no se identificó discrepancia que requiriera alterar cifras.
  Los ADR-D4-01/02 se encuentran en la sección 5 y ADR-D4-03/04 en la sección 05b.
- La búsqueda de marcadores en el informe no halló coincidencias pendientes. Fuera del
  informe queda un marcador de valor en `delivery_4/plan/P1-bitacora.md:118`, fuera del
  alcance de edición de este bloque. La coincidencia en
  `delivery_3/diagrams/sec_defense_in_depth.svg:4` pertenece a contenido codificado del SVG,
  no a texto visible. No se editaron esos archivos.
- Compilación del bloque (e): `latexmk` terminó correctamente con tres pasadas de
  `pdflatex`; PDF de 30 páginas en `/tmp/d4-block-e/group5_delivery4.pdf`.
  Errores: 0. Referencias sin resolver: 0. Floats demasiado grandes: 0. En el log final:
  30 `Overfull \hbox`, 196 `Underfull \hbox` y 2 avisos de fuentes
  (`OMS/cmtt/m/n` no disponible y sustitución de formas). La corrección de formato queda
  para el siguiente bloque autorizado.

## Revisión final de formato

- Se corrigió el solapamiento de etiquetas en el diagrama de arquitectura cloud de la
  sección 9. El flujo asíncrono ahora aparece en una columna separada y la figura queda
  anclada para mantener juntas la ilustración y su pie. No se alteraron componentes ni
  decisiones arquitectónicas. P1 debe revisar visualmente la figura y el contenido de su
  sección.
- `showframe` se usó solo para verificar márgenes y se retiró. La búsqueda final no encontró
  `showframe` en el preámbulo ni marcadores internos en `delivery_4/report/` o `README.MD`.
- Revisión inicial de formato, log `/tmp/d4-block-e/group5_delivery4.log`: 30 `Overfull`,
  196 `Underfull`, 0 `Float too large`. Ubicaciones por archivo y línea:

| Archivo | Overfull (cantidad y líneas) | Underfull (cantidad y líneas) |
|---|---|---|
| `02-prototype-description.tex` | 1: 59--64 | 2: 55, 79 |
| `03-prototype-evidence.tex` | 6: 88--92; 93--102 (3); 163--167 (2) | 0 |
| `04b-scenario-b.tex` | 2: 42--50; 103--108 | 7: 63; 94 (2); 95; 96; 97 (2) |
| `04c-scenario-c.tex` | 8: 20--25; 26--31; 31--36 (2); 48--53; 64--69; 74--79; 80--88 | 0 |
| `05-revised-software-architecture.tex` | 0 | 2: 24 (2) |
| `05b-revised-communication.tex` | 2: 36--40; 84--90 | 6: 50--52; 52--53 (2); 55; 57 (2) |
| `06-revised-cloud-architecture.tex` | 0 | 20: 52--53 (5); 53; 54; 54--55; 55 (2); 58 (3); 58--59 (7) |
| `07-quantitative-analysis.tex` | 5: 31; 42--43; 49--50; 56--57; 63--64 | 147: 9; 13; 16; 17 (9); 18 (2); 19 (5); 21--22 (2); 23; 24 (6); 25 (2); 26 (7); 28--29 (2); 30 (2); 31 (4); 33 (6); 35--36 (2); 37; 38 (5); 39 (6); 40 (6); 41 (3); 42--43 (5); 44; 45 (3); 46 (6); 47 (5); 48 (2); 49--50 (5); 51; 52 (6); 53 (3); 54 (6); 55 (6); 56--57 (6); 58; 59 (5); 60 (2); 61; 62 (4); 63--64 (5) |
| `08-cost-breakdown.tex` | 0 | 12: 47; 47--48; 49--50; 50--51; 68; 85 (3); 88 (2); 88--89; 90 |
| `09-lessons-learned.tex` | 6: 95--2; 7--11; 27--34 (2); 43--47; 51--56 | 0 |

- Build final: `cd delivery_4/report && latexmk -g -pdf -interaction=nonstopmode
  -halt-on-error -file-line-error -jobname=group5_delivery4
  -outdir=/tmp/d4-format-release main.tex`. Se ejecutaron tres pasadas de `pdflatex`;
  PDF de 32 páginas en `/tmp/d4-format-release/group5_delivery4.pdf`, fuera del repositorio.
  Errores: 0. Referencias sin resolver: 0. `Overfull`: 0. `Underfull`: 5.
  `Float too large`: 0.
- Avisos residuales finales: `04a-scenario-a.tex`, líneas 109--114 (2 `Underfull`);
  `09-lessons-learned.tex`, líneas 27--34 (3 `Underfull`). Son avisos de ajuste de
  párrafo; no se observó contenido cortado en la revisión visual. No quedan warnings
  `LaTeX Font Warning`; el log conserva una línea informativa de sustitución para una
  variante de monoespaciada negrita.
- Se revisaron visualmente las páginas con tablas, figuras y bloques relevantes, incluidas
  las páginas 11, 14--15, 19--20, 24--32. `pdftotext -layout` no mostró marcadores
  internos ni referencias sin resolver; las rutas extensas pueden continuar en la línea
  siguiente por sus separadores, sin quedar truncadas.
- La invocación inicial de `latexmk` desde la raíz falló porque `main.tex` no existe allí.
  Se corrigió ejecutándolo desde `delivery_4/report/`; no requirió cambios adicionales.
- No se modificaron el venv del cliente ni `requirements.txt`; no se ejecutaron Docker,
  Terraform, `make` ni escenarios de caos durante este bloque.
