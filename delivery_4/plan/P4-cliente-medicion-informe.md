# P4: Cliente, medición, integración e informe

**Objetivo.** Demostrar y medir que el corte vertical funciona, convertir todo en evidencia y ensamblar el informe final. P4 es también quien coordina el repositorio y la entrega.

## Archivos que posees (solo tú los editas)
- `prototype/client/**` (`demo.py`, `scenarios.py`, `loadtest.py`, `mock_server.py`, `requirements.txt`)
- `prototype/chaos/run_all.sh`
- `prototype/tests/p4_client/**`
- `delivery_4/README.md`, `delivery_4/evidence/**`, `delivery_4/report/main.tex`
- `delivery_4/report/sections/01`, `02`, `03`, `07`, `09` y `10`
- `README.MD` raíz

## Contratos
- **Consumes:** `openapi.yaml` (el cliente se escribe solo contra esto), `internal-calls.md` (tokens y montos mágicos para forzar cada caso) y `.env.generated` (`API_BASE_URL`, que produce `setup.sh`).

## Entregables (checklist)

### Primer día (D0–D1)
- [ ] **Enviar el correo al profesor** pidiendo aprobación para usar el emulador Floci en vez del Learner Lab. Guardar la respuesta en `evidence/`.
- [ ] Copiar en `delivery_4/report/` la plantilla LaTeX de la D3 (`main.tex`, preámbulo y estilo) y dejar que compile con las secciones vacías.

### Cliente (D1–D4)
- [ ] `mock_server.py`: un servidor que cumple `openapi.yaml`, ya sea FastAPI escrito a mano o `npx @stoplight/prism-cli mock contracts/openapi.yaml`. Sirve para desarrollar todo el cliente sin la API real.
- [ ] `demo.py` (evidencia del flujo completo), que imprime con colores y marcas de tiempo:
  1. `POST` y su respuesta.
  2. `GET` del pago.
  3. La consulta de la fila en `outbox` (vía `psql`) y el mensaje consumido (logs de `ledger-worker`).
  4. El journal en el ledger.
  5. El ítem en `webhook_deliveries`.

  Así se ve "Client → API GW → servicio → BD + cola → worker" en una sola corrida.
- [ ] `scenarios.py`: aprobado, replay con la misma key (debe dar 200 con `Idempotent-Replayed`), body distinto con la misma key (409), declinado (402), `requires_review`, bloqueado por fraude, timeout del banco (`pending`) y validación (400). Cada caso con su aserción. Debe pasar contra el mock y contra el sistema real.
- [ ] `loadtest.py`: con `asyncio` + `httpx` (o `locust`), parámetros `--rps`, `--duration` y `--concurrency`. Reporta p50, p95 y p99, la tasa de error y el throughput, y escribe un CSV en `evidence/`. Reintenta 503 con la misma key si se pasa `--retry`.

### Integración (D5)
- [ ] Junto a P1: `make up && make deploy && make demo`. Abrir un issue por cada contrato roto y asignarlo a su dueño.
- [ ] `chaos/run_all.sh`: ejecuta los escenarios A, B y C de los otros dueños y guarda las salidas en `evidence/chaos-*/`.

### Medición (D6–D7)
- [ ] Ejecutar la carga en tres niveles y registrar en cada uno el p95 y la tasa de error:
  - **Normal:** RPS bajo.
  - **Pico:** el máximo que aguante la laptop.
  - **Saturación:** subir hasta que se rompa.

  Escribir la *razón de escalado*. Las cifras absolutas de un emulador local no representan AWS, así que lo que se reporta es el comportamiento relativo y el cuello de botella observado.
- [ ] Capturas: consola de Floci (`/_floci/ui`) con las colas y tablas, terminal del demo y gráfica de latencia.

### Tabla cuantitativa (`07-quantitative-analysis.tex`)

| Escenario | Req/hora | Instancias | p95 estimado | Capacidad degradada / impacto | Fuente |
|---|---|---|---|---|---|
| Normal | de D1 (WL) | de D3 §3 | D3 + medición | — | D3 / Medido |
| Pico | | | | | |
| 20× | de D3 §9 | | | | |
| A: instancia | | N−1 | | % de capacidad, peticiones fallidas en la ventana | Medido (P2) + D3 |
| B: AZ | | 2/3 | | | Doc AWS + D3 (P1) |
| C: BD | | | | escrituras con 503 durante X s, cola acumulada | Medido (P3) + D3 |

Pide los insumos de cada escenario a su dueño antes del **final del D7**.

### Informe (D7–D9)
- [ ] **01 Executive Summary:** el arco completo D1 → D4 en una página.
- [ ] **02 Prototype Description:** diagrama del corte (el de `00-overview.md` §3, en drawio), servicios AWS usados y decisiones de implementación. Pide a P1, P2 y P3 un párrafo de cada uno.
- [ ] **03 Prototype Evidence:** capturas y salidas de `demo.py` y `scenarios.py`.
- [ ] **09 Lessons Learned:** recoge 3 viñetas de cada persona (qué reveló la implementación que no se veía en el diseño y qué diseñarían distinto).
- [ ] **10 Conclusions:** ¿se sostiene la arquitectura bajo la carga y las fallas especificadas?
- [ ] Ensamblar `main.tex`, revisar consistencia (mismos nombres, cifras y ADRs en todas las secciones) y producir `group5_delivery4.pdf`.

### Cierre (D10)
- [ ] `delivery_4/README.md` (resumen y enlaces) y `README.MD` raíz (resumen completo del proyecto e instrucciones; actualizar los "(future)").
- [ ] **Prueba de reproducibilidad:** otra persona clona el repo en una máquina limpia y sigue *solo* `prototype/README.md`.
- [ ] `git tag v1.0-final && git push --tags`.
- [ ] Organizar el ensayo cruzado de defensa (ver `00-overview.md` §9).

## Cómo trabajar sin esperar a nadie
- Todo el cliente se desarrolla contra `mock_server.py`. Al integrar solo cambia `API_BASE_URL`.
- La tabla cuantitativa empieza el D1 con las cifras de la D1 y la D3, y las celdas medidas se rellenan en la fase 3.
- La plantilla LaTeX y la estructura del informe no dependen de nadie.

## Definición de hecho
- `python client/scenarios.py` pasa entero contra el sistema real.
- `loadtest.py` genera el CSV y un resumen con p95.
- El PDF compila sin warnings de referencias y tiene todas las secciones del enunciado.
- El tag `v1.0-final` existe en el commit final.

## Preguntas de defensa que debes dominar
Recorrer UC-01 de punta a punta sin mirar notas. ¿Por qué el p95 medido en local no es el p95 de producción, y cómo lo estimaron? ¿Qué demuestra cada escenario de `scenarios.py`? ¿Cuál fue el cuello de botella en la prueba de carga?
