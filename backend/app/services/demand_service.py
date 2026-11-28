from collections import defaultdict
from typing import Any, Dict, List, Optional

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.security import utcnow
from app.db.models import MissedDemand, Seller
from app.events.bus import event_bus
from app.repositories.shop_repo import AuditRepository
from app.schemas.domain import MissedDemandCreate, MissedDemandResolveRequest, SellerCreate
from app.utils.fuzzy import normalize_name, similarity_score


class DemandService:
    """Manages seller/distributor profiles and out-of-stock missed-demand logs."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.audit = AuditRepository(db)

    # ---- Sellers ----
    def list_sellers(self, shop_id: str) -> List[Dict[str, Any]]:
        rows = list(
            self.db.scalars(
                select(Seller)
                .where(Seller.shop_id == shop_id, Seller.is_active.is_(True))
                .order_by(Seller.name.asc())
            ).all()
        )
        return [self.serialize_seller(s) for s in rows]

    def create_seller(self, shop_id: str, user_id: str, req: SellerCreate) -> Dict[str, Any]:
        name = req.name.strip()
        existing = self.db.scalar(
            select(Seller).where(Seller.shop_id == shop_id, Seller.name == name)
        )
        if existing and existing.is_active:
            raise AppError(
                code="SELLER_EXISTS",
                status_code=409,
                message_en="A seller with this name already exists.",
                message_hi="Is naam ka seller pehle se maujood hai.",
                message_bn="এই নামের একজন বিক্রেতা ইতিমধ্যেই রয়েছেন।",
            )
        seller = Seller(
            shop_id=shop_id,
            name=name,
            phone=req.phone.strip() if req.phone else None,
            brands=[b.strip() for b in req.brands if b.strip()],
            product_categories=[c.strip() for c in req.product_categories if c.strip()],
        )
        self.db.add(seller)
        self.db.flush()
        after = self.serialize_seller(seller)
        self.audit.add(shop_id, user_id, "CREATE_SELLER", "seller", seller.id, None, after)
        self.db.commit()
        return after

    # ---- Missed Demands ----
    def log_missed_demand(
        self,
        shop_id: str,
        user_id: str,
        req: MissedDemandCreate,
    ) -> Dict[str, Any]:
        clean_name = req.product_name.strip()
        norm = normalize_name(clean_name)
        entry = MissedDemand(
            shop_id=shop_id,
            product_name=clean_name,
            normalized_name=norm,
            brand=req.brand.strip() if req.brand else None,
            category=req.category.strip() if req.category else None,
            customer_name=req.customer_name.strip() if req.customer_name else None,
            source=req.source,
            requested_at=req.requested_at or utcnow(),
            status="OPEN",
        )
        self.db.add(entry)
        self.db.flush()
        after = self.serialize_demand(entry)
        self.audit.add(shop_id, user_id, "LOG_MISSED_DEMAND", "missed_demand", entry.id, None, after)
        self.db.commit()
        event_bus.publish(shop_id, "demand:logged", {"product_name": clean_name})

        summary = self._build_summary_for_norm(shop_id, norm)
        return {"entry": after, "summary": summary}

    def list_missed_demands(self, shop_id: str, status: Optional[str] = "OPEN") -> Dict[str, Any]:
        stmt = select(MissedDemand).where(MissedDemand.shop_id == shop_id)
        if status:
            stmt = stmt.where(MissedDemand.status == status)
        stmt = stmt.order_by(desc(MissedDemand.requested_at))
        rows = list(self.db.scalars(stmt).all())

        sellers = list(
            self.db.scalars(
                select(Seller).where(Seller.shop_id == shop_id, Seller.is_active.is_(True))
            ).all()
        )
        recommendations = self._aggregate_recommendations(rows, sellers)
        return {
            "logs": [self.serialize_demand(r) for r in rows],
            "recommendations": recommendations,
        }

    def resolve_missed_demand(
        self,
        shop_id: str,
        user_id: str,
        demand_id: str,
        req: MissedDemandResolveRequest,
    ) -> Dict[str, Any]:
        row = self.db.scalar(
            select(MissedDemand).where(MissedDemand.shop_id == shop_id, MissedDemand.id == demand_id)
        )
        if row is None:
            raise AppError(
                code="DEMAND_NOT_FOUND",
                status_code=404,
                message_en="Missed demand entry not found.",
                message_hi="Yeh entry nahi mili.",
                message_bn="এই এন্ট্রিটি পাওয়া যায়নি।",
            )
        # Resolve all open entries with the same normalized product name when stocked
        open_same = list(
            self.db.scalars(
                select(MissedDemand).where(
                    MissedDemand.shop_id == shop_id,
                    MissedDemand.normalized_name == row.normalized_name,
                    MissedDemand.status == "OPEN",
                )
            ).all()
        )
        for item in open_same:
            item.status = req.status
        self.audit.add(shop_id, user_id, "RESOLVE_MISSED_DEMAND", "missed_demand", row.id, {"status": "OPEN"}, {"status": req.status, "count": len(open_same)})
        self.db.commit()
        return {"resolved_count": len(open_same), "status": req.status, "product_name": row.product_name}

    def _build_summary_for_norm(self, shop_id: str, norm_name: str) -> Dict[str, Any]:
        rows = list(
            self.db.scalars(
                select(MissedDemand)
                .where(
                    MissedDemand.shop_id == shop_id,
                    MissedDemand.normalized_name == norm_name,
                    MissedDemand.status == "OPEN",
                )
                .order_by(desc(MissedDemand.requested_at))
            ).all()
        )
        sellers = list(
            self.db.scalars(
                select(Seller).where(Seller.shop_id == shop_id, Seller.is_active.is_(True))
            ).all()
        )
        recs = self._aggregate_recommendations(rows, sellers)
        return recs[0] if recs else {"product_name": norm_name, "request_count": len(rows), "matched_sellers": []}

    def _aggregate_recommendations(
        self,
        rows: List[MissedDemand],
        sellers: List[Seller],
    ) -> List[Dict[str, Any]]:
        grouped: Dict[str, List[MissedDemand]] = defaultdict(list)
        for r in rows:
            grouped[r.normalized_name].append(r)

        recs: List[Dict[str, Any]] = []
        for norm, items in grouped.items():
            items.sort(key=lambda x: x.requested_at, reverse=True)
            latest = items[0]
            matched_sellers = self._match_sellers(latest.product_name, latest.brand, latest.category, sellers)
            recs.append({
                "id": latest.id,
                "product_name": latest.product_name,
                "brand": latest.brand,
                "category": latest.category,
                "request_count": len(items),
                "last_requested_at": latest.requested_at.isoformat() if latest.requested_at else None,
                "timestamps": [i.requested_at.isoformat() for i in items if i.requested_at],
                "matched_sellers": matched_sellers,
                "recommendation": (
                    f"{latest.product_name} was requested {len(items)} time(s). "
                    + (
                        f"Order from {matched_sellers[0]['name']} ({', '.join(matched_sellers[0]['brands'][:3])})."
                        if matched_sellers
                        else "Consider stocking this item so customers don't go to another shop."
                    )
                ),
            })

        recs.sort(key=lambda x: (x["request_count"], x["last_requested_at"] or ""), reverse=True)
        return recs

    @staticmethod
    def _match_sellers(
        product_name: str,
        brand: Optional[str],
        category: Optional[str],
        sellers: List[Seller],
    ) -> List[Dict[str, Any]]:
        tokens = {t.lower() for t in product_name.split() if len(t) >= 3}
        if brand:
            tokens.add(brand.lower())
        if category:
            tokens.add(category.lower())

        scored: List[tuple[Seller, float]] = []
        for s in sellers:
            haystack = [*(s.brands or []), *(s.product_categories or [])]
            best = 0.0
            for term in haystack:
                tl = term.lower()
                if any(tok in tl or tl in tok for tok in tokens):
                    best = max(best, 95.0)
                else:
                    best = max(best, similarity_score(product_name, term))
                    if brand:
                        best = max(best, similarity_score(brand, term))
                    if category:
                        best = max(best, similarity_score(category, term))
            if best >= 55.0:
                scored.append((s, best))

        scored.sort(key=lambda x: x[1], reverse=True)
        return [
            {
                "id": s.id,
                "name": s.name,
                "phone": s.phone,
                "brands": s.brands or [],
                "product_categories": s.product_categories or [],
                "match_score": round(score, 1),
            }
            for s, score in scored[:3]
        ]

    @staticmethod
    def serialize_seller(s: Seller) -> Dict[str, Any]:
        return {
            "id": s.id,
            "name": s.name,
            "phone": s.phone,
            "brands": s.brands or [],
            "product_categories": s.product_categories or [],
            "created_at": s.created_at.isoformat() if s.created_at else None,
        }

    @staticmethod
    def serialize_demand(d: MissedDemand) -> Dict[str, Any]:
        return {
            "id": d.id,
            "product_name": d.product_name,
            "brand": d.brand,
            "category": d.category,
            "customer_name": d.customer_name,
            "source": d.source,
            "status": d.status,
            "requested_at": d.requested_at.isoformat() if d.requested_at else None,
        }
