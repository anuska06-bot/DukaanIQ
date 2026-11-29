from datetime import timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.money import format_inr, paise_to_rupees, quantize_qty
from app.core.rate_limit import rate_limiter
from app.core.security import expiry_after, utcnow
from app.db.models import Customer, PendingAction, StockMovement, Transaction
from app.events.bus import event_bus
from app.integrations.gemini import VoiceIntentSchema, gemini_client
from app.repositories.catalog_repo import CustomerRepository, ProductRepository
from app.repositories.shop_repo import AuditRepository, ChatRepository, PendingActionRepository
from app.schemas.domain import (
    MissedDemandCreate,
    OfferCompareRequest,
    PendingActionChooseRequest,
    PendingActionConfirmRequest,
    SaleCreateRequest,
    SaleItemInput,
    UdharCreateRequest,
    UdharRepaymentRequest,
)
from app.services.demand_service import DemandService
from app.services.expiry_service import ExpiryRescueService
from app.services.ledger_service import LedgerService
from app.utils.project_knowledge import resolve_project_knowledge
from app.services.supplier_service import SupplierDiscoveryService
from app.utils.fuzzy import match_best, normalize_name

WRITE_INTENTS = {"RECORD_SALE", "ADD_STOCK", "ADD_UDHAR", "RECEIVE_PAYMENT", "PURCHASE_EXPENSE"}


def _as_utc(dt):
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


