from datetime import datetime, timezone
from typing import Any

from pymongo.collection import Collection
from pymongo.database import Database

from polyglot_ecommerce.domain.enums import AuditEventType
from polyglot_ecommerce.domain.exceptions import ProductNotFoundError


class MongoRepository:
    def __init__(self, db: Database[dict[str, Any]]) -> None:
        self._specs: Collection[dict[str, Any]] = db["product_specs"]
        self._specs.create_index("sku", unique=True)
        self._audit_events: Collection[dict[str, Any]] = db["audit_events"]
        self._audit_events.create_index("event_type")
        self._audit_events.create_index("created_at")

    def get_product_specs(self, sku: str) -> dict[str, Any] | None:
        return self._specs.find_one({"sku": sku}, {"_id": 0})

    def upsert_product_specs(
        self, sku: str, category: str, attributes: dict[str, Any]
    ) -> dict[str, Any]:
        document: dict[str, Any] = {
            "sku": sku,
            "category": category,
            "attributes": attributes,
            "updated_at": datetime.now(timezone.utc),
        }
        self._specs.update_one({"sku": sku}, {"$set": document}, upsert=True)
        return document

    def update_product_specs_partial(
        self, sku: str, partial_attributes: dict[str, Any]
    ) -> dict[str, Any]:
        if not partial_attributes:
            raise ValueError("El valor es invalido.")
        update_fields: dict[str, Any] = {
            f"attributes.{k}": v for k, v in partial_attributes.items()
        }
        update_fields["updated_at"] = datetime.now(timezone.utc)
        result = self._specs.update_one({"sku": sku}, {"$set": update_fields})
        if result.matched_count == 0:
            raise ProductNotFoundError("El producto no existe.")

        updated = self.get_product_specs(sku)
        if updated is None:
            raise ProductNotFoundError("El producto no existe.")

        return updated

    def record_audit_event(
        self,
        event_type: AuditEventType,
        payload: dict[str, Any],
        sku: str | None = None,
        created_at: datetime | None = None,
    ) -> dict[str, Any]:
        event: dict[str, Any] = {
            "event_type": event_type.value,
            "sku": sku,
            "payload": payload,
            "created_at": created_at or datetime.now(timezone.utc),
        }
        self._audit_events.insert_one(dict(event))
        return event

    def query_audit_events(
        self,
        event_type: AuditEventType | None = None,
        sku: str | None = None,
        since: datetime | None = None,
    ) -> list[dict[str, Any]]:
        query_filter: dict[str, Any] = {}

        if event_type is not None:
            query_filter["event_type"] = event_type.value

        if sku is not None:
            query_filter["sku"] = sku

        if since is not None:
            query_filter["created_at"] = {"$gte": since}

        return list(
            self._audit_events.find(query_filter, {"_id": 0}).sort("created_at", -1)
        )
