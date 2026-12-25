from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import event
from sqlalchemy.orm import Session

from polyglot_ecommerce.domain.enums import OrderStatus
from polyglot_ecommerce.domain.exceptions import OutOfStockError
from polyglot_ecommerce.persistence.sql.repository import (
    OrderItemRequest,
    SqlRepository,
)


def test_create_order_atomic_deducts_stock_and_freezes_unit_price(
    sql_repo: SqlRepository,
) -> None:
    customer = sql_repo.create_customer("hi123@example.com", "Joe Doe")
    sql_repo.create_product(
        sku="SKU-LAPTOP", name="Laptop", price=Decimal("1000.00"), stock=10
    )
    order = sql_repo.create_order_atomic(
        customer.id, [OrderItemRequest(sku="SKU-LAPTOP", quantity=2)]
    )
    updated_product = sql_repo.update_product_inventory(
        sku="SKU-LAPTOP", price=Decimal("1500.00")
    )
    assert order.status == OrderStatus.CONFIRMED
    assert order.total_amount == Decimal("2000.00")
    assert updated_product.stock == 8
    assert order.items[0].unit_price == Decimal("1000.00")


def test_create_order_atomic_rolls_back_when_second_item_is_out_of_stock(
    sql_repo: SqlRepository,
) -> None:
    customer = sql_repo.create_customer("hola123@example.com", "Joe Doe")
    sql_repo.create_product(
        sku="SKU-A", name="Laptop", price=Decimal("1400.00"), stock=5
    )
    sql_repo.create_product(sku="SKU-B", name="TV", price=Decimal("5000.00"), stock=1)
    with pytest.raises(OutOfStockError):
        sql_repo.create_order_atomic(
            customer.id,
            [
                OrderItemRequest(sku="SKU-A", quantity=2),
                OrderItemRequest(sku="SKU-B", quantity=5),
            ],
        )
    product_a = sql_repo.get_product_by_sku("SKU-A")
    assert product_a is not None
    assert product_a.stock == 5
    assert sql_repo.get_customer_orders(customer.id) == []


def test_get_customer_orders_uses_eager_loading_without_n_plus_1(
    sql_repo: SqlRepository, sql_session: Session
) -> None:
    customer = sql_repo.create_customer("juan123@example.com", "Joe Doe")
    customer_id = customer.id
    sql_repo.create_product(
        sku="SKU-1", name="Laptop", price=Decimal("1400.00"), stock=50
    )
    sql_repo.create_product(sku="SKU-2", name="TV", price=Decimal("5000.00"), stock=50)

    for _ in range(5):
        sql_repo.create_order_atomic(
            customer_id,
            [
                OrderItemRequest(sku="SKU-1", quantity=1),
                OrderItemRequest(sku="SKU-2", quantity=1),
            ],
        )
    sql_session.expunge_all()

    executed_queries: list[str] = []

    def _count_query(
        _conn: Any,
        _cursor: Any,
        statement: str,
        _params: Any,
        _context: Any,
        _executemany: bool,
    ) -> None:
        executed_queries.append(statement)

    event.listen(sql_session.get_bind(), "before_cursor_execute", _count_query)

    orders = sql_repo.get_customer_orders(customer_id)
    loaded_skus = [item.product.sku for order in orders for item in order.items]
    assert len(orders) == 5
    assert len(loaded_skus) == 10
    assert len(executed_queries) == 4
