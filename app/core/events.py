import json
import logging
import aio_pika
from app.config import settings

logger = logging.getLogger(__name__)

_connection: aio_pika.RobustConnection | None = None
_channel: aio_pika.Channel | None = None

EXCHANGE_NAME = "foodbyte.events"


async def init_rabbitmq() -> None:

    global _connection, _channel
    _connection = await aio_pika.connect_robust(settings.rabbitmq_url)
    _channel = await _connection.channel()
    await _channel.declare_exchange(
        EXCHANGE_NAME,
        aio_pika.ExchangeType.TOPIC,
        durable=True,
    )


async def close_rabbitmq() -> None:
    global _connection
    if _connection:
        await _connection.close()
        _connection = None


async def publish_event(routing_key: str, payload: dict) -> None:

    if _channel is None:
        raise RuntimeError("RabbitMQ channel not initialised.")

    try:
        exchange = await _channel.get_exchange(EXCHANGE_NAME)
        message = aio_pika.Message(
            body=json.dumps(payload).encode(),
            content_type="application/json",
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
        )
        await exchange.publish(message, routing_key=routing_key)
        logger.info(f" [x] Sent '{routing_key}'")
    except Exception as e:
        logger.error(f" [!] Failed to publish event '{routing_key}': {str(e)}")