class VoiceService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.pending_repo = PendingActionRepository(db)
        self.chat_repo = ChatRepository(db)
        self.products = ProductRepository(db)
        self.customers = CustomerRepository(db)
        self.audit = AuditRepository(db)
        self.ledger = LedgerService(db)

    def transcribe_audio(self, shop_id: str, audio_bytes: bytes, mime_type: str) -> Dict[str, Any]:
        rate_limiter.check("voice_ai", shop_id, max_requests=30, window_seconds=60)
        res = gemini_client.transcribe_audio(audio_bytes, mime_type)
        return res.model_dump()

    def _build_shop_context(self, shop_id: str) -> Dict[str, Any]:
        """Collect a compact, real-time shop snapshot to ground LLM responses in live DB state."""
        summary = self.ledger.get_dashboard_summary(shop_id)
        khata = self.ledger.get_khata_summary(shop_id)
        prods = self.products.list_active(shop_id)
        low_prods = [p for p in prods if Decimal(str(p.stock_qty)) <= Decimal(str(p.min_threshold))]
        custs = self.customers.list_active(shop_id)
        missed = DemandService(self.db).list_missed_demands(shop_id, status="OPEN")
        exp_dash = ExpiryRescueService(self.db).get_expiry_dashboard(shop_id, days=15)
        sup_res = SupplierDiscoveryService(self.db).search_nearby(shop_id)
        return {
            "today_sales": format_inr(summary["today_sales_paise"]),
            "upi_today": format_inr(summary["upi_today_paise"]),
            "profit_today": format_inr(summary["profit_today_paise"]) if summary["profit_today_paise"] is not None else "unavailable",
            "total_pending_udhar": format_inr(khata["total_baki_paise"]),
            "customers_with_baki": khata["customers_with_baki"],
            "active_products_count": len(prods),
            "sample_products": [
                {"name": p.name_en, "stock": str(p.stock_qty), "unit": p.unit, "price": format_inr(p.selling_price_paise)}
                for p in prods[:12]
            ],
            "low_stock_items": [p.name_en for p in low_prods[:8]],
            "customers": [c.name for c in custs[:12]],
            "open_missed_demands": [
                {"product": r["product_name"], "requests": r["request_count"]}
                for r in (missed.get("recommendations") or [])[:8]
            ],
            "expiring_soon": [
                {"product": b["product_name"], "qty": b["qty_remaining"], "days_left": b["days_remaining"]}
                for b in (exp_dash.get("expiring_soon") or [])[:6]
            ],
            "nearby_suppliers_count": sup_res.get("count", 0),
        }

    def interpret(
        self,
        shop_id: str,
        user_id: str,
        text: str,
        language: str = "auto",
        source: str = "voice",
    ) -> Dict[str, Any]:
        rate_limiter.check("voice_ai", shop_id, max_requests=30, window_seconds=60)
        shop_context = self._build_shop_context(shop_id)
        recent_rows = self.chat_repo.list_recent(shop_id, limit=6)
        conv_hist = [{"role": r.role, "text": r.text} for r in recent_rows]
        parsed: VoiceIntentSchema = gemini_client.parse_intent(
            text, language, shop_context=shop_context, conversation_history=conv_hist
        )
        reply_lang = parsed.language if parsed.language and parsed.language != "auto" else "en"

        if parsed.intent in WRITE_INTENTS:
            return self._build_pending_action(shop_id, parsed, text, source)

        if parsed.intent == "LOG_MISSED_DEMAND":
            prod_name = parsed.items[0].product_name if parsed.items else text.strip()
            demand_src = source if source in ("voice", "ai_chat") else "manual"
            res = DemandService(self.db).log_missed_demand(
                shop_id,
                user_id,
                MissedDemandCreate(
                    product_name=prod_name,
                    customer_name=parsed.customer_name,
                    source=demand_src,
                ),
            )
            summary = res["summary"]
            return {
                "mode": "executed",
                "intent": "LOG_MISSED_DEMAND",
                "language": reply_lang,
                "reply_text": summary.get("recommendation", f"Logged missed demand for {prod_name}."),
                "data": res,
                "ai_used": parsed.ai_used,
            }

        if parsed.intent == "UNDO_LAST":
            try:
                res = self.ledger.undo_last(shop_id, user_id)
                return {
                    "mode": "executed",
                    "intent": "UNDO_LAST",
                    "language": reply_lang,
                    "reply_text": "Last transaction has been undone.",
                    "data": res,
                    "ai_used": parsed.ai_used,
                }
            except AppError as err:
                return {
                    "mode": "answer",
                    "intent": "UNDO_LAST",
                    "language": reply_lang,
                    "reply_text": err.message_en,
                    "data": None,
                    "ai_used": parsed.ai_used,
                }

        return self._answer_read_intent(
            shop_id, parsed, reply_lang, raw_text=text, shop_context=shop_context, conversation_history=conv_hist
        )

    def _build_pending_action(
        self,
        shop_id: str,
        parsed: VoiceIntentSchema,
        raw_text: str,
        source: str,
    ) -> Dict[str, Any]:
        intent_dict: Dict[str, Any] = parsed.model_dump()
        intent_dict["raw_text"] = raw_text
        intent_dict["source"] = source

        ambiguities: List[str] = list(parsed.ambiguities or [])
        customer_candidates: List[Dict[str, Any]] = []
        matched_customer_id: Optional[str] = None

        if parsed.customer_name:
            all_custs = self.customers.list_active(shop_id)
            cm = match_best(parsed.customer_name, all_custs, lambda c: [c.name, c.phone or ""], min_score=55.0)
            if cm.best is not None:
                matched_customer_id = cm.best.id
                intent_dict["customer_id"] = cm.best.id
                intent_dict["customer_name"] = cm.best.name
            elif cm.candidates:
                ambiguities.append("customer_ambiguous")
                customer_candidates = [
                    {"id": c.id, "name": c.name, "score": round(s, 1)} for c, s in cm.candidates
                ]
            else:
                ambiguities.append("customer_not_found")

        resolved_items: List[Dict[str, Any]] = []
        product_candidates: List[Dict[str, Any]] = []
        if parsed.items:
            all_prods = self.products.list_active(shop_id)
            for item in parsed.items:
                pm = match_best(
                    item.product_name,
                    all_prods,
                    lambda p: [
                        p.name_en,
                        p.name_hi or "",
                        p.name_bn or "",
                        p.name_hinglish or "",
                        p.name_benglish or "",
                        *(p.aliases or []),
                    ],
                    min_score=55.0,
                )
                if pm.best is not None:
                    resolved_items.append({
                        "product_id": pm.best.id,
                        "product_name": pm.best.name_en,
                        "qty": item.qty,
                        "unit": pm.best.unit,
                        "selling_price_paise": pm.best.selling_price_paise,
                    })
                elif pm.candidates:
                    ambiguities.append(f"product_ambiguous:{item.product_name}")
                    product_candidates.extend([
                        {"id": p.id, "name": p.name_en, "score": round(s, 1)} for p, s in pm.candidates
                    ])
                else:
                    ambiguities.append(f"product_not_found:{item.product_name}")

        intent_dict["customer_id"] = matched_customer_id
        intent_dict["customer_candidates"] = customer_candidates
        intent_dict["resolved_items"] = resolved_items
        intent_dict["product_candidates"] = product_candidates
        intent_dict["ambiguities"] = ambiguities

        action = PendingAction(
            shop_id=shop_id,
            intent=intent_dict,
            status="PENDING",
            expires_at=expiry_after(900),
        )
        self.pending_repo.create(action)
        self.db.commit()

        return {
            "mode": "pending_confirmation",
            "intent": parsed.intent,
            "language": parsed.language,
            "reply_text": parsed.reply_text or "Please confirm this entry.",
            "pending_action": self.serialize_pending(action),
            "ai_used": parsed.ai_used,
        }

    def _answer_read_intent(
        self,
        shop_id: str,
        parsed: VoiceIntentSchema,
        lang: str,
        raw_text: str = "",
        shop_context: Optional[Dict[str, Any]] = None,
        conversation_history: Optional[List[Dict[str, str]]] = None,
    ) -> Dict[str, Any]:
        facts: Dict[str, Any] = {}
        norm_lang = lang if lang in ("en", "hi", "bn", "hinglish", "benglish") else "en"
        fallback = parsed.reply_text or "Here are the details."
        source_label = "From your shop data"

        if parsed.intent == "TODAY_SALES":
            summary = self.ledger.get_dashboard_summary(shop_id)
            ts = format_inr(summary["today_sales_paise"])
            cs = format_inr(summary["cash_today_paise"])
            us = format_inr(summary["upi_today_paise"])
            facts = {"today_sales": ts, "cash_today": cs, "upi_today": us}
            fallback = {
                "en": f"Today's total sales: {ts} (Cash: {cs}, UPI: {us}).",
                "hi": f"आज की कुल बिक्री {ts} है (नकद: {cs}, UPI: {us})।",
                "bn": f"আজকের মোট বিক্রি {ts} (নগদ: {cs}, UPI: {us})।",
                "hinglish": f"Aaj ki total bikri {ts} hai (Cash: {cs}, UPI: {us}).",
                "benglish": f"Aajke total bikri {ts} hoyeche (Cash: {cs}, UPI: {us}).",
            }[norm_lang]
        elif parsed.intent == "PROFIT_TODAY":
            summary = self.ledger.get_dashboard_summary(shop_id)
            p = summary["profit_today_paise"]
            p_str = format_inr(p) if p is not None else "unavailable"
            l_str = format_inr(summary["loss_today_paise"])
            facts = {"profit_today": p_str, "loss_today": l_str}
            fallback = {
                "en": f"Today's profit: {p_str}, loss: {l_str}.",
                "hi": f"आज का मुनाफा {p_str} और नुकसान {l_str} है।",
                "bn": f"আজকের লাভ {p_str} এবং ক্ষতি {l_str}।",
                "hinglish": f"Aaj ka profit {p_str} aur loss {l_str} hai.",
                "benglish": f"Aajke lav {p_str} ebong khoti {l_str}.",
            }[norm_lang]
        elif parsed.intent == "LOW_STOCK":
            restock = self.ledger.get_restock_items(shop_id, limit=4)
            facts = {"low_stock_items": [{"name": r["name_en"], "qty_left": r["qty_left"], "unit": r["unit"]} for r in restock]}
            names = ", ".join(f"{r['name_en']} ({r['qty_left']} {r['unit']})" for r in restock) or "none"
            fallback = {
                "en": f"Items to restock: {names}.",
                "hi": f"कम स्टॉक वाले सामान: {names}।",
                "bn": f"যে পণ্যগুলির স্টক কম আছে: {names}।",
                "hinglish": f"Low stock items: {names}.",
                "benglish": f"Kom stock ache ei jinishgulor: {names}.",
            }[norm_lang]
        elif parsed.intent in ("SHOW_CUSTOMER", "CHECK_DUE"):
            if parsed.customer_name:
                matches = self.ledger.search_khata(shop_id, parsed.customer_name)
                if matches:
                    top = matches[0]
                    ledger = self.ledger.get_customer_ledger(shop_id, top["id"])
                    bal_str = format_inr(top["balance_paise"])
                    facts = {
                        "customer": top["name"],
                        "balance": bal_str,
                        "status": top["status"],
                        "entries_count": len(ledger["entries"]),
                    }
                    fallback = {
                        "en": f"{top['name']} has pending balance {bal_str} ({top['status']}).",
                        "hi": f"{top['name']} का बकाया {bal_str} है ({top['status']})।",
                        "bn": f"{top['name']}-এর বাকি {bal_str} ({top['status']})।",
                        "hinglish": f"{top['name']} ka baki {bal_str} hai ({top['status']}).",
                        "benglish": f"{top['name']}-er baki ache {bal_str} ({top['status']}).",
                    }[norm_lang]
                else:
                    facts = {"customer": parsed.customer_name, "found": False}
                    fallback = {
                        "en": f"No customer named {parsed.customer_name} found.",
                        "hi": f"{parsed.customer_name} नाम का कोई ग्राहक नहीं मिला।",
                        "bn": f"{parsed.customer_name} নামে কোনো গ্রাহক পাওয়া যায়নি।",
                        "hinglish": f"{parsed.customer_name} naam ka koi customer nahi mila.",
                        "benglish": f"{parsed.customer_name} name kono customer pawa jayni.",
                    }[norm_lang]
            else:
                khata = self.ledger.get_khata_summary(shop_id)
                baki_str = format_inr(khata["total_baki_paise"])
                cnt = khata["customers_with_baki"]
                facts = {"total_baki": baki_str, "customers_with_baki": cnt}
                fallback = {
                    "en": f"Total pending udhar is {baki_str} across {cnt} customers.",
                    "hi": f"{cnt} ग्राहकों पर कुल {baki_str} उधार बकाया है।",
                    "bn": f"মোট {cnt} জন গ্রাহকের কাছে {baki_str} বাকি আছে।",
                    "hinglish": f"{cnt} customers par total {baki_str} udhar baki hai.",
                    "benglish": f"{cnt} jon customer er kache total {baki_str} baki ache.",
                }[norm_lang]
        elif parsed.intent == "CHECK_STOCK":
            prods = self.products.list_active(shop_id)
            if parsed.items:
                pm = match_best(parsed.items[0].product_name, prods, lambda p: [p.name_en, p.name_hinglish or "", p.name_hi or "", p.name_bn or ""])
                if pm.best:
                    facts = {"product": pm.best.name_en, "stock_qty": str(pm.best.stock_qty), "unit": pm.best.unit}
                    fallback = {
                        "en": f"{pm.best.name_en} stock left: {pm.best.stock_qty} {pm.best.unit}.",
                        "hi": f"{pm.best.name_en} का स्टॉक {pm.best.stock_qty} {pm.best.unit} बचा है।",
                        "bn": f"{pm.best.name_en}-এর স্টক বাকি আছে {pm.best.stock_qty} {pm.best.unit}।",
                        "hinglish": f"{pm.best.name_en} ka stock {pm.best.stock_qty} {pm.best.unit} bacha hai.",
                        "benglish": f"{pm.best.name_en}-er stock ache {pm.best.stock_qty} {pm.best.unit}.",
                    }[norm_lang]
                else:
                    fallback = {
                        "en": "Product not found in inventory.",
                        "hi": "यह सामान स्टॉक में नहीं मिला।",
                        "bn": "পণ্যটি স্টকে পাওয়া যায়নি।",
                        "hinglish": "Yeh product inventory mein nahi mila.",
                        "benglish": "Ei product ta inventory te pawa jayni.",
                    }[norm_lang]
            else:
                facts = {"active_products": len(prods)}
                fallback = {
                    "en": f"You have {len(prods)} active products in inventory.",
                    "hi": f"आपकी दुकान में {len(prods)} सक्रिय उत्पाद हैं।",
                    "bn": f"আপনার দোকানে {len(prods)}টি সক্রিয় পণ্য রয়েছে।",
                    "hinglish": f"Aapke paas {len(prods)} active products hain.",
                    "benglish": f"Apnar dokane {len(prods)} ta active product ache.",
                }[norm_lang]
        elif parsed.intent in ("EXPIRY_CHECK", "EXPIRY_RESCUE"):
            exp_dash = ExpiryRescueService(self.db).get_expiry_dashboard(shop_id, days=30)
            soon = exp_dash["expiring_soon"]
            expired = exp_dash["already_expired"]
            facts = {
                "route": "expiry-rescue",
                "expiring_soon_count": len(soon),
                "already_expired_count": len(expired),
                "value_at_risk": format_inr(exp_dash["summary"]["estimated_value_at_risk_paise"]),
                "top_items": soon[:3],
            }
            if soon:
                top_b = soon[0]
                if norm_lang == "hi":
                    fallback = top_b["rescue"]["headline_hi"]
                elif norm_lang == "hinglish":
                    fallback = f"{top_b['product_name']} ({top_b['qty_remaining']} {top_b['unit']}) {top_b['days_remaining']} din mein expire hone wala hai. Jaldi bundle ya discount offer lagayein."
                elif norm_lang == "bn":
                    fallback = f"{top_b['product_name']} ({top_b['qty_remaining']} {top_b['unit']}) আর {top_b['days_remaining']} দিনের মধ্যে মেয়াদ শেষ হবে। বান্ডিল বা ছাড় দিন।"
                elif norm_lang == "benglish":
                    fallback = f"{top_b['product_name']} ({top_b['qty_remaining']} {top_b['unit']}) ar {top_b['days_remaining']} dine expire hobe. Bundle ba chhar lagan."
                else:
                    fallback = top_b["rescue"]["headline_en"]
            elif expired:
                cnt_e = len(expired)
                fallback = {
                    "en": f"{cnt_e} item(s) have already expired. Remove them from shelves immediately.",
                    "hi": f"{cnt_e} प्रोडक्ट पहले ही एक्सपायर हो चुके हैं। कृपया तुरंत शेल्फ से हटाएं।",
                    "bn": f"{cnt_e}টি পণ্যের মেয়াদ ইতিমধ্যেই শেষ হয়েছে। অবিলম্বে শেলফ থেকে সরান।",
                    "hinglish": f"{cnt_e} product pehle hi expire ho chuke hain. Turant shelf se hatayein.",
                    "benglish": f"{cnt_e} ta product agei expire hoye geche. Ekhoni shelf theke shoran.",
                }[norm_lang]
            else:
                fallback = {
                    "en": "No products are expiring within the next 30 days.",
                    "hi": "अभी 30 दिनों के अंदर कोई भी सामान एक्सपायर नहीं होने वाला है।",
                    "bn": "আগামী ৩০ দিনের মধ্যে কোনো পণ্যের মেয়াদ শেষ হচ্ছে না।",
                    "hinglish": "Agle 30 dino ke andar koi bhi saman expire nahi hone wala hai.",
                    "benglish": "Agami 30 dine kono jinish expire hobe na.",
                }[norm_lang]
            source_label = "Expiry Rescue Engine"
        elif parsed.intent in ("NEARBY_SUPPLIER_SEARCH", "PRODUCT_DEALER_SEARCH"):
            prod_q = parsed.items[0].product_name if parsed.items else None
            res_sup = SupplierDiscoveryService(self.db).search_nearby(shop_id, query=prod_q)
            facts = {"route": "suppliers", **res_sup}
            sups = res_sup["suppliers"]
            if sups:
                names = ", ".join(s["name"] for s in sups[:3])
                cnt_s = len(sups)
                item_lbl = prod_q or ("kirana" if norm_lang != "hi" else "किराना")
                fallback = {
                    "en": f"Found {cnt_s} nearby supplier(s) for {item_lbl}: {names}.",
                    "hi": f"आपके चुने हुए इलाके में {item_lbl} के {cnt_s} सप्लायर मिले: {names}।",
                    "bn": f"আপনার এলাকায় {item_lbl}-এর {cnt_s}টি সাপ্লায়ার পাওয়া গেছে: {names}।",
                    "hinglish": f"Aapke ilake mein {item_lbl} ke {cnt_s} supplier mile: {names}.",
                    "benglish": f"Apnar elakay {item_lbl}-er {cnt_s} ta supplier pawa geche: {names}.",
                }[norm_lang]
            else:
                fallback = {
                    "en": "No suppliers found for this product yet. Try changing area/PIN or load Demo Suppliers.",
                    "hi": "क्षमा करें, इस प्रोडक्ट के लिए अभी कोई सप्लायर नहीं मिला। कृपया इलाका या पिन कोड बदलकर खोजें।",
                    "bn": "এই পণ্যের জন্য এখনও কোনো সাপ্লায়ার পাওয়া যায়নি। এলাকা বা পিন কোড পরিবর্তন করে খুঁজুন।",
                    "hinglish": "Is product ke liye abhi koi supplier nahi mila. Area ya PIN change karke dekhein.",
                    "benglish": "Ei product-er jonno ekhono kono supplier pawa jayni. Area ba PIN change korun.",
                }[norm_lang]
            source_label = "Supplier Directory"
        elif parsed.intent in ("SUPPLIER_PRICE_COMPARISON", "BULK_OFFER_SEARCH", "PURCHASE_SAVINGS_CHECK"):
            prod_q = (parsed.items[0].product_name if parsed.items and parsed.items[0].product_name else "Cooking Oil")
            qty = int(parsed.items[0].qty) if parsed.items else 10
            cmp_res = SupplierDiscoveryService(self.db).compare_offers(
                shop_id,
                OfferCompareRequest(product=prod_q, quantity=max(1, qty), max_budget_paise=parsed.amount_paise),
            )
            facts = {"route": "suppliers", "comparison": cmp_res}
            best = cmp_res.get("best_offer")
            if best:
                tot_s = format_inr(best["final_cost_paise"])
                unit_s = format_inr(best["effective_unit_cost_paise"])
                fallback = {
                    "en": cmp_res["explanation_en"],
                    "hi": cmp_res["explanation_hi"],
                    "bn": f"{best['supplier_name']}-এর অফার সবচেয়ে সাশ্রয়ী — মোট দাম {tot_s} ({unit_s}/{best['unit']})।",
                    "hinglish": f"{best['supplier_name']} ka offer sabse sasta hai — total {tot_s} ({unit_s}/{best['unit']}).",
                    "benglish": f"{best['supplier_name']}-er offer shobcheye kom — total {tot_s} ({unit_s}/{best['unit']}).",
                }[norm_lang]
            else:
                fallback = cmp_res["explanation_hi"] if norm_lang == "hi" else cmp_res["explanation_en"]
            source_label = "Offer Comparison"
        else:
            am = set(parsed.ambiguities or [])
            if "empty_or_invalid_input" in am or "security_guard" in am or "contradictory_payment_mode" in am:
                lbl = "Security Policy" if "security_guard" in am else "Input Check"
                return {
                    "mode": "answer",
                    "intent": parsed.intent,
                    "language": norm_lang,
                    "detected_language": norm_lang,
                    "source_label": lbl,
                    "route": None,
                    "action_data": {},
                    "reply_text": parsed.reply_text,
                    "data": {},
                    "ai_used": False,
                }
            ctx = shop_context if shop_context is not None else self._build_shop_context(shop_id)
            facts = ctx
            source_label = "AI Shop Intelligence"
            if "soundbox_verify" in am:
                upi_str = ctx.get("upi_today", "Rs 0.00")
                return {
                    "mode": "answer",
                    "intent": parsed.intent,
                    "language": norm_lang,
                    "detected_language": norm_lang,
                    "source_label": "Soundbox Live Status",
                    "route": "ledger",
                    "action_data": {"upi_today": upi_str},
                    "reply_text": f"DukaanIQ Soundbox check: your real UPI collection today is {upi_str}.",
                    "data": {"upi_today": upi_str},
                    "ai_used": False,
                }
            q_low = (raw_text or parsed.reply_text or "").lower()
            missed_list = ctx.get("open_missed_demands") or []
            if any(k in q_low for k in ("missed", "out of stock", "asked", "chahiye tha", "recommendation")):
                if missed_list:
                    summary_txt = ", ".join(f"{m['product']} ({m['requests']}x)" for m in missed_list)
                    fallback = {
                        "en": f"Customers recently requested these out-of-stock items: {summary_txt}. Consider restocking them soon.",
                        "hi": f"ग्राहकों ने ये सामान माँगे थे जो स्टॉक में नहीं थे: {summary_txt}। इन्हें जल्द मंगाएं।",
                        "bn": f"গ্রাহকরা এই স্টক-আউট পণ্যগুলো চেয়েছেন: {summary_txt}। এগুলো দ্রুত স্টক করুন।",
                        "hinglish": f"Customers ne yeh out-of-stock items maange the: {summary_txt}. Inhein restock karein.",
                        "benglish": f"Customer-ra ei out-of-stock jinishgulo cheyeche: {summary_txt}. Egulo stock korun.",
                    }[norm_lang]
                else:
                    fallback = {
                        "en": "No open out-of-stock missed demand requests are logged right now.",
                        "hi": "अभी कोई लंबित आउट-ऑफ़-स्टॉक डिमांड दर्ज नहीं है।",
                        "bn": "এই মুহূর্তে কোনো স্টক-আউট চাহিদা নথিভুক্ত নেই।",
                        "hinglish": "Abhi koi open missed demand request logged nahi hai.",
                        "benglish": "Ekhon kono open missed demand log kora nei.",
                    }[norm_lang]
            elif "scan" in q_low or ("bill" in q_low and any(w in q_low for w in ("scanner", "upload", "photo", "parchi", "how", "kaise", "kivabe"))):
                source_label = "From app guide"
                fallback = {
                    "en": "Open Smart Bill Scanner from the sidebar, upload a wholesale bill or click Generate Live AI Bill, verify rows, and tap Confirm & Stock.",
                    "hi": "साइडबार से Smart Bill Scanner खोलें, बिल की फोटो अपलोड करें या Live AI Bill बनाएं, और Confirm & Stock दबाएं।",
                    "bn": "সাইডবার থেকে Smart Bill Scanner খুলুন, বিলের ছবি আপলোড করুন অথবা Live AI Bill জেনারেট করে Confirm & Stock ক্লিক করুন।",
                    "hinglish": "Sidebar se Smart Bill Scanner kholein, bill photo upload karein ya Live AI Bill banakar Confirm & Stock dabayein.",
                    "benglish": "Sidebar theke Smart Bill Scanner open kore bill upload korun ba Live AI Bill diye Confirm korun.",
                }[norm_lang]
            else:
                project_ans = resolve_project_knowledge(raw_text or "", norm_lang, ctx)
                if project_ans:
                    source_label = "From DukaanIQ knowledge"
                    fallback = project_ans
                else:
                    fallback = {
                        "en": f"Today's sales are {ctx['today_sales']} across {ctx['active_products_count']} products, with {ctx['total_pending_udhar']} pending udhar. I can record sales/udhar, scan bills, check expiry rescue, log missed demand, or compare suppliers.",
                        "hi": f"आज की बिक्री {ctx['today_sales']} और कुल बकाया {ctx['total_pending_udhar']} है। मैं बिक्री, उधार खाता, बिल स्कैन, एक्सपायरी बचाव और सप्लायर तुलना में मदद कर सकता हूँ।",
                        "bn": f"আজকের বিক্রি {ctx['today_sales']} এবং মোট বাকি {ctx['total_pending_udhar']}। আমি বিক্রি, বাকি খাতা, বিল স্ক্যান, এক্সপায়ারি ও সাপ্লায়ার তুলনায় সাহায্য করতে পারি।",
                        "hinglish": f"Aaj ki bikri {ctx['today_sales']} aur pending udhar {ctx['total_pending_udhar']} hai. Main sale, udhar khata, bill scan, expiry rescue aur supplier compare me madad kar sakta hoon.",
                        "benglish": f"Aajke bikri {ctx['today_sales']} ar baki {ctx['total_pending_udhar']}. Ami sale, khata, bill scan, expiry ar supplier compare e help korte pari.",
                    }[norm_lang]

            if gemini_client.settings.qwen_configured or gemini_client.settings.gemini_configured:
                reply = gemini_client.answer_shop_question(
                    raw_text or parsed.reply_text,
                    norm_lang,
                    ctx,
                    fallback,
                    conversation_history=conversation_history,
                )
                return {
                    "mode": "answer",
                    "intent": parsed.intent,
                    "language": norm_lang,
                    "detected_language": norm_lang,
                    "source_label": source_label,
                    "route": facts.get("route"),
                    "action_data": facts,
                    "reply_text": reply,
                    "data": facts,
                    "ai_used": True,
                }

        use_polish = parsed.ai_used or (
            gemini_client.settings.qwen_configured
            and parsed.intent in ("GENERAL_QUESTION", "UNKNOWN")
        )
        reply = gemini_client.phrase_facts(facts, norm_lang, fallback) if use_polish else fallback
        return {
            "mode": "answer",
            "intent": parsed.intent,
            "language": norm_lang,
            "detected_language": norm_lang,
            "source_label": source_label,
            "route": facts.get("route"),
            "action_data": facts,
            "reply_text": reply,
            "data": facts,
            "ai_used": parsed.ai_used,
        }

    def get_pending_action(self, shop_id: str, action_id: str) -> Dict[str, Any]:
        action = self.pending_repo.get_by_id(shop_id, action_id)
        if action is None:
            raise AppError(
                code="PENDING_ACTION_NOT_FOUND",
                status_code=404,
                message_en="Pending action not found.",
                message_hi="Pending action nahi mila.",
                message_bn="অপেক্ষমাণ অ্যাকশনটি পাওয়া যায়নি।",
            )
        return self.serialize_pending(action)

    def choose_candidate(self, shop_id: str, action_id: str, req: PendingActionChooseRequest) -> Dict[str, Any]:
        action = self.pending_repo.get_by_id(shop_id, action_id)
        if action is None or action.status != "PENDING":
            raise AppError(
                code="PENDING_ACTION_INVALID",
                status_code=409,
                message_en="Pending action is not active.",
                message_hi="Yeh action ab active nahi hai.",
                message_bn="এই অ্যাকশনটি আর সক্রিয় নেই।",
            )
        intent = dict(action.intent)
        if req.target == "customer":
            cust = self.customers.get_by_id(shop_id, req.candidate_id)
            if cust is None:
                raise AppError(code="CUSTOMER_NOT_FOUND", status_code=404, message_en="Customer not found.")
            intent["customer_id"] = cust.id
            intent["customer_name"] = cust.name
            intent["customer_candidates"] = []
        else:
            prod = self.products.get_by_id(shop_id, req.candidate_id)
            if prod is None:
                raise AppError(code="PRODUCT_NOT_FOUND", status_code=404, message_en="Product not found.")
            resolved = list(intent.get("resolved_items") or [])
            resolved.append({
                "product_id": prod.id,
                "product_name": prod.name_en,
                "qty": 1.0,
                "unit": prod.unit,
                "selling_price_paise": prod.selling_price_paise,
            })
            intent["resolved_items"] = resolved
            intent["product_candidates"] = []

        action.intent = intent
        self.db.commit()
        return self.serialize_pending(action)

    def _resolve_or_create_customer(
        self,
        shop_id: str,
        user_id: str,
        cust_id: Optional[str],
        cust_name: Optional[str],
        create_if_missing: bool = False,
    ) -> Optional[str]:
        if cust_id:
            return cust_id
        clean_name = " ".join((cust_name or "").strip().split())
        if not clean_name:
            return None
        existing = self.customers.get_by_name(shop_id, clean_name)
        if existing is not None:
            if not existing.is_active:
                existing.is_active = True
                self.db.flush()
            return existing.id
        norm = normalize_name(clean_name)
        for c in self.customers.list_active(shop_id):
            if c.normalized_name == norm:
                return c.id
        if not create_if_missing:
            return None
        customer = Customer(
            shop_id=shop_id,
            name=clean_name,
            normalized_name=norm,
            is_active=True,
        )
        self.customers.create(customer)
        self.audit.add(shop_id, user_id, "CREATE_CUSTOMER", "customer", customer.id, None, {"id": customer.id, "name": customer.name})
        return customer.id

    def confirm_pending_action(
        self,
        shop_id: str,
        user_id: str,
        action_id: str,
        req: PendingActionConfirmRequest,
        idempotency_key: Optional[str] = None,
    ) -> tuple[Dict[str, Any], List[str]]:
        action = self.pending_repo.get_by_id(shop_id, action_id)
        if action is None:
            raise AppError(code="PENDING_ACTION_NOT_FOUND", status_code=404, message_en="Pending action not found.")
        if action.status != "PENDING":
            raise AppError(code="PENDING_ACTION_ALREADY_PROCESSED", status_code=409, message_en=f"Action is already {action.status}.")
        if _as_utc(action.expires_at) <= utcnow():
            action.status = "EXPIRED"
            self.db.commit()
            raise AppError(code="PENDING_ACTION_EXPIRED", status_code=410, message_en="Pending action has expired.")

        intent = dict(action.intent or {})
        intent_name = intent.get("intent")
        source = intent.get("source", "voice")
        warnings: List[str] = []
        result: Dict[str, Any] = {}

        if intent_name == "ADD_UDHAR":
            cust_id = self._resolve_or_create_customer(
                shop_id,
                user_id,
                req.customer_id or intent.get("customer_id"),
                intent.get("customer_name"),
                create_if_missing=True,
            )
            amt = intent.get("amount_paise")
            if not cust_id or not amt:
                raise AppError(code="INCOMPLETE_INTENT", status_code=400, message_en="Customer and amount are required for udhar.")
            intent["customer_id"] = cust_id
            action.intent = intent
            result, warnings = self.ledger.record_udhar(
                shop_id,
                user_id,
                UdharCreateRequest(customer_id=cust_id, amount_paise=int(amt), note=intent.get("raw_text"), allow_large=req.allow_large),
                idempotency_key=idempotency_key,
                source=source,
            )

        elif intent_name == "RECEIVE_PAYMENT":
            cust_id = self._resolve_or_create_customer(
                shop_id,
                user_id,
                req.customer_id or intent.get("customer_id"),
                intent.get("customer_name"),
                create_if_missing=False,
            )
            amt = intent.get("amount_paise")
            if not cust_id or not amt:
                raise AppError(code="INCOMPLETE_INTENT", status_code=400, message_en="Customer and amount are required for repayment.")
            intent["customer_id"] = cust_id
            action.intent = intent
            mode = intent.get("payment_mode") or "cash"
            if mode not in ("cash", "upi"):
                mode = "cash"
            result, warnings = self.ledger.record_repayment(
                shop_id,
                user_id,
                UdharRepaymentRequest(
                    customer_id=cust_id,
                    amount_paise=int(amt),
                    payment_mode=mode,
                    confirm_advance=req.confirm_advance,
                    allow_large=req.allow_large,
                    note=intent.get("raw_text"),
                ),
                idempotency_key=idempotency_key,
                source=source,
            )

        elif intent_name == "RECORD_SALE":
            resolved_items = intent.get("resolved_items") or []
            mode = intent.get("payment_mode") or "cash"
            if mode not in ("cash", "upi", "udhar"):
                mode = "cash"
            cust_id = self._resolve_or_create_customer(
                shop_id,
                user_id,
                req.customer_id or intent.get("customer_id"),
                intent.get("customer_name"),
                create_if_missing=(mode == "udhar"),
            )
            if cust_id:
                intent["customer_id"] = cust_id
                action.intent = intent
            if resolved_items:
                sale_items = [SaleItemInput(product_id=i["product_id"], qty=Decimal(str(i["qty"]))) for i in resolved_items]
                result, warnings = self.ledger.record_sale(
                    shop_id,
                    user_id,
                    SaleCreateRequest(
                        items=sale_items,
                        payment_mode=mode,
                        customer_id=cust_id,
                        allow_large=req.allow_large,
                        description=intent.get("raw_text"),
                    ),
                    idempotency_key=idempotency_key,
                    source=source,
                )
            else:
                amt = intent.get("amount_paise")
                if not amt or int(amt) <= 0:
                    raise AppError(code="INCOMPLETE_INTENT", status_code=400, message_en="Sale items or amount required.")
                tx = Transaction(
                    shop_id=shop_id,
                    type="SALE",
                    amount_paise=int(amt),
                    customer_id=cust_id,
                    payment_mode=mode,
                    description=intent.get("raw_text") or "Quick voice sale",
                    source=source,
                    status="COMPLETED",
                    idempotency_key=idempotency_key,
                )
                self.db.add(tx)
                self.db.flush()
                result = self.ledger.serialize_transaction(tx)
                self.audit.add(shop_id, user_id, "CREATE_SALE", "transaction", tx.id, None, result)
                event_bus.publish(shop_id, "sale:created", {"transaction_id": tx.id, "amount_paise": int(amt)})

        elif intent_name == "ADD_STOCK":
            resolved_items = intent.get("resolved_items") or []
            if not resolved_items:
                raise AppError(code="INCOMPLETE_INTENT", status_code=400, message_en="Product and quantity required to add stock.")
            updated = []
            for item in resolved_items:
                prod = self.products.get_by_id(shop_id, item["product_id"])
                if prod:
                    qty = quantize_qty(item["qty"])
                    self.products.add_movement(
                        StockMovement(
                            shop_id=shop_id,
                            product_id=prod.id,
                            delta_qty=qty,
                            reason="purchase",
                            ref_type="voice_stock",
                            ref_id=action.id,
                        )
                    )
                    prod.stock_qty = self.products.sum_movements(shop_id, prod.id)
                    updated.append({"product_id": prod.id, "stock_qty": str(prod.stock_qty)})
            result = {"updated_products": updated}
            event_bus.publish(shop_id, "stock:changed", {"action_id": action.id})

        elif intent_name == "PURCHASE_EXPENSE":
            amt = intent.get("amount_paise")
            if not amt or int(amt) <= 0:
                raise AppError(code="INCOMPLETE_INTENT", status_code=400, message_en="Expense amount required.")
            tx = Transaction(
                shop_id=shop_id,
                type="PURCHASE_EXPENSE",
                amount_paise=int(amt),
                payment_mode="cash",
                description=intent.get("raw_text") or "Purchase expense",
                source=source,
                status="COMPLETED",
                idempotency_key=idempotency_key,
            )
            self.db.add(tx)
            self.db.flush()
            result = self.ledger.serialize_transaction(tx)
            self.audit.add(shop_id, user_id, "PURCHASE_EXPENSE", "transaction", tx.id, None, result)

        action.status = "CONFIRMED"
        self.db.commit()
        return {"pending_action": self.serialize_pending(action), "result": result}, warnings

    def cancel_pending_action(self, shop_id: str, action_id: str) -> Dict[str, Any]:
        action = self.pending_repo.get_by_id(shop_id, action_id)
        if action is None:
            raise AppError(code="PENDING_ACTION_NOT_FOUND", status_code=404, message_en="Pending action not found.")
        if action.status == "PENDING":
            action.status = "CANCELLED"
            self.db.commit()
        return self.serialize_pending(action)

    def chat(self, shop_id: str, user_id: str, message: str, language: str = "auto") -> Dict[str, Any]:
        self.chat_repo.add_message(shop_id, "user", message, language)
        res = self.interpret(shop_id, user_id, message, language=language, source="ai_chat")
        self.chat_repo.add_message(
            shop_id,
            "assistant",
            res["reply_text"],
            res.get("language", language),
            intent={"intent": res.get("intent"), "mode": res.get("mode")},
        )
        self.db.commit()
        return res

    def get_chat_history(self, shop_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        rows = self.chat_repo.list_recent(shop_id, limit=min(limit, 50))
        return [
            {
                "id": r.id,
                "role": r.role,
                "text": r.text,
                "language": r.language,
                "intent": r.intent,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]

    def clear_chat_history(self, shop_id: str) -> Dict[str, Any]:
        deleted = self.chat_repo.clear_history(shop_id)
        self.db.commit()
        return {"cleared": deleted}

    def get_insights(self, shop_id: str) -> List[Dict[str, Any]]:
        cards: List[Dict[str, Any]] = []
        low_items = self.products.list_active(shop_id, low_stock=True)
        if low_items:
            cards.append({
                "type": "low_stock",
                "title": "Items Running Out",
                "summary": f"{len(low_items)} items are at or below minimum stock.",
                "items": [{"id": p.id, "name": p.name_en, "stock_qty": str(p.stock_qty)} for p in low_items[:4]],
            })
        khata = self.ledger.get_khata_summary(shop_id)
        if khata["total_baki_paise"] > 0:
            cards.append({
                "type": "old_baki",
                "title": "Pending Udhar Collection",
                "summary": f"{format_inr(khata['total_baki_paise'])} pending across {khata['customers_with_baki']} customers.",
            })
        low_margin = [
            p for p in self.products.list_active(shop_id)
            if p.cost_price_paise and p.selling_price_paise <= int(p.cost_price_paise * 1.1)
        ]
        if low_margin:
            cards.append({
                "type": "low_margin",
                "title": "Low Margin Products",
                "summary": f"{len(low_margin)} products have <=10% margin or are selling at a loss.",
                "items": [{"id": p.id, "name": p.name_en} for p in low_margin[:4]],
            })
        missed = DemandService(self.db).list_missed_demands(shop_id, status="OPEN")
        recs = missed.get("recommendations") or []
        if recs:
            top = recs[0]
            cards.append({
                "type": "missed_demand",
                "title": "Customer Requests (Out of Stock)",
                "summary": top["recommendation"],
                "items": recs[:3],
            })
        from app.services.catalog_service import CatalogService
        expiring = CatalogService(self.db).list_near_expiry_clearance(shop_id, days=7)
        if expiring:
            cards.append({
                "type": "near_expiry",
                "title": "Near-Expiry Clearance (BOGO / Discount)",
                "summary": f"{len(expiring)} items expire soon. Apply BOGO or 25% OFF before expiry loss.",
                "items": [{"id": e["id"], "name": e["name_en"], "days_to_expiry": e["days_to_expiry"], "suggested_promo": e["suggested_promo"]} for e in expiring[:3]],
            })
        return cards[:5]

    @staticmethod
    def serialize_pending(action: PendingAction) -> Dict[str, Any]:
        return {
            "id": action.id,
            "status": action.status,
            "intent": action.intent,
            "expires_at": action.expires_at.isoformat() if action.expires_at else None,
            "created_at": action.created_at.isoformat() if action.created_at else None,
        }
