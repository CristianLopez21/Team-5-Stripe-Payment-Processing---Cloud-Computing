# Delivery 4 — estado de cierre

## Hecho

- Se completaron el resumen ejecutivo, descripción del prototipo, escenarios A/B/C,
  arquitectura cloud revisada, análisis cuantitativo, costos, lecciones y conclusiones.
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
- Se generó `figures/load-latency.png` con matplotlib a partir de CSV existentes de
  Delivery 4. La gráfica presenta percentiles locales; no es una medición AWS.
- No se encontró una respuesta del profesor bajo `delivery_4/evidence/`.
- No se encontró una plantilla TeX de D3 en el historial consultado; se conserva el estilo
  provisional de D4.
- La suite P4 del cliente pasó en esta sesión: 7 pruebas, `OK`.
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

- Compilación final registrada abajo; quedan warnings tipográficos y desbordamientos que
  deben revisarse visualmente antes de entregar.
- `make test-infra` está bloqueado hasta que el usuario autorice recuperar/iniciar Floci,
  PostgreSQL y el receptor de webhooks. El último inventario encontró los tres detenidos.
- La ejecución en esta sesión falló en el primer request a Floci: `ConnectionRefusedError:
  [Errno 111] Connection refused`, propagado como
  `urllib.error.URLError: <urlopen error [Errno 111] Connection refused>`; `make` terminó
  con `Error 1`. No se reiniciaron servicios.
- No hay captura de consola en `evidence/screenshots/`; el informe incluye un marcador
  visual opcional que no rompe la compilación si falta el archivo.
- No hay exportación detallada del Pricing Calculator. El costo adicional de ARC, game
  days y Provisioned Concurrency queda como no cuantificado; el costo final con esos
  adicionales no se puede calcular con los datos del repositorio.
- Producción AWS: quedan por validar p95, RTO/RPO, failover por AZ, recuperación de
  servicios regionales y los cambios de resiliencia mediante un despliegue y game days.
- P1 lesson draft — **pending owner validation**: the generated host environment initially
  omitted a client-required variable; integration contracts must cover operator-facing
  environment outputs. Scenario B remains a local simulation, not AZ failover.
- P2 lesson draft — **pending owner validation**: a local fraud-scoring timeout applied the
  configured `allow` fallback; the warmed repeat did not reproduce it. P2 should confirm
  the intended fail-open decision and risk controls. No P2 code was changed; see
  `issue-draft-p2-fraud-fail-open.md`.
- P3 lesson draft — **pending owner validation**: the local database outage recovered to
  drained queues, one journal per authorized payment, and no unsent outbox rows. This does
  not establish AWS Aurora behavior or all outage durations.
- AWS behavior cells not covered: Scenario B Table 1 — ALB/ARC convergence, actual Aurora
  failover, RDS Proxy reconnection, DynamoDB, SQS/MSK, ElastiCache, zonal networking, and
  CloudHSM/KMS recovery. Table 2 — Aurora AWS RPO/quorum, DynamoDB, SQS, MSK replication/
  acknowledgments, and cache-loss tolerance. Each is labeled for AWS Fault Injection
  Service validation in the report.

## Plantilla y artefactos

- No hay `.gitignore` en la raíz ni en `delivery_4/report/`; no se editó ninguno.
- La salida compilada solicitada es `group5_delivery4.pdf`; generar fuera del repositorio
  como `/tmp/d4-latex-final/group5_delivery4.pdf`.
- Los borradores P1/P2/P3 de lecciones quedan únicamente en este STATUS, pendientes de
  validación de sus respectivos dueños.

## Compilación final

Comando: `cd delivery_4/report && latexmk -pdf -interaction=nonstopmode -halt-on-error
-file-line-error -jobname=group5_delivery4 -outdir=/tmp/d4-latex-final main.tex`

- Resultado: PDF de 26 páginas en `/tmp/d4-latex-final/group5_delivery4.pdf`.
- Errores LaTeX: 0. Referencias sin resolver: 0.
- Warnings del log final: 18 `Overfull \hbox`, 121 `Underfull \hbox`, 2 warnings de
  fuentes (`OMS/cmtt/m/n` no disponible y sustitución de formas). La compilación terminó
  correctamente, pero se recomienda revisar visualmente los desbordamientos tipográficos.
