# Changelog de contratos

Regla: un cambio a `contracts/` sigue cuatro pasos.
1. Se hace en un PR que **solo** toque `contracts/`.
2. Lo aprueban al menos los dos dueños afectados.
3. Se registra con una entrada aquí.
4. Se avisa en el grupo.

Nadie cambia un contrato dentro de un PR de código.

| Fecha | Versión | Cambio | Autor | Afecta a |
|---|---|---|---|---|
| 2026-11-30 | 0.1.0-draft | Borrador inicial de todos los contratos (pendiente de congelar en el Día 0) | — | todos |
| 2026-12-01 | 0.1.1-draft | Propuesta: aclarar el replay de respuestas 201/402 y cabeceras `X-Trace-Id`; añadir lease de idempotencia de 20 s, recuperación segura de reservas abandonadas y `Retry-After` para 409 `in_progress`. **Debe separarse en un PR que solo toque `contracts/` y recibir aprobaciones antes de fusionar el código.** | P2 | P1 (DS-03), P2, P4 |
