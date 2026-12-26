from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
import redis

from polyglot_ecommerce.domain.enums import AuditEventType
from polyglot_ecommerce.domain.exceptions import (
    ProductNotFoundError,
    RateLimitExceededError,
)
from polyglot_ecommerce.persistence.cache.product_cache import ProductCacheService
from polyglot_ecommerce.persistence.cache.rate_limiter import RateLimiter
from polyglot_ecommerce.persistence.nosql.mongo_repository import MongoRepository


def test_mongo_partial_update_preserves_other_attributes(
    mongo_repo: MongoRepository,
) -> None:
    mongo_repo.upsert_product_specs(
        sku="SKU-PHONE",
        category="electronics",
        attributes={"ram": "8GB", "color": "black"},
    )
    updated = mongo_repo.update_product_specs_partial(
        "SKU-PHONE", {"color": "titanium"}
    )
    assert updated["attributes"]["color"] == "titanium"
    assert updated["attributes"]["ram"] == "8GB"
    with pytest.raises(ProductNotFoundError):
        mongo_repo.update_product_specs_partial("SKU-MISSING", {"color": "red"})


def test_mongo_query_audit_events_filters_by_type_and_since_range(
    mongo_repo: MongoRepository,
) -> None:
    now = datetime.now(timezone.utc)
    mongo_repo.record_audit_event(
        AuditEventType.ORDER_REJECTED,
        payload={"reason": "expired"},
        created_at=now - timedelta(hours=3),
    )
    mongo_repo.record_audit_event(
        AuditEventType.STOCK_UPDATED, payload={"delta": -1}, created_at=now
    )
    mongo_repo.record_audit_event(
        AuditEventType.ORDER_REJECTED,
        sku="SKU-1",
        payload={"reason": "out_of_stock"},
        created_at=now,
    )
    events = mongo_repo.query_audit_events(
        event_type=AuditEventType.ORDER_REJECTED,
        since=now - timedelta(hours=1),
    )
    assert len(events) == 1
    assert events[0]["event_type"] == AuditEventType.ORDER_REJECTED.value
    assert events[0]["payload"]["reason"] == "out_of_stock"
    assert "_id" not in events[0]


def test_product_cache_aside_stores_reads_and_invalidates(
    product_cache: ProductCacheService,
) -> None:
    assert product_cache.get_product_view("SKU-TV") is None
    product_cache.set_product_view(
        "SKU-TV", {"sku": "SKU-TV", "price": Decimal("499.99"), "stock": 5}
    )
    cached = product_cache.get_product_view("SKU-TV")
    assert cached is not None
    assert cached["price"] == "499.99"
    assert cached["stock"] == 5

    assert product_cache.invalidate_product("SKU-TV") is True
    assert product_cache.get_product_view("SKU-TV") is None
    assert product_cache.invalidate_product("SKU-TV") is False


def test_rate_limiter_blocks_after_max_requests_and_tracks_remaining(
    rate_limiter: RateLimiter, redis_client: redis.Redis
) -> None:
    assert rate_limiter.get_remaining_requests("client-1") == 3
    assert rate_limiter.check_and_consume("client-1") == 1
    assert rate_limiter.check_and_consume("client-1") == 2
    assert rate_limiter.check_and_consume("client-1") == 3
    assert rate_limiter.get_remaining_requests("client-1") == 0
    ttl = redis_client.ttl("rate_limit:flash_sale:client-1")
    assert isinstance(ttl, int) and ttl > 0

    with pytest.raises(RateLimitExceededError):
        rate_limiter.check_and_consume("client-1")
    assert rate_limiter.get_remaining_requests("client-1") == 0
    rate_limiter.check_and_consume("client-2")
    assert rate_limiter.get_remaining_requests("client-2") == 2
