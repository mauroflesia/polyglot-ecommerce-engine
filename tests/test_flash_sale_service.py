from decimal import Decimal

import pytest

from polyglot_ecommerce.domain.enums import AuditEventType, OrderStatus
from polyglot_ecommerce.domain.exceptions import OutOfStockError, RateLimitExceededError
from polyglot_ecommerce.persistence.cache.product_cache import ProductCacheService
from polyglot_ecommerce.persistence.nosql.mongo_repository import MongoRepository
from polyglot_ecommerce.persistence.sql.repository import (
    OrderItemRequest,
    SqlRepository,
)
from polyglot_ecommerce.services.flash_sale_service import FlashSaleService


def test_flash_sale_purchase_invalidates_cache_and_audits_confirmation(
    flash_sale_service: FlashSaleService,
    sql_repo: SqlRepository,
    mongo_repo: MongoRepository,
    product_cache: ProductCacheService,
) -> None:
    sql_repo.create_product("SKU-GPU", name="RTX GPU", price=Decimal("800.00"), stock=5)
    customer = sql_repo.create_customer("juan123@example.com", "Joe Doe")
    mongo_repo.upsert_product_specs(
        "SKU-GPU", category="hardware", attributes={"vram": "16GB"}
    )
    initial = flash_sale_service.get_product_detail("SKU-GPU")
    assert initial["stock"] == 5
    assert initial["specs"]["vram"] == "16GB"
    assert product_cache.get_product_view("SKU-GPU") is not None
    order = flash_sale_service.execute_flash_sale_purchase(
        customer.id, "ip-1", [OrderItemRequest(sku="SKU-GPU", quantity=2)]
    )
    assert order.status == OrderStatus.CONFIRMED
    assert order.total_amount == Decimal("1600.00")
    assert product_cache.get_product_view("SKU-GPU") is None
    events = mongo_repo.query_audit_events(
        event_type=AuditEventType.ORDER_CONFIRMED, sku="SKU-GPU"
    )
    assert len(events) == 1
    assert events[0]["payload"]["order_id"] == order.id

    refreshed = flash_sale_service.get_product_detail("SKU-GPU")
    assert refreshed["stock"] == 3


def test_flash_sale_rejection_keeps_cache_and_audits_failure(
    flash_sale_service: FlashSaleService,
    sql_repo: SqlRepository,
    mongo_repo: MongoRepository,
    product_cache: ProductCacheService,
) -> None:
    customer = sql_repo.create_customer("juan123@example.com", "Joe Doe")
    sql_repo.create_product(
        "SKU-CONSOLE", name="PLAYSTATION 5", price=Decimal("500.00"), stock=1
    )
    flash_sale_service.get_product_detail("SKU-CONSOLE")
    with pytest.raises(OutOfStockError):
        flash_sale_service.execute_flash_sale_purchase(
            customer.id, "ip-2", [OrderItemRequest(sku="SKU-CONSOLE", quantity=3)]
        )

    assert product_cache.get_product_view("SKU-CONSOLE") is not None
    product = sql_repo.get_product_by_sku("SKU-CONSOLE")
    assert product is not None
    assert product.stock == 1

    events = mongo_repo.query_audit_events(event_type=AuditEventType.ORDER_REJECTED)
    assert len(events) == 1
    assert "SKU-CONSOLE" in events[0]["payload"]["skus"]


def test_flash_sale_rate_limit_blocks_bot_before_touching_sql(
    flash_sale_service: FlashSaleService,
    sql_repo: SqlRepository,
    mongo_repo: MongoRepository,
) -> None:
    sql_repo.create_product(
        "SKU-SNEAKER", name="NIKE UPTEMPO", price=Decimal("120.00"), stock=10
    )
    customer = sql_repo.create_customer("juan123@example.com", "Joe Doe")
    for _ in range(3):
        flash_sale_service.execute_flash_sale_purchase(
            customer.id, "bot-ip", [OrderItemRequest(sku="SKU-SNEAKER", quantity=1)]
        )

    with pytest.raises(RateLimitExceededError):
        flash_sale_service.execute_flash_sale_purchase(
            customer.id, "bot-ip", [OrderItemRequest(sku="SKU-SNEAKER", quantity=1)]
        )

    product = sql_repo.get_product_by_sku("SKU-SNEAKER")
    assert product is not None
    assert product.stock == 7
    assert len(sql_repo.get_customer_orders(customer.id)) == 3

    events = mongo_repo.query_audit_events(event_type=AuditEventType.RATE_LIMITED)
    assert len(events) == 1
    assert events[0]["payload"]["client_key"] == "bot-ip"
