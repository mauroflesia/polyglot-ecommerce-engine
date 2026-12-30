from decimal import Decimal

import pytest

from polyglot_ecommerce.cli.main import run_flash_sale
from polyglot_ecommerce.domain.enums import AuditEventType
from polyglot_ecommerce.domain.exceptions import InvalidOrderError, OutOfStockError
from polyglot_ecommerce.persistence.cache.product_cache import ProductCacheService
from polyglot_ecommerce.persistence.nosql.mongo_repository import MongoRepository
from polyglot_ecommerce.persistence.sql.repository import (
    OrderItemRequest,
    SqlRepository,
)
from polyglot_ecommerce.services.flash_sale_service import FlashSaleService


@pytest.mark.parametrize(
    "invalid_items",
    [
        [],
        [
            OrderItemRequest("SKU-ITEM", 0),
        ],
        [OrderItemRequest("SKU-ITEM", -3)],
    ],
)
def test_invalid_order_requests_are_rejected_and_audited(
    invalid_items: list[OrderItemRequest],
    sql_repo: SqlRepository,
    mongo_repo: MongoRepository,
    flash_sale_service: FlashSaleService,
) -> None:
    customer = sql_repo.create_customer("juan123@gmail.com", "Joe Doe")
    sql_repo.create_product("SKU-ITEM", name="ITEM", price=Decimal("50.00"), stock=5)
    with pytest.raises(InvalidOrderError):
        flash_sale_service.execute_flash_sale_purchase(
            customer.id, "ip-edge", invalid_items
        )

    product = flash_sale_service.get_product_detail("SKU-ITEM")
    assert product["stock"] == 5
    assert (
        len(mongo_repo.query_audit_events(event_type=AuditEventType.ORDER_REJECTED))
        == 1
    )


def test_flash_sale_prevents_overselling_and_restock_invalidates_cache(
    sql_repo: SqlRepository,
    mongo_repo: MongoRepository,
    product_cache: ProductCacheService,
    flash_sale_service: FlashSaleService,
) -> None:
    customer_1 = sql_repo.create_customer("juan123@example.com", "Joe Doe")
    customer_2 = sql_repo.create_customer("matias123@example.com", "Matias Doe")
    customer_3 = sql_repo.create_customer("jorge123@example.com", "Jorge Doe")
    sql_repo.create_product(
        "SKU-LIMITED", name="Nike UpTempo", price=Decimal("100.00"), stock=2
    )
    flash_sale_service.execute_flash_sale_purchase(
        customer_1.id, "ip-user-1", [OrderItemRequest("SKU-LIMITED", 1)]
    )
    flash_sale_service.execute_flash_sale_purchase(
        customer_2.id, "ip-user-2", [OrderItemRequest("SKU-LIMITED", 1)]
    )
    with pytest.raises(OutOfStockError):
        flash_sale_service.execute_flash_sale_purchase(
            customer_3.id, "ip-user-3", [OrderItemRequest("SKU-LIMITED", 1)]
        )

    assert flash_sale_service.get_product_detail("SKU-LIMITED")["stock"] == 0

    flash_sale_service.update_inventory_and_invalidate(
        "SKU-LIMITED", price=Decimal("120.00"), stock=5
    )
    assert product_cache.get_product_view("SKU-LIMITED") is None
    assert (
        len(
            mongo_repo.query_audit_events(
                event_type=AuditEventType.PRICE_UPDATED, sku="SKU-LIMITED"
            )
        )
        == 1
    )
    assert (
        len(
            mongo_repo.query_audit_events(
                event_type=AuditEventType.STOCK_UPDATED, sku="SKU-LIMITED"
            )
        )
        == 1
    )
    product = flash_sale_service.get_product_detail("SKU-LIMITED")
    assert product["price"] == "120.00"
    assert product["stock"] == 5


def test_cli_demo_runs_end_to_end(capsys: pytest.CaptureFixture[str]) -> None:
    run_flash_sale(max_requests=2)
    captured = capsys.readouterr()
    assert "999.98" in captured.out
    assert "SKU-PS5" in captured.out
    assert "El total de eventos registrados es: 3" in captured.out
    assert captured.err == ""
