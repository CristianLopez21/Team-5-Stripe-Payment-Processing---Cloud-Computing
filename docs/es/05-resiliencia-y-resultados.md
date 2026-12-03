# 5. Resiliencia y resultados

> Todas las cifras **[medidas]** vienen del prototipo en Floci sobre una sola máquina. Validan
> **comportamiento** (no se pierde ni se duplica nada, el sistema se recupera solo), no capacidad
> ni latencia de AWS. Las cifras de producción salen del diseño de D3 y la documentación de AWS.

## 5.1 Qué debe conservarse siempre

Los tres escenarios comprueban los mismos invariantes financieros:

| Invariante | Cómo se mide |
|---|---|
| Ningún pago duplicado | `idempotency_key` único en `payments`; el cliente reintenta con la misma key. |
| Ningún pago atascado en `processing` | Conteo de `processing` al final de la corrida. |
| Un asiento por pago autorizado, sin duplicados | `ledger_journals` contra pagos `authorized`; `event_id` único. |
| Nada confirmado se pierde (RPO = 0) | Outbox sin filas pendientes y DLQ vacías al final. |
| Ledger cuadrado | Σ débitos − Σ créditos = 0. |

El dashboard los muestra en vivo en la pestaña **Overview**, tarjeta **Invariants**.

## 5.2 Escenario A · Falla una instancia del servicio

**Qué simula.** Una tarea de Fargate (en el prototipo, el contenedor Lambda caliente de
`payment-api`) muere con peticiones en curso.

**Cómo ejecutarlo.**

```bash
make chaos-a                               # PRE_S=10 POST_S=30 RATE=4 por defecto
PRE_S=10 POST_S=30 RATE=4 chaos/scenario_a.sh
```

O dashboard → pestaña **Run** → *Scenario A · instance failure*. El script genera carga con `tok_bank_timeout` (cada
pago tarda ~3 s, así que siempre hay pagos en vuelo), mata el contenedor con `docker kill`, el
cliente reintenta con la misma key y al final cuenta keys duplicadas y pagos en `processing`.
Salida en `delivery_4/evidence/chaos-a/<fecha>/` (`requests.csv`, `events.log`, `summary.txt`).

**Resultado [medido], corrida 2 (`chaos-a/20261201-171031`).**

| Métrica | Valor |
|---|---|
| Peticiones | 16, todas terminaron en 201 |
| Fallas finales | 0 |
| Peticiones reintentadas | 1 (la peor necesitó 3 intentos y 20.7 s: esperó a que venciera el lease de 20 s) |
| Primera respuesta sana tras matar el contenedor | 4.30 s |
| p95 después de la falla | 3,185 ms (incluye un arranque en frío) |
| Keys duplicadas / pagos en `processing` | 0 / 0 |

![Escenario A](../img/10-evidence-a.png)

