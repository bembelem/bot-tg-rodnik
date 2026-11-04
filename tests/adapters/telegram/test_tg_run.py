"""Недоступный Telegram при старте не роняет процесс."""

from rodnik.adapters.telegram import bot as tg_bot


class Unreachable:
    def __init__(self):
        self.closed = False

        class Session:
            async def close(inner):
                self.closed = True

        self.session = Session()

    async def set_my_commands(self, *args, **kwargs):
        raise OSError("timeout")


class FakeDispatcher:
    def __init__(self):
        self.polled = False

    def resolve_used_update_types(self):
        return []

    async def start_polling(self, bot, **kwargs):
        self.polled = True


async def test_run_survives_unreachable_telegram_on_start():
    bot, dp = Unreachable(), FakeDispatcher()

    await tg_bot.run(bot, dp)

    assert dp.polled and bot.closed
