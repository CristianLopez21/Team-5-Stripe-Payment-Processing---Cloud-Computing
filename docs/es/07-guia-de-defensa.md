# 7. Guía de demostración y defensa

## 7.1 Antes de la presentación (15 min antes)

```bash
cd prototype
./teardown.sh && ./setup.sh          # entorno limpio
make test-infra                      # todo ✓
make demo                            # calienta las Lambdas (evita el arranque en frío en vivo)
make dashboard                       # deja abierto http://127.0.0.1:8090
```

Abre dos pestañas del navegador con el dashboard: una en **Overview** (para mostrar las colas en
vivo) y otra para trabajar.

## 7.2 Equipo

Los cuatro integrantes trabajaron en todas las entregas; cada uno lideró un frente del prototipo:

| Integrante | Código | Frente |
|---|---|---|
| Juan Diego Grajales Castillo | 20221020128 | P1 · infraestructura e IaC |
| Xiomara Salomé Arias Arias | 20222020028 | P2 · camino síncrono |
| Cristian Santiago Lopez Cadena | 20222020027 | P3 · camino asíncrono |
| Arlo Nicolás Ocampo Gallego | 20221020104 | P4 · cliente, pruebas y evidencia |

## 7.3 Guion de demo de 10 minutos

| Min | Qué mostrar | Dónde | Mensaje clave |
|---|---|---|---|
| 0-1 | Arquitectura en vivo | Overview → *Live architecture* | "Esto es UC-01 completo: API, 6 Lambdas, PostgreSQL, DynamoDB, 4 colas. Desplegado con el mismo Terraform que apunta a AWS." |
| 1-3 | Un pago aprobado y su traza | Create payment → *Send payment* → *View full trace* | "El pago y su evento se guardan en la misma transacción (outbox). En menos de un segundo está en el ledger con débito y crédito, y el vendedor recibió un webhook firmado." |
| 3-4 | Replay y conflicto | Create payment → *Resend same (replay)*; cambiar el monto y reenviar | "Reintentar nunca cobra dos veces: misma respuesta y `Idempotent-Replayed`. Reusar la key para otra cosa da 409." |
| 4-5 | Los 14 casos | Cases → *Run all* | "Cada regla del contrato, verificada contra la API real: rechazos, fraude, timeout del banco, validación." |
| 5-8 | Escenario A en vivo | Run → *Scenario A · instance failure* → *Run*; mientras corre, Overview en la otra pestaña | "Matamos la instancia con pagos en vuelo. El cliente reintenta con la misma key: 0 duplicados, 0 atascados." |
| 8-9 | Escenario C (evidencia ya grabada) | Evidence → `chaos-c/…/queue_depth.csv` | "3 minutos sin base de datos: la API responde 503 en vez de perder pagos; al volver, la cola sube a 297 y se vacía sola. 825 pagos, 825 asientos." |
| 9-10 | Presupuesto de error y costo | [Resiliencia §5.7-5.8](05-resiliencia-y-resultados.md#57-presupuesto-de-error-del-sla) | "Una caída de AZ o BD excede el presupuesto de 99.999 % pero cabe en 99.99 %. La resiliencia es ~48 % del costo y cada pieza se justifica." |

El escenario C dura ~6 minutos, por eso se muestra desde la evidencia. Si hay tiempo, lanzarlo al
principio de la presentación y volver a él al final.

## 7.4 Preguntas frecuentes

**¿Por qué no está en AWS?**
El curso no habilitó AWS Academy para el equipo. Usamos Floci, un emulador de AWS de código
abierto, con el mismo Terraform (`use_emulator=false` cambia el destino). Por eso todas las cifras
medidas se etiquetan como locales y nunca se presentan como benchmarks de AWS.

**¿Qué demuestra entonces el prototipo?**
Comportamiento, no capacidad: idempotencia, que no se pierden ni duplican pagos, que el ledger
siempre cuadra y que el sistema se recupera solo de las tres fallas. La capacidad y la latencia de
producción salen del diseño de D3 y de la documentación de AWS.

**¿Por qué Lambda si el diseño dice Fargate? (ADR-D4-01)**
Floci emula Lambda con fidelidad y la lógica del servicio es la misma. Lo que se pierde es el
comportamiento del ALB y de ECS (chequeos de salud, reemplazo de tareas), que se documenta desde
D3 y se ensaya en producción con FIS.

**¿Qué pasa si el cliente reintenta mientras la primera petición sigue en curso?**
Recibe 409 con `Retry-After`: la key tiene un lease de 20 s. Si la instancia murió, al vencer el
lease otra petición reclama la key y reconcilia con PostgreSQL sin volver a llamar al banco.

**¿Cómo garantizan que el evento se publica si la API se cae justo después del commit?**
Transactional outbox: el evento se escribe en la misma transacción que el pago. Si la publicación
directa a SQS falla, la fila queda con `sent_at` nulo y el outbox relay (cada minuto) la publica.

**¿Y si SQS entrega el mismo evento dos veces?**
El ledger-worker registra `(consumer, event_id)` en `processed_events` dentro de la misma
transacción del asiento; un duplicado no escribe nada. Además `ledger_journals.event_id` es único.

**¿Cómo saben que el ledger nunca se descuadra?**
Un trigger diferido de PostgreSQL rechaza en el commit cualquier asiento cuyos débitos y créditos
no sumen lo mismo. El dashboard muestra la diferencia global en vivo (siempre 0).

**¿Qué pasa si el servicio de fraude no responde?**
Tiene 0.3 s. Si no responde, se aplica la política de respaldo: `allow` si el monto es menor a
50 000, `review` si no. El pago queda marcado con `fraud_fallback`. Lo vimos en la primera
petición tras desplegar (arranque en frío).

**¿Qué pasa si el webhook del vendedor está caído?**
Cinco intentos con backoff de 30, 60, 120 y 240 s; luego el mensaje va a la DLQ y se reprocesa con
`chaos/redrive_dlq.py`. En producción la ventana es de 72 h (ADR-D4-05). El prototipo encontró que
el calendario original (2-4-8-16 s) habría mandado webhooks a la DLQ en ~30 s; se corrigió.

**¿Cumplen el SLA?**
Depende del objetivo. D1 declara 99.99 % (NFR-06) y 99.999 % (WL-05). Con 99.999 % el presupuesto
es 25.92 s al mes: una sola falla de AZ (34.8 s medidos localmente; < 30 s objetivo en Aurora) o de
BD lo excede. Con 99.99 % (259.2 s) caben con margen. Conclusión: el diseño cumple 99.99 % y
cumple 99.999 % solo si esos eventos son raros.

**¿Qué aprendieron del prototipo que no vieron en el diseño?**
Tres defectos reales: la key de idempotencia sin lease (escenario A), un valor de configuración
faltante del lado del host y el calendario de reintentos de webhooks demasiado corto. Los tres se
corrigieron y están en el informe como revisiones.

**¿Por qué la latencia sube tanto a 20-40 req/s?**
Una sola máquina corre el emulador, todos los contenedores Lambda y PostgreSQL. Es el límite del
host, no del diseño; hasta 10 req/s la latencia se mantuvo en ~200 ms.

**¿Cuánto cuesta y cuánto es por resiliencia?**
USD 418,939.92 al mes con la carga inicial y USD 6,595,051.10 con 20×. La resiliencia (Aurora
Multi-AZ, RDS Proxy, holgura N−1, ARC, FIS) suma USD 199,972.12 (47.7 %). Lo único nuevo de D4 que
cuesta es FIS: USD 18 al mes.

**¿Qué recortarían si el SLA fuera solo 99.99 %?**
La segunda réplica de Aurora por cluster: ahorra USD 88,124.87 al mes y una réplica sigue
haciendo failover en menos de 30 s.

## 7.5 Lista de comprobación final

- [ ] `./setup.sh` termina con "Done." y el smoke test en 404.
- [ ] `make test-infra` todo ✓.
- [ ] Dashboard: las cuatro píldoras en verde.
- [ ] Cases: "14 of 14 cases pass".
- [ ] Overview → Invariants: todo en 0 con ✓.
- [ ] El informe final está en `delivery_4/group5_delivery4.pdf`.
- [ ] El repositorio tiene el tag `v1.0-final`.
- [ ] Al terminar: `./teardown.sh`.