**Qué enseñó.** La primera versión no tenía lease en la key: si la instancia moría, la key quedaba
`in_progress` para siempre y el cliente recibía 409 indefinidamente. Se agregó el lease de 20 s y
la reconciliación con PostgreSQL (ver [Arquitectura §2.7](02-arquitectura.md#27-idempotencia-estados-de-una-key)).

**En producción (D3).** Con 21 tareas del orquestador en pico, perder una deja el 95 % de la
capacidad (1.6× lo necesario). El ALB deja de enrutar tras 2 chequeos fallidos (≈20 s) y ECS la
reemplaza en ~1 min. Solo se afectan las peticiones en vuelo, que el cliente reintenta.

## 5.3 Escenario B · Cae una zona de disponibilidad

**Qué simula.** Se pierde todo lo que vive en la "AZ-a": las Lambdas calientes (`docker kill`) y
el writer de PostgreSQL (`docker stop` durante `DOWN_S` segundos, que representan la promoción de
la réplica en otra AZ). SQS y DynamoDB son regionales y siguen vivos: el script lo comprueba.

**Cómo ejecutarlo.**

```bash
make chaos-b                                # DOWN_S=30 PRE_S=10 POST_S=40 RATE=2
AZ_INCLUDES_DB=false chaos/scenario_b.sh    # variante: solo cae cómputo, el writer está en otra AZ
```

Una sonda hace `GET /v1/payments/pay_chaos_probe` dos veces por segundo; un **404 es la respuesta
sana** (el pago no existe, pero el servicio respondió). Salida en `delivery_4/evidence/chaos-b/`.

**Resultado [medido] (`chaos-b/20261202-171423`).**

| Métrica | Valor |
|---|---|
| Sondas | 169 (404 = 101, 503 = 53, sin respuesta = 15) |
| Ventana con la base de datos caída | 34.8 s |
| Sondas durante la falla | 65, todas fallaron |
| Primera respuesta válida tras la falla | 36.0 s (nueva instancia Lambda con arranque en frío) |
| p95 tras la recuperación | 56 ms, 0 fallas |
| Consumo del presupuesto de error | **134 %** del mensual a 99.999 % · **13.4 %** a 99.99 % |

![Escenario B](../img/09-evidence-b-probe.png)

**Limitación.** Localmente no hay ALB, ARC ni Aurora: el escenario modela la *consecuencia* de
perder la AZ, no el mecanismo. El p95 de la línea base (9,495 ms) está contaminado por tres sondas
que empezaron después de la falla y no se reporta como línea base sana.

**En producción (D3 + D4).** Con N−1, las dos AZ restantes cargan el 100 % del pico. Las escrituras
fallan mientras Aurora promueve la réplica (objetivo < 30 s) y mientras ARC zonal shift drena la
zona. D4 agrega el runbook de zonal shift y game days con AWS FIS para ensayarlo.

## 5.4 Escenario C · Base de datos caída 2-5 minutos

**Qué simula.** El primario de la base de datos no está disponible (failover, mantenimiento o
partición de red) durante `DOWN_S` segundos.

**Cómo ejecutarlo.**

```bash
make chaos-c                                # DOWN_S=180 PRE_S=15 POST_S=90 RATE=3 TICK_S=10
```

Mientras la BD está caída el script sigue creando pagos, mide la profundidad de las colas cada
10 s e invoca el relay cada 15 s. Al recuperarse comprueba que las colas se vacían, que no hay
asientos duplicados y que hay exactamente un asiento por pago autorizado.

**Resultado [medido] (`chaos-c/20261202-171846`).**

| Métrica | Valor |
|---|---|
| Base de datos caída | 199.2 s (incluye el reinicio del contenedor) |
| Peticiones | 885 → 201 = 837 · 503 = 47 · 409 = 1 |
| Reintentadas con éxito (> 1 intento) | 61 |
| Pagos autorizados / asientos | 825 / 825 |
| Asientos duplicados | 0 |
| Filas del outbox sin publicar al final | 0 |
| DLQ al final | 0 y 0 |
| Pico de mensajes en `t5-payment-events` | 297 (drenados en ~100 s) |
| Consumo del presupuesto de error | **768.5 %** a 99.999 % · **76.9 %** a 99.99 % |
| Veredicto del script | `INVARIANTS: PASS` |

![Escenario C: profundidad de colas](../img/08-evidence-c-queues.png)

**Cómo leer la gráfica.** Durante la caída (banda gris *database down*) la API responde **503 con `Retry-After`**
en lugar de aceptar pagos que no puede guardar: no se pierde nada confirmado. Los eventos que ya
estaban confirmados esperan en SQS. Al volver la BD, los clientes reintentan, la cola sube a 297 y
se vacía en ~100 s sin tocar las DLQ (la visibilidad de 60 s × 5 recepciones da ~5 min de
margen, el techo del escenario).

**En producción.** RDS Proxy mantiene las conexiones durante el failover de Aurora (< 30 s
objetivo) y es justo donde el prototipo perdía tiempo: reconectar tras la vuelta de la BD.

## 5.5 Pruebas de carga

```bash
client/.venv/bin/python client/loadtest.py --rps 10 --duration 30 --concurrency 16 --retry --output /tmp/c.csv
```

O dashboard → pestaña **Run** → *Load test* (el CSV queda en `prototype/build/dashboard/` y se
grafica solo).

**Resultados [medidos], con el entorno caliente:**

| Carga | Peticiones | Errores | p50 | p95 | p99 |
|---|---|---|---|---|---|
| 2 req/s | 20 | 0 % | 194 ms | 404 ms | 488 ms |
| 5 req/s | 50 | 0 % | 189 ms | 318 ms | 368 ms |
| 10 req/s | 100 | 0 % | 180 ms | 218 ms | 231 ms |
| 20 req/s | 3 corridas | — | — | 9.9–12.1 s | — |
| 40 req/s | 2 corridas | 41 % y 98 % | — | — | — |

![Prueba de carga desde el dashboard](../img/07-run-load-test.png)

**Interpretación.** Hasta 10 req/s la latencia se mantiene en ~200 ms. A 20-40 req/s una sola
máquina corre Floci, todos los contenedores Lambda y PostgreSQL a la vez y se satura; a 40 req/s
los servicios locales se detuvieron y no se corrió el paso de 80 req/s. Esto marca el límite del
host, **no** del diseño: el dimensionado de producción sigue siendo el de D3 (87-834 tareas en la
celda, ~16,000 con 20×).

## 5.6 Tabla cuantitativa (celda us-east-1)

| Escenario | Solicitudes | Instancias | p95 estimado | Impacto |
|---|---|---|---|---|
| Carga normal | 12.50 M/h (3,472 req/s) | Orquestador 6 · celda 87 | 230-290 ms | Ninguno; capacidad 2.3× el promedio. |
| Pico (Black Friday) | 59.17 M/h (16,437 req/s) | Orquestador 21 · celda hasta 834 | < 500 ms | Ninguno; 150 % del pico, sobrevive a perder una AZ. |
| Crecimiento 20× | 1,183.5 M/h en pico | Orquestador 381 · celda ≈ 16,000 | < 500 ms requerido | Los límites pasan a Aurora (≈ 50 clusters DS-02) y cuotas de Fargate. |
| A · cae una instancia | pico | 20 de 21 (95 %) | sin cambio tras failover | Solo las peticiones en vuelo; [M] 0 fallas, 0 duplicados. |
| B · cae una AZ | pico | 14 de 21 (2/3 = 100 % del pico) | < 500 ms tras failover | Escrituras fallan durante la promoción; [M] 34.8 s sin BD. |
| C · BD caída 2-5 min | pico | cómputo igual; 0 % escritura | rechazo en ≤ 2 s | 503 + `Retry-After`, RPO = 0; [M] 825/825 asientos. |

Fuente: sección 7 del informe final.

## 5.7 Presupuesto de error del SLA

Mes de 30 días = 2,592,000 s.

| Objetivo | Presupuesto mensual | Presupuesto anual |
|---|---|---|
| **99.999 %** (principal, WL-05) | 25.92 s | 5.26 min |
| **99.99 %** (sensibilidad, NFR-06) | 259.2 s (4.32 min) | 52.56 min |

```mermaid
xychart-beta
    title "Consumo del presupuesto mensual de error por evento (%)"
    x-axis ["B a 99.999 %", "B a 99.99 %", "C a 99.999 %", "C a 99.99 %"]
    y-axis "% del presupuesto" 0 --> 800
    bar [134.3, 13.4, 768.5, 76.9]
```

**Conclusión.** Las fallas de una instancia (A) se absorben sin gastar presupuesto apreciable.
Una sola caída de AZ o de base de datos (B o C) **excede** el presupuesto mensual de 99.999 % por
sí sola, pero cabe en el de 99.99 %. Por eso el diseño cumple 99.999 % solo si esos eventos son
raros, y cumple 99.99 % con margen.

## 5.8 Costos

| Concepto | Inicial (USD/mes) | 20× (USD/mes) |
|---|---:|---:|
| Costo de D3 (AWS Pricing Calculator) | 418,921.92 | 6,595,033.10 |
| + game days con AWS FIS (nuevo en D4) | 18.00 | 18.00 |
| + ARC zonal shift, reintentos de cliente, backoff de webhooks | 0.00 | 0.00 |
| **Costo final** | **418,939.92** | **6,595,051.10** |

Cuánto de ese total compra resiliencia:

| Recurso | Inicial | 20× | ¿Se justifica? |
|---|---:|---:|---|
| Aurora Multi-AZ (2 réplicas por cluster) | 176,249.74 | 2,604,904.26 | Sí, obligatorio: sin réplica un failover tarda < 10 min (600 s = 23× el presupuesto de 99.999 %); también es lo único que da RPO = 0. La 2.ª réplica (88,124.87 a 1×) es lo primero a recortar si se adopta solo 99.99 %. |
| RDS Proxy | 22,075.20 | 326,266.20 | Sí: acorta la reconexión tras el failover (lo que mostró C). |
| Holgura N−1 (1/3 de Fargate) | 1,629.18 | 32,583.55 | Sí: la medida más barata; sin ella, perder una AZ deja 2/3 de lo necesario. |
| ARC + FIS + reintentos | 18.00 | 18.00 | Sí: convierten la falla de AZ en una operación ensayada. |
| **Total resiliencia** | **199,972.12** (47.7 %) | **2,963,772.01** (44.9 %) | |

Siguiente: [Dashboard](06-dashboard.md).
