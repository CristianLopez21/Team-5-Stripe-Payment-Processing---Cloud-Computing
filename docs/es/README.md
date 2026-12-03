# Documentación del proyecto · Equipo 5 · Pagos tipo Stripe

Esta carpeta es la **documentación interna del equipo, en español**: qué se diseñó en las entregas 1
a 4, cómo está construido el prototipo, cómo ejecutarlo, cómo demostrar cada caso y cómo leer los
resultados. La versión en inglés que se presenta está en [`../en/README.md`](../en/README.md). Los
informes oficiales (en inglés) siguen siendo los PDF de cada entrega; esta documentación es la guía
práctica para ejecutar, demostrar y defender el trabajo.

| # | Documento | Para qué sirve |
|---|---|---|
| 1 | [Visión general](01-vision-general.md) | El problema, el equipo y el recorrido D1 → D4 con sus cifras clave. |
| 2 | [Arquitectura](02-arquitectura.md) | Diagramas: servicios (D2), nube AWS (D3), prototipo, secuencia de un pago, flujo asíncrono, idempotencia y modelo de datos. |
| 3 | [Instalación y ejecución](03-instalacion.md) | Requisitos, levantar y bajar el entorno, verificar que todo está bien y resolver problemas. |
| 4 | [Casos y demostraciones](04-casos-y-demostraciones.md) | Cada caso funcional con el comando, la respuesta esperada y cómo comprobarlo en la base de datos, las colas, los logs y el dashboard. |
| 5 | [Resiliencia y resultados](05-resiliencia-y-resultados.md) | Escenarios de falla A, B y C, pruebas de carga, presupuesto de error del SLA y costos. |
| 6 | [Dashboard](06-dashboard.md) | Manual de la interfaz web (`make dashboard`), pestaña por pestaña. |
| 7 | [Guía de demostración y defensa](07-guia-de-defensa.md) | Guion de demo de 10 minutos y preguntas frecuentes con sus respuestas. |
| 8 | [Guía de ejecución y exposición](08-guia-de-ejecucion-y-exposicion.md) | Preparar el entorno, abrir la consola de Floci y el dashboard, y mostrar un pago en vivo. |
| 9 | [Demostración en local, paso a paso](09-demo-local.md) | Desde Docker y `setup.sh` hasta el guion de la demo, las pruebas, la carga, los escenarios de falla, el apagado y los problemas frecuentes. |

## Ruta rápida

```bash
cd prototype
./setup.sh            # levanta Floci, PostgreSQL y el receptor de webhooks; despliega 42 recursos (~2-3 min)
make dashboard        # abre http://127.0.0.1:8090 en el navegador
#   Cases → "Run all"             14 casos del contrato contra la API real
#   Run → Scenario A/B/C          pruebas de falla con evidencia nueva
./teardown.sh         # al terminar, borra todo
```

![Resumen del dashboard](../img/01-overview.png)

## Dónde está cada cosa en el repositorio

| Ruta | Contenido |
|---|---|
| `delivery_1/` … `delivery_3/` | Informes PDF y diagramas de las entregas 1 a 3. |
| `delivery_4/group5_delivery4.pdf` | Informe final (fuente LaTeX en `delivery_4/report/`). |
| `delivery_4/group5_prototype_report.pdf` | Informe del prototipo: historia del desarrollo, implementación, pruebas y resultados con gráficas (fuente en `delivery_4/prototype_report/`). |
| `delivery_4/diagrams/` | Diagramas de nube con los íconos de arquitectura de AWS y su generador. |
| `delivery_4/evidence/` | Evidencia cruda: demo, escenarios, carga, caos A/B/C, reintentos de webhooks. Índice en `STATUS.md`. |
| `prototype/` | El prototipo: Terraform, código de las Lambdas, contratos, cliente, caos, pruebas y dashboard. |
| `prototype/contracts/` | Contratos congelados (v1.0): OpenAPI, eventos, esquema SQL, tablas DynamoDB, nombres de recursos. |
| `docs/` | Esta documentación. |

> **Restricción del entorno.** El curso no habilitó AWS Academy para el equipo, así que el prototipo
> corre en el emulador [Floci](https://github.com/floci-io/floci). El mismo Terraform tiene modo AWS
> (`use_emulator=false`). Todas las cifras medidas son locales: validan **comportamiento**
> (idempotencia, recuperación, integridad), no capacidad ni latencia de producción.
