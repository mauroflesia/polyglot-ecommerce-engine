from collections.abc import Iterator
from typing import Any

import fakeredis
import mongomock
import pytest
import redis
from pymongo.database import Database
from sqlalchemy.orm import Session

from polyglot_ecommerce.persistence.cache.product_cache import ProductCacheService
from polyglot_ecommerce.persistence.cache.rate_limiter import RateLimiter
from polyglot_ecommerce.persistence.nosql.mongo_repository import MongoRepository
from polyglot_ecommerce.persistence.sql.database import (
    create_db_engine,
    create_session_factory,
)
from polyglot_ecommerce.persistence.sql.models import Base
from polyglot_ecommerce.persistence.sql.repository import SqlRepository
from polyglot_ecommerce.services.flash_sale_service import FlashSaleService


@pytest.fixture
def sql_session() -> Iterator[Session]:
    engine = create_db_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)
    with session_factory() as session:
        yield session
    engine.dispose()


@pytest.fixture
def sql_repo(sql_session: Session) -> SqlRepository:
    return SqlRepository(sql_session)


@pytest.fixture
def mongo_repo() -> Iterator[MongoRepository]:
    client: Any = mongomock.MongoClient()
    db: Database[dict[str, Any]] = client["test_ecommerce"]
    yield MongoRepository(db)
    client.close()


@pytest.fixture
def redis_client() -> Iterator[redis.Redis]:
    client = fakeredis.FakeRedis(decode_responses=True)
    yield client
    client.close()


@pytest.fixture
def product_cache(redis_client: redis.Redis) -> ProductCacheService:
    return ProductCacheService(redis_client, ttl_seconds=60)


@pytest.fixture
def rate_limiter(redis_client: redis.Redis) -> RateLimiter:
    return RateLimiter(redis_client, max_requests=3, window_seconds=60)


@pytest.fixture
def flash_sale_service(
    sql_repo: SqlRepository,
    mongo_repo: MongoRepository,
    product_cache: ProductCacheService,
    rate_limiter: RateLimiter,
) -> FlashSaleService:
    return FlashSaleService(sql_repo, mongo_repo, product_cache, rate_limiter)
