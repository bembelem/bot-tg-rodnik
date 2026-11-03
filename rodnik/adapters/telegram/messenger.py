from aiogram import Bot


class TelegramMessenger:
    """Отправка очереди deliveries в Telegram."""

    def __init__(self, bot: Bot) -> None:
        self.bot = bot

    async def send_text(self, external_id: str, text: str) -> None:
        # тексты уведомлений простые, без разметки: их же получает MAX
        await self.bot.send_message(int(external_id), text, parse_mode=None)
