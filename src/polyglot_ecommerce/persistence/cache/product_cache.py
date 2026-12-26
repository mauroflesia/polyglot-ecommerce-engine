import json
from typing import Any

import redis


class ProductCacheService:
    def __init__(self, client: redis.Redis, ttl_seconds: int = 300) -> None:
        if ttl_seconds <= 0:
            raise ValueError("Los segundos del cache deben ser mayores a 0.")

        self._client = client
        self._ttl_seconds = ttl_seconds

    def _build_key(self, sku: str) -> str:
        return f"product:view:{sku}"

    def get_product_view(self, sku: str) -> dict[str, Any] | None:
        raw = self._client.get(self._build_key(sku))
        if not isinstance(raw, (str, bytes)):
            return None
        data: dict[str, Any] = json.loads(raw)
        return data

    def set_product_view(self, sku: str, payload: dict[str, Any]) -> None:
        serialized = json.dumps(payload, default=str)
        self._client.set(self._build_key(sku), serialized, ex=self._ttl_seconds)

    def invalidate_product(self, sku: str) -> bool:
        return bool(self._client.delete(self._build_key(sku)))
