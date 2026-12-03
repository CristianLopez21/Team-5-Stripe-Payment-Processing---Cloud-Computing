# 8. Guía de ejecución y exposición

## Qué interfaz tiene el prototipo

El prototipo no incluye una interfaz web de pago para usuarios finales. Tiene dos
interfaces visuales: el **dashboard web local** del proyecto, que muestra la arquitectura
con contadores en vivo, crea pagos, corre los casos del contrato, sigue la traza de cada
pago y grafica la evidencia (guía completa en [6. Dashboard](06-dashboard.md)), y la
consola del emulador Floci, que permite inspeccionar los recursos locales. El cliente de
pagos de P4 es además una demostración de terminal que llama a la API y comprueba el
procesamiento asíncrono.

| Interfaz | Para qué sirve | Dirección |
|---|---|---|
| Dashboard del prototipo | Ver la arquitectura en vivo, crear pagos, correr los casos, seguir trazas, revisar ledger y colas, graficar la evidencia | `make dashboard` en `prototype/` → <http://127.0.0.1:8090> |
| Consola Floci | Inspeccionar API Gateway, funciones, colas y tablas locales | <http://localhost:4566/_floci/ui> |
| API de pagos | Crear y consultar pagos del prototipo | La URL se obtiene de `prototype/.env.generated` |
| Demo P4 | Ejecutar una petición y mostrar outbox, ledger, logs y webhook | Terminal: `make demo` |

Ni el dashboard ni la consola de Floci son una consola de AWS o una interfaz de comercio.
Todas las mediciones tomadas aquí son locales; no se deben presentar como resultados de AWS.

## Preparación segura

Ejecuta los comandos desde WSL2, en la raíz del repositorio. Antes de iniciar servicios,
comprueba si ya están activos:

```bash
cd prototype
docker ps --filter name=t5-floci \
  --filter name=t5-postgres \
  --filter name=t5-webhook-receiver
```

Si esos contenedores ya aparecen como `Up`, no ejecutes `./setup.sh` otra vez; continúa
con `make status`. Si están detenidos o no existen y tienes autorización para levantar el
entorno, comprueba que los puertos 4566, 5432 y 8080 estén disponibles y ejecuta:

```bash
./setup.sh
```

Este comando sí cambia el estado del equipo: inicia Floci, PostgreSQL y el receptor de
webhooks; empaqueta las funciones, aplica Terraform al emulador y genera
`.env.generated`. Floci también crea contenedores efímeros para las invocaciones Lambda.
No ejecutes escenarios de caos ni pruebas de carga como parte de una exposición normal.

Comprueba el estado del prototipo:

```bash
make status
make test-infra
```

`make test-infra` valida los recursos existentes; no los crea. Si Floci no está iniciado,
la verificación fallará porque no podrá consultar los recursos.

## Abrir el dashboard y la consola y mostrar un pago

Desde `prototype/`, en una terminal aparte, arranca el dashboard y déjalo corriendo:

```bash
make dashboard        # → http://127.0.0.1:8090
```

Abre <http://127.0.0.1:8090>; las cuatro píldoras de la barra superior deben estar en verde.
Desde ahí se puede hacer toda la demo visual: pestaña **Create payment** → **Send payment** →
**View full trace →**, y pestaña **Cases** → **Run all**. Los pasos siguientes muestran el mismo
flujo con la consola de Floci y la terminal.

1. Abre <http://localhost:4566/_floci/ui> en el navegador. Usa la consola para mostrar
   los recursos locales; no afirmes que es la consola de AWS.
2. Desde otra terminal, dentro de `prototype/`, ejecuta:

   ```bash
   make demo
   ```

3. La demo crea un pago autorizado, consulta el pago, busca el evento en el outbox y el
   asiento del ledger, muestra logs del worker y comprueba la entrega del webhook.
   La primera invocación puede tardar aproximadamente 20 segundos por el cold start
   local.
4. Muestra `make status` para las colas y las funciones. Para ampliar los logs del ledger:

   ```bash
   make logs FN=ledger_worker
   ```

   Para ver las peticiones recibidas por el receptor local:

   ```bash
   docker logs --tail 30 t5-webhook-receiver
   ```

`make demo` usa `.env.generated`; no escribas `API_BASE_URL` en el código ni inventes
credenciales AWS. El cliente consulta DynamoDB en Floci mediante AWS CLI, por lo que la
AWS CLI v2 debe estar instalada en el host aunque no se use una cuenta AWS. El archivo
generado contiene credenciales de prueba del emulador, no credenciales de AWS.

