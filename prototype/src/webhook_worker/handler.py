"""Lambda 'webhook_worker' — placeholder hola-mundo (ver delivery_4/plan/).

Este stub existe para que P1 pueda desplegar la infraestructura desde el día 1.
El dueño del módulo reemplaza el cuerpo manteniendo el nombre 'handler'.
"""
import json


def handler(event, context):
    return {"statusCode": 200, "body": json.dumps({"function": "webhook_worker", "status": "stub"})}
