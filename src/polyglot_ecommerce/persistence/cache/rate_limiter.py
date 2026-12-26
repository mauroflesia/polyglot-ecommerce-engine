import redis

from polyglot_ecommerce.domain.exceptions import RateLimitExceededError


class RateLimiter:
    def __init__(
        self, client: redis.Redis, max_requests: int = 5, window_seconds: int = 60
    ) -> None:
        if max_requests <= 0 or window_seconds <= 0:
            raise ValueError("Los valores no son validos.")

        self._client = client
        self._max_requests = max_requests
        self._window_seconds = window_seconds

    def _build_key(self, client_key: str) -> str:
        return f"rate_limit:flash_sale:{client_key}"

    def check_and_consume(self, client_key: str) -> int:
        key = self._build_key(client_key)
        raw_count = self._client.incr(key)
        count = int(raw_count) if isinstance(raw_count, (int, str, bytes)) else 0

        if count == 1:
            self._client.expire(key, self._window_seconds)

        if count > self._max_requests:
            raise RateLimitExceededError("Limite de solicitudes excedido.")

        return count

    def get_remaining_requests(self, client_key: str) -> int:
        raw = self._client.get(self._build_key(client_key))
        current = int(raw) if isinstance(raw, (int, str, bytes)) else 0

        return max(0, self._max_requests - current)
