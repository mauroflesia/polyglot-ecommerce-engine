from collections.abc import Iterator

import pytest
from sqlalchemy.orm import Session

from polyglot_ecommerce.persistence.sql.database import (
    create_db_engine,
    create_session_factory,
)
from polyglot_ecommerce.persistence.sql.models import Base
from polyglot_ecommerce.persistence.sql.repository import SqlRepository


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
