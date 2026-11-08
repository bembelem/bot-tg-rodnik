from rodnik.core import content
from rodnik.core.models import BotContent
from rodnik.core.services import content as content_service


async def test_content_uses_default_when_row_is_missing(session):
    assert await content_service.get(session, "about") == content.CONTENT_DEFAULTS["about"][1]


async def test_content_uses_admin_value(session):
    session.add(BotContent(key="about", label="О лагере", value="Новый текст"))
    await session.commit()

    assert await content_service.get(session, "about") == "Новый текст"