Para enseñar los casos de contrato adicionales, puedes ejecutar desde `prototype/`:

```bash
set -a
source .env.generated
set +a
python3 client/scenarios.py
```

Esta ejecución envía peticiones al prototipo: muestra idempotencia con la misma clave,
conflicto al reutilizarla con un cuerpo distinto, rechazo, revisión, bloqueo por fraude,
timeout bancario y validación de solicitud. No la ejecutes sobre una API compartida.

### Servidor mock (opcional, no es la aplicación desplegada)

`mock_server.py` es un servidor local de contrato para pruebas aisladas del cliente. No
levanta Floci ni reproduce el pipeline de workers. Para iniciarlo:

```bash
cd prototype
python3 -m client.mock_server --host 127.0.0.1 --port 8000
```

Se detiene con `Ctrl+C`. No se necesita para `make demo`.

## Cierre del entorno

Al terminar la demostración, y solo si confirmaste que no hay otro trabajo usando el
prototipo, detén y elimina el estado local del proyecto:

```bash
cd prototype
./teardown.sh
```

El script apaga los servicios de Compose, elimina volúmenes del prototipo, retira los
contenedores Lambda `floci-aws-t5-*` y borra `.env.generated` y el estado local de
Terraform. No elimina imágenes ni ejecuta `docker system prune`. No detengas ni elimines
contenedores ajenos al proyecto.

## Guion sugerido para la exposición

### Orden de la presentación

1. **Problema y alcance.** Explica el flujo UC-01: recibir una solicitud de pago, decidir
   su resultado y dejar evidencia durable para el procesamiento posterior.
2. **Arquitectura.** Sigue el diagrama vertical del informe: cliente, API, servicio de
   pagos, idempotencia, fraud scoring/banco simulado y ruta asíncrona de outbox, ledger y
   webhook.
3. **Demo en vivo.** En el dashboard, muestra la pestaña **Overview** (arquitectura en vivo),
   crea un pago en **Create payment** y abre su traza con **View full trace →** para relacionar
   la respuesta de la API con las filas de outbox/ledger y la entrega del webhook. Como
   alternativa o complemento, enseña la consola Floci y ejecuta `make demo`.
4. **Comportamiento del contrato.** Si hay tiempo, pulsa **Run all** en la pestaña **Cases**
   (14 casos) o ejecuta `client/scenarios.py`, y explica replay idempotente, conflicto, rechazo, revisión, bloqueo, timeout y solicitud inválida.
5. **Resiliencia y evidencia.** Resume escenarios A/B/C con las cifras y fuentes del
   informe; la pestaña **Evidence** del dashboard grafica las corridas ya registradas en
   `delivery_4/evidence/`. Identifica cada dato como `[Measured, local]` o `[D3 design]`; no mezcles esas
   categorías.
6. **Limitaciones y cierre.** Indica que no hubo cuenta AWS/AWS Academy y que el profesor
   aprobó Floci según lo informado por el equipo, pero no hay constancia archivada. El
   comportamiento de AWS, RTO/RPO y la saturación no quedaron certificados por el emulador.

### Frase de transición para la demo

> “Esta es una demostración local en Floci, no una medición de AWS. Voy a crear un pago,
> consultar su estado y seguir su evento hasta el ledger y el webhook para mostrar cómo
> el flujo síncrono y el asíncrono se conectan.”

### Antes de presentar

- Arranca `make dashboard` y abre <http://127.0.0.1:8090> y la consola Floci antes de
  compartir pantalla; deja lista una terminal en `prototype/`.
- Comprueba `make status`, la disponibilidad de `aws` CLI y que `.env.generated` exista.
- Haz una prueba previa de `make demo` con tiempo suficiente para el cold start. No
  muestres secretos, variables sensibles ni terminales con credenciales personales.
- Ten a mano el PDF y los archivos citados en `delivery_4/evidence/`; presenta primero
  resultados ya registrados y usa la demo en vivo como ilustración.
- No ejecutes `make chaos`, `make chaos-a/b/c` ni `client/loadtest.py` (ni sus tarjetas
  equivalentes en la pestaña **Run** del dashboard) durante la exposición sin autorización explícita y una ventana de prueba controlada.
- Reserva el cierre para separar con claridad lo demostrado localmente de lo que queda
  pendiente de validar en AWS.
