"""Заготовка EventSub (Этап 5: Channel Points). В Этапе 1 не подключается."""


class EventSubClient:
    """Интерфейс на будущее: подписка на channel.channel_points_custom_reward_redemption.add."""

    async def start(self) -> None:
        raise NotImplementedError("EventSub реализуется на Этапе 5")

    async def stop(self) -> None:
        raise NotImplementedError("EventSub реализуется на Этапе 5")
