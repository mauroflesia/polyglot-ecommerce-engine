from collections.abc import Sequence
from decimal import Decimal
from typing import Any

from polyglot_ecommerce.domain.enums import AuditEventType
from polyglot_ecommerce.domain.exceptions import (
    EcommerceDomainError,
    ProductNotFoundError,
    RateLimitExceededError,
)
from polyglot_ecommerce.persistence.cache.product_cache import ProductCacheService
from polyglot_ecommerce.persistence.cache.rate_limiter import RateLimiter
from polyglot_ecommerce.persistence.nosql.mongo_repository import MongoRepository
from polyglot_ecommerce.persistence.sql.models import Order, ProductInventory
from polyglot_ecommerce.persistence.sql.repository import (
    OrderItemRequest,
    SqlRepository,
)


class FlashSaleService:
    def __init__(
        self,
        sql_repo: SqlRepository,
        mongo_repo: MongoRepository,
        product_cache: ProductCacheService,
        rate_limiter: RateLimiter,
    ) -> None:
        self._sql_repo = sql_repo
        self._mongo_repo = mongo_repo
        self._product_cache = product_cache
        self._rate_limiter = rate_limiter

    def get_product_detail(self, sku: str) -> dict[str, Any]:
        view = self._product_cache.get_product_view(sku)
        if view is not None:
            return view

        product = self._sql_repo.get_product_by_sku(sku)
        if product is None:
            raise ProductNotFoundError("El producto no existe")
        specs = self._mongo_repo.get_product_specs(sku)
        product_view: dict[str, Any] = {
            "sku": sku,
            "name": product.name,
            "price": str(product.price),
            "stock": product.stock,
            "specs": specs["attributes"] if specs is not None else {},
        }
        self._product_cache.set_product_view(sku, product_view)
        return product_view

    def update_inventory_and_invalidate(
        self, sku: str, *, price: Decimal | None = None, stock: int | None = None
    ) -> ProductInventory:
        product = self._sql_repo.update_product_inventory(sku, price=price, stock=stock)
        self._product_cache.invalidate_product(sku)
        if price is not None:
            self._mongo_repo.record_audit_event(
                AuditEventType.PRICE_UPDATED, {"new_price": str(product.price)}, sku=sku
            )

        if stock is not None:
            self._mongo_repo.record_audit_event(
                AuditEventType.STOCK_UPDATED, {"new_stock": product.stock}, sku=sku
            )
        return product

    def execute_flash_sale_purchase(
        self, customer_id: int, client_key: str, items: Sequence[OrderItemRequest]
    ) -> Order:
        try:
            self._rate_limiter.check_and_consume(client_key)
        except RateLimitExceededError:
            self._mongo_repo.record_audit_event(
                AuditEventType.RATE_LIMITED,
                payload={"customer_id": customer_id, "client_key": client_key},
            )
            raise

        try:
            order = self._sql_repo.create_order_atomic(customer_id, items)
        except EcommerceDomainError as exc:
            self._mongo_repo.record_audit_event(
                AuditEventType.ORDER_REJECTED,
                payload={
                    "customer_id": customer_id,
                    "reason": str(exc),
                    "skus": [item.sku for item in items],
                },
            )
            raise

        for item in items:
            self._product_cache.invalidate_product(item.sku)

        self._mongo_repo.record_audit_event(
            AuditEventType.ORDER_CONFIRMED,
            payload={
                "order_id": order.id,
                "customer_id": customer_id,
                "total_amount": str(order.total_amount),
                "skus": [item.sku for item in items],
            },
            sku=items[0].sku if len(items) == 1 else None,
        )

        return order
