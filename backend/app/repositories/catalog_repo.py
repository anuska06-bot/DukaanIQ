from decimal import Decimal
from typing import List, Optional

from sqlalchemy import desc, func, or_, select
from sqlalchemy.orm import Session

from app.db.models import Customer, Product, StockMovement


class ProductRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, shop_id: str, product_id: str) -> Optional[Product]:
        return self.db.scalar(
            select(Product).where(Product.shop_id == shop_id, Product.id == product_id)
        )

    def get_by_name_en(self, shop_id: str, name_en: str) -> Optional[Product]:
        return self.db.scalar(
            select(Product).where(Product.shop_id == shop_id, Product.name_en == name_en)
        )

    def list_active(
        self,
        shop_id: str,
        search: Optional[str] = None,
        category: Optional[str] = None,
        low_stock: bool = False,
    ) -> List[Product]:
        stmt = select(Product).where(Product.shop_id == shop_id, Product.is_active.is_(True))
        if category:
            stmt = stmt.where(Product.category == category)
        if low_stock:
            stmt = stmt.where(Product.stock_qty <= Product.min_threshold)
        if search:
            like = f"%{search.strip()}%"
            stmt = stmt.where(
                or_(
                    Product.name_en.ilike(like),
                    Product.name_hi.ilike(like),
                    Product.name_bn.ilike(like),
                    Product.name_hinglish.ilike(like),
                    Product.name_benglish.ilike(like),
                )
            )
        stmt = stmt.order_by(Product.name_en.asc())
        return list(self.db.scalars(stmt).all())

    def create(self, product: Product) -> Product:
        self.db.add(product)
        self.db.flush()
        return product

    def add_movement(self, movement: StockMovement) -> StockMovement:
        self.db.add(movement)
        self.db.flush()
        return movement

    def sum_movements(self, shop_id: str, product_id: str) -> Decimal:
        val = self.db.scalar(
            select(func.coalesce(func.sum(StockMovement.delta_qty), 0)).where(
                StockMovement.shop_id == shop_id,
                StockMovement.product_id == product_id,
            )
        )
        return Decimal(str(val or 0))

    def list_movements(self, shop_id: str, product_id: str, limit: int = 50) -> List[StockMovement]:
        stmt = (
            select(StockMovement)
            .where(StockMovement.shop_id == shop_id, StockMovement.product_id == product_id)
            .order_by(desc(StockMovement.created_at))
            .limit(limit)
        )
        return list(self.db.scalars(stmt).all())


class CustomerRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, shop_id: str, customer_id: str) -> Optional[Customer]:
        return self.db.scalar(
            select(Customer).where(Customer.shop_id == shop_id, Customer.id == customer_id)
        )

    def get_by_name(self, shop_id: str, name: str) -> Optional[Customer]:
        return self.db.scalar(
            select(Customer).where(Customer.shop_id == shop_id, Customer.name == name)
        )

    def list_active(self, shop_id: str, search: Optional[str] = None) -> List[Customer]:
        stmt = select(Customer).where(Customer.shop_id == shop_id, Customer.is_active.is_(True))
        if search:
            like = f"%{search.strip()}%"
            stmt = stmt.where(
                or_(
                    Customer.name.ilike(like),
                    Customer.normalized_name.ilike(like),
                    Customer.phone.ilike(like),
                )
            )
        stmt = stmt.order_by(Customer.name.asc())
        return list(self.db.scalars(stmt).all())

    def create(self, customer: Customer) -> Customer:
        self.db.add(customer)
        self.db.flush()
        return customer
