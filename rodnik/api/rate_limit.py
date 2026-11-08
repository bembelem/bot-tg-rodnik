"""Single-process limits for failed registration attempts, including in-flight requests."""

import math
import time
from collections import deque


class RegistrationLimiter:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.attempts = {}

    def reserve(self, identity: str, event: int, participant: str):
        now = self.clock()
        for key in list(self.attempts):
            queue = self.attempts[key]
            while queue and queue[0][0] <= now - key[0]:
                queue.popleft()
            if not queue:
                del self.attempts[key]
        keys = [(600, identity, event, participant), (3600, identity)]
        retry = 0
        for key, limit in zip(keys, (5, 20), strict=True):
            queue = self.attempts.get(key, ())
            if len(queue) >= limit:
                retry = max(retry, math.ceil(queue[0][0] + key[0] - now))
        if retry:
            return None, retry
        token = object()
        for key in keys:
            self.attempts.setdefault(key, deque()).append((now, token))
        return (keys, token), 0

    def success(self, reservation):
        keys, token = reservation
        for key in keys:
            queue = self.attempts.get(key)
            if queue is not None:
                self.attempts[key] = deque(item for item in queue if item[1] is not token)
