"""Обработка сообщений об ошибках: алерт админам + создание GitHub Issue."""

from dataclasses import dataclass

import httpx
from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession

from rodnik.config import Settings
from rodnik.core.services import notifications

MAX_TITLE_LEN = 80
MAX_MESSAGE_LEN = 2000


@dataclass(slots=True)
class BugReportResult:
    issue_url: str | None = None


async def _create_github_issue(
    settings: Settings, *, source: str, author: str, message: str, contact: str | None
) -> str | None:
    token = settings.GITHUB_ISSUES_TOKEN.strip()
    repo = settings.GITHUB_REPO.strip()
    if not token or not repo:
        return None

    first_line = " ".join(message.strip().splitlines()[:1]) or "Сообщение об ошибке"
    if len(first_line) > MAX_TITLE_LEN:
        first_line = first_line[: MAX_TITLE_LEN - 1].rstrip() + "…"
    title = f"[{source}] {first_line}"

    lines = [
        f"**Источник:** {source}",
        f"**Автор:** {author}",
    ]
    if contact:
        lines.append(f"**Контакт:** {contact}")
    lines.extend(["", "**Описание:**", message.strip()])
    body = "\n".join(lines)

    url = f"https://api.github.com/repos/{repo}/issues"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                url,
                headers=headers,
                json={"title": title, "body": body, "labels": ["bug"]},
            )
            if resp.status_code == 201:
                return resp.json().get("html_url")
            logger.warning(
                f"GitHub Issue не создан ({resp.status_code}): {resp.text[:300]}"
            )
    except Exception as exc:
        logger.warning(f"Ошибка отправки GitHub Issue: {exc!r}")
    return None


async def submit(
    session: AsyncSession,
    settings: Settings,
    *,
    source: str,
    author: str,
    message: str,
    contact: str | None = None,
) -> BugReportResult:
    clean = message.strip()[:MAX_MESSAGE_LEN]
    clean_contact = (contact or "").strip()[:200] or None

    issue_url = await _create_github_issue(
        settings, source=source, author=author, message=clean, contact=clean_contact
    )

    parts = [
        f"🐞 Сообщение об ошибке ({source})",
        f"От: {author}",
    ]
    if clean_contact:
        parts.append(f"Контакт: {clean_contact}")
    parts.extend(["", clean])
    if issue_url:
        parts.extend(["", f"GitHub Issue: {issue_url}"])

    await notifications.to_admins(session, settings.admins, "\n".join(parts))
    return BugReportResult(issue_url=issue_url)
