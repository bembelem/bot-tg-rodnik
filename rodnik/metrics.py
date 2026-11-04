"""Время обработки апдейтов ботами: копим за период и пишем в лог перцентили.

Замер от получения апдейта до конца обработчика, включая отправку ответа
в мессенджер. Время доставки апдейта самим мессенджером сюда не входит.
"""

import asyncio
import time
from collections import defaultdict
from contextlib import contextmanager

from loguru import logger


def percentile(values: list[float], p: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(len(ordered) * p))]


class Timings:
    def __init__(self) -> None:
        self.samples: dict[tuple[str, str], list[float]] = defaultdict(list)

    @contextmanager
    def measure(self, channel: str, kind: str):
        start = time.perf_counter()
        try:
            yield
        finally:
            self.samples[(channel, kind)].append((time.perf_counter() - start) * 1000)

    def report(self) -> list[str]:
        """Строки отчета за период, накопленное сбрасывается."""
        lines = []
        for (channel, kind), ms in sorted(self.samples.items()):
            lines.append(
                f"{channel} {kind}: {len(ms)} шт, p50 {percentile(ms, 0.5):.0f} мс, "
                f"p95 {percentile(ms, 0.95):.0f} мс, max {max(ms):.0f} мс"
            )
        self.samples.clear()
        return lines


TIMINGS = Timings()


async def report_forever(timings: Timings = TIMINGS, interval: float = 300) -> None:
    while True:
        await asyncio.sleep(interval)
        for line in timings.report():
            logger.info(f"Время ответа: {line}")
