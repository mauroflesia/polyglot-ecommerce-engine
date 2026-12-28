import argparse
from decimal import Decimal
from typing import Any

import fakeredis
import mongomock
from pymongo.database import Database

from polyglot_ecommerce.domain.exceptions import OutOfStockError, RateLimitExceededError
from polyglot_ecommerce.persistence.cache.product_cache import ProductCacheService
from polyglot_ecommerce.persistence.cache.rate_limiter import RateLimiter
from polyglot_ecommerce.persistence.nosql.mongo_repository import MongoRepository
from polyglot_ecommerce.persistence.sql.database import (
    create_db_engine,
    create_session_factory,
)
from polyglot_ecommerce.persistence.sql.models import Base
from polyglot_ecommerce.persistence.sql.repository import (
    OrderItemRequest,
    SqlRepository,
)
from polyglot_ecommerce.services.flash_sale_service import FlashSaleService


def run_flash_sale(max_requests: int = 2) -> None:
    engine = create_db_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)
    mongo_client: Any = mongomock.MongoClient()
    mongo_db: Database[dict[str, Any]] = mongo_client["demo_ecommerce"]
    redis_client = fakeredis.FakeRedis(decode_responses=True)
    with session_factory() as session:
        sql_repo = SqlRepository(session)
        mongo_repo = MongoRepository(mongo_db)
        cache = ProductCacheService(redis_client, ttl_seconds=300)
        limiter = RateLimiter(
            redis_client, max_requests=max_requests, window_seconds=60
        )
        customer = sql_repo.create_customer("juan123@example", "Joe Doe")
        sql_repo.create_product(
            "SKU-PS5", "PlayStation 5", price=Decimal("499.99"), stock=3
        )
        service = FlashSaleService(sql_repo, mongo_repo, cache, limiter)
        service.get_product_detail("SKU-PS5")
        order = service.execute_flash_sale_purchase(
            customer.id, "id-1", [OrderItemRequest("SKU-PS5", 2)]
        )
        cached_view = cache.get_product_view("SKU-PS5")
        print(f"ID: {order.id} Total: {order.total_amount} Producto: {cached_view}")

        try:
            service.execute_flash_sale_purchase(
                customer.id, "id-1", [OrderItemRequest("SKU-PS5", 5)]
            )
        except OutOfStockError as exc:
            print(exc)

        try:
            service.execute_flash_sale_purchase(
                customer.id, "id-1", [OrderItemRequest("SKU-PS5", 1)]
            )
        except RateLimitExceededError as exc:
            total_events = len(mongo_repo.query_audit_events())
            print(f"El total de eventos registrados es: {total_events} Error: {exc}")
            print(service.get_product_detail("SKU-PS5"))
    redis_client.close()
    mongo_client.close()
    engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Polyglot Flash-Sale Engine Demo")
    parser.add_argument("--max-requests", type=int, default=2)
    args = parser.parse_args()
    run_flash_sale(max_requests=args.max_requests)


if __name__ == "__main__":
    main()
