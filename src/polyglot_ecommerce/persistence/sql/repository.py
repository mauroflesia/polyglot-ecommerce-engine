from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from polyglot_ecommerce.domain.enums import OrderStatus
from polyglot_ecommerce.domain.exceptions import (
    CustomerNotFoundError,
    InvalidOrderError,
    OutOfStockError,
    ProductNotFoundError,
)
from polyglot_ecommerce.persistence.sql.models import (
    Customer,
    Order,
    OrderItem,
    ProductInventory,
)


@dataclass(frozen=True)
class OrderItemRequest:
    sku: str
    quantity: int


class SqlRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create_customer(self, email: str, full_name: str) -> Customer:
        customer = Customer(email=email, full_name=full_name)
        self._session.add(customer)
        self._session.commit()
        return customer

    def get_customer_by_id(self, customer_id: int) -> Customer | None:
        return self._session.get(Customer, customer_id)

    def get_customer_by_email(self, customer_email: str) -> Customer | None:
        stmt = select(Customer).where(Customer.email == customer_email)
        return self._session.scalar(stmt)

    def get_product_by_sku(self, sku: str) -> ProductInventory | None:
        stmt = select(ProductInventory).where(ProductInventory.sku == sku)
        return self._session.scalar(stmt)

    def create_product(
        self, sku: str, name: str, price: Decimal, stock: int
    ) -> ProductInventory:
        if price <= 0:
            raise ValueError("El precio debe ser mayor a 0")

        if stock < 0:
            raise ValueError("El stock del producto debe ser mayor a 0")

        product = ProductInventory(sku=sku, price=price, name=name, stock=stock)
        self._session.add(product)
        self._session.commit()
        return product

    def update_product_inventory(
        self, sku: str, price: Decimal | None = None, stock: int | None = None
    ) -> ProductInventory:
        product = self.get_product_by_sku(sku)

        if product is None:
            raise ProductNotFoundError("El producto no existe")

        if price is not None:
            if price <= Decimal("0"):
                raise ValueError("El precio debe ser mayor a 0")
            product.price = price

        if stock is not None:
            if stock < 0:
                raise ValueError("El stock del producto debe ser mayor a 0")
            product.stock = stock

        self._session.commit()
        return product

    def get_customer_orders(self, customer_id: int) -> list[Order]:
        customer = self.get_customer_by_id(customer_id)
        if customer is None:
            raise CustomerNotFoundError("El cliente no existe")

        stmt = (
            select(Order)
            .where(Order.customer_id == customer_id)
            .options(selectinload(Order.items).selectinload(OrderItem.product))
            .order_by(Order.id.desc())
        )
        return list(self._session.scalars(stmt).all())

    def create_order_atomic(
        self, customer_id: int, items: Sequence[OrderItemRequest]
    ) -> Order:
        if not items or any(item.quantity <= 0 for item in items):
            raise InvalidOrderError("La orden es invalida")

        try:
            customer = self.get_customer_by_id(customer_id)
            if customer is None:
                raise CustomerNotFoundError("El cliente no existe")
            total_amount = Decimal("0.00")
            order_items: list[OrderItem] = []
            for item in items:
                stmt = (
                    select(ProductInventory)
                    .where(ProductInventory.sku == item.sku)
                    .with_for_update()
                )
                product = self._session.scalar(stmt)
                if product is None:
                    raise ProductNotFoundError("El producto no existe")
                if product.stock < item.quantity:
                    raise OutOfStockError("El producto no tiene stock suficiente")
                product.stock -= item.quantity
                total_amount += product.price * item.quantity
                order_items.append(
                    OrderItem(
                        product_id=product.id,
                        quantity=item.quantity,
                        unit_price=product.price,
                    )
                )
            order = Order(
                customer_id=customer_id,
                status=OrderStatus.CONFIRMED,
                total_amount=total_amount,
                items=order_items,
            )
            self._session.add(order)
            self._session.commit()
            return order
        except Exception:
            self._session.rollback()
            raise
