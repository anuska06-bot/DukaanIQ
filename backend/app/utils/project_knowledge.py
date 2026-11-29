"""DukaanIQ Project Knowledge Base & Deterministic Multilingual Q&A Resolver.

Provides structured knowledge about every DukaanIQ module, data storage location,
sync behavior, APIs, AI/voice pipeline, and deployment setup across 5 languages
(en, hi, bn, hinglish, benglish).
"""

from typing import Any, Dict, Optional

DUKAANIQ_ARCHITECTURE_SUMMARY = (
    "DukaanIQ Architecture & Data Map: "
    "1) Frontend: Static HTML/CSS/JS on Vercel (frontend/index.html, auth.html, shopkeeper.html, dealer.html, js/app-config.js, js/api-client.js, js/expiry-supplier-workflow.js). "
    "UI preferences (dq_lang, dq_reply_mode, dukaaniq_api_base, session) live in browser localStorage. "
    "2) Backend: FastAPI (backend/app/main.py) on Railway with Controller->Service->Repository->SQLAlchemy ORM->Alembic migrations. "
    "3) Database: SQLite (dukaaniq.db) locally and Railway PostgreSQL (DATABASE_URL) in production; stores shops, users, products, product_batches, sales, ledger_entries, customers, udhar_entries, suppliers, supplier_offers, missed_demands, expiry_notifications, pending_actions, and chat_messages isolated by shop_id. "
    "4) AI & Voice: Qwen4-Max (ModelScope OpenAI-compatible API) primary -> Gemini 2.5 Flash fallback (also Vision Bill/Barcode OCR & /api/v1/voice/transcribe) -> deterministic 5-language keyword/number parser. "
    "Browser SpeechRecognition (interimResults live streaming + auto-send + auto-TTS reply) works in en-IN, hi-IN, bn-IN. "
    "5) Modules: Dashboard (#dashboard), Hisab-Kitab Ledger (#ledger), Smart Bill Scanner (#scanner), Voice Udhar & Khata (#khata), AI Intelligence Hub (#ai-hub), Expiry Rescue & Back-Camera Barcode OCR (#expiry-rescue), Nearby Suppliers & Offer Comparison (#suppliers), Live UPI Soundbox, Dealer Portal (dealer.html)."
)


_KNOWLEDGE_TOPICS = [
    {
        "id": "sync_update",
        "keywords": (
            "sync", "update", "horaha", "ho raha", "kya hai", "konsa data", "kaunsa data",
            "database", "db", "store", "stored", "save", "saved", "kahan", "where", "located",
            "location", "sqlite", "postgres", "postgresql", "localstorage", "server",
            "डेटा", "कहाँ", "सेव", "सिंक", "अपडेट", "डेटाबेस",
            "ডেটা", "কোথায়", "সেভ", "সিঙ্ক", "আপডেট", "ডেটাবেস",
        ),
        "replies": {
            "en": "DukaanIQ syncs your live Sales, Stock, Udhar Khata, Ledger, Expiry Batches, Suppliers, and Chat History with the FastAPI backend (/api/v1/*) stored in PostgreSQL on Railway (or SQLite dukaaniq.db locally), while UI settings like language and session token stay in browser localStorage.",
            "hi": "DukaanIQ आपकी लाइव बिक्री, स्टॉक, उधार खाता, लेजर, एक्सपायरी बैच और सप्लायर डेटा को FastAPI बैकएंड (/api/v1/*) के ज़रिए PostgreSQL (लोकल में SQLite dukaaniq.db) में सेव और सिंक करता है, जबकि भाषा और सेशन ब्राउज़र के localStorage में रहते हैं।",
            "bn": "DukaanIQ আপনার লাইভ বিক্রি, স্টক, বাকি খাতা, লেজার, এক্সপায়ারি ব্যাচ এবং সাপ্লায়ার ডেটা FastAPI ব্যাকএন্ড (/api/v1/*) দিয়ে PostgreSQL-এ (লোকালে SQLite dukaaniq.db) সিঙ্ক ও সেভ করে, আর ভাষা ও সেশন ব্রাউজারের localStorage-এ থাকে।",
            "hinglish": "DukaanIQ aapka live Sales, Stock, Udhar Khata, Ledger, Expiry Batches aur Suppliers data FastAPI backend (/api/v1/*) ke through Railway PostgreSQL (aur local mein SQLite dukaaniq.db) mein sync aur save karta hai. Language aur session browser localStorage mein rehta hai.",
            "benglish": "DukaanIQ apnar live Bikri, Stock, Baki Khata, Ledger, Expiry Batch ar Supplier data FastAPI backend (/api/v1/*) diye Railway PostgreSQL-e (local-e SQLite dukaaniq.db) sync o save kore. Language ar session browser localStorage-e thake.",
        },
    },
    {
        "id": "voice_ai_api",
        "keywords": (
            "voice", "mic", "microphone", "qwen", "gemini", "llm", "model", "chatbot", "ai",
            "assistant", "api", "transcribe", "speak", "tts", "stt", "bol", "sun",
            "वॉइस", "माइक", "बोलने", "असिस्टेंट",
            "ভয়েস", "মাইক", "কথা", "অ্যাসিস্ট্যান্ট",
        ),
        "replies": {
            "en": "DukaanIQ's Voice & AI Hub uses browser SpeechRecognition for live streaming in English, Hindi, Bengali, Hinglish, and Benglish (with /api/v1/voice/transcribe fallback), routes commands through Qwen4-Max -> Gemini 2.5 Flash -> our 5-language parser, and speaks replies back via SpeechSynthesis.",
            "hi": "DukaanIQ का वॉइस व AI हब 5 भाषाओं में लाइव बोलने पर अपने आप संदेश भेजता है, बैकएंड में Qwen4-Max (प्राथमिक), Gemini 2.5 Flash (फ़ॉलबैक व ऑडियो ट्रांसक्रिप्शन) और तेज़ कीवर्ड पार्सर का उपयोग करता है, और जवाब भी बोलकर सुनाता है।",
            "bn": "DukaanIQ-এর ভয়েস ও AI হাব ৫টি ভাষায় লাইভ কথা শুনে নিজেই পাঠায়, ব্যাকএন্ডে Qwen4-Max (প্রাইমারি), Gemini 2.5 Flash (ফলব্যাক ও অডিও ট্রান্সক্রিপশন) ব্যবহার করে এবং উত্তরও মুখে বলে শোনায়।",
            "hinglish": "DukaanIQ ka Voice & AI Hub 5 languages mein live bolne par auto-send karta hai, backend mein Qwen4-Max (primary), Gemini 2.5 Flash (fallback & audio transcribe) aur fast parser use karta hai, aur jawab bolkar bhi sunata hai.",
            "benglish": "DukaanIQ-er Voice o AI Hub 5 ta bhashay live kotha shune auto-send kore, backend-e Qwen4-Max (primary), Gemini 2.5 Flash (fallback o audio transcribe) use kore ebong uttor bole shonay.",
        },
    },
    {
        "id": "expiry_barcode",
        "keywords": (
            "expiry", "expire", "barcode", "ocr", "batch", "rescue", "bogo", "clearance", "camera", "back camera",
            "एक्सपायरी", "बारकोड", "बैक कैमरा", "बैच",
            "এক্সপায়ারি", "বারকোড", "ব্যাক ক্যামেরা", "মেয়াদ",
        ),
        "replies": {
            "en": "Open Expiry Rescue (#expiry-rescue) to scan product barcodes and expiry labels using the back camera (/api/v1/expiry/scan-label), track batches in product_batches, and generate BOGO or clearance discount suggestions before stock expires.",
            "hi": "Expiry Rescue खोलकर बैक कैमरा से बारकोड और एक्सपायरी तारीख स्कैन करें (/api/v1/expiry/scan-label), बैच ट्रैक करें और एक्सपायर होने से पहले BOGO या छूट के सुझाव पाएं।",
            "bn": "Expiry Rescue খুলে ব্যাক ক্যামেরা দিয়ে বারকোড ও মেয়াদের তারিখ স্ক্যান করুন (/api/v1/expiry/scan-label), ব্যাচ ট্র্যাক করুন এবং মেয়াদ শেষ হওয়ার আগেই BOGO বা ডিসকাউন্ট সাজেশন পান।",
            "hinglish": "Expiry Rescue kholkar back camera se barcode aur expiry date scan karein (/api/v1/expiry/scan-label), batches track karein aur expire hone se pehle BOGO ya discount offers banayein.",
            "benglish": "Expiry Rescue khule back camera diye barcode ar expiry date scan korun (/api/v1/expiry/scan-label), batch track korun ar expire howar agei BOGO ba discount offer banan.",
        },
    },
    {
        "id": "khata_udhar",
        "keywords": (
            "khata", "udhar", "baki", "dhar", "whatsapp", "remove", "delete", "customer", "credit", "vasuli",
            "उधार", "खाता", "ग्राहक", "हटाएं", "पेमेंट",
            "বাকি", "খাতা", "গ্রাহক", "মুছব", "পেমেন্ট",
        ),
        "replies": {
            "en": "Voice Udhar & Khata (#khata) lets you record customer credit by voice or form, send 1-tap WhatsApp UPI payment reminders, record partial/full payments, and remove individual customers or clear all entries safely.",
            "hi": "Voice Udhar & Khata में आप बोलकर या फॉर्म से उधार लिख सकते हैं, WhatsApp पेमेंट लिंक भेज सकते हैं, जमा राशि दर्ज कर सकते हैं और किसी एक या सभी ग्राहकों को हटा सकते हैं।",
            "bn": "Voice Udhar & Khata-তে আপনি মুখে বলে বা ফর্ম দিয়ে বাকি লিখতে, WhatsApp পেমেন্ট লিংক পাঠাতে, জমা হিসাব করতে এবং এক বা একাধিক গ্রাহক মুছে ফেলতে পারবেন।",
            "hinglish": "Voice Udhar & Khata mein aap bolkar ya form se udhar likh sakte hain, WhatsApp payment link bhej sakte hain, jama record kar sakte hain aur kisi bhi customer ko ya sabhi ko remove bhi kar sakte hain.",
            "benglish": "Voice Udhar & Khata-te apni bole ba form diye baki likhte, WhatsApp payment link pathate, joma record korte ebong kono ekjon ba shob customer remove korte parben.",
        },
    },
    {
        "id": "suppliers_offers",
        "keywords": (
            "supplier", "dealer", "wholesaler", "offer", "compare", "comparison", "delivery", "pin", "gps", "nearby", "aas paas", "kacher",
            "सप्लायर", "डीलर", "ऑफर", "तुलना",
            "সাপ্লায়ার", "ডিলার", "অফার", "তুলনা",
        ),
        "replies": {
            "en": "Nearby Suppliers & Offer Comparison (#suppliers) finds wholesalers by GPS, area, or PIN code and compares fair net cost using: Net Cost = (Qty × Rate) − Supplier Offer Discount + Delivery Charge.",
            "hi": "Nearby Suppliers में आप GPS, इलाके या PIN कोड से थोक डीलर खोज सकते हैं और डिलीवरी व छूट के बाद असली कुल कीमत की तुलना कर सकते हैं।",
            "bn": "Nearby Suppliers-এ আপনি GPS, এলাকা বা পিন কোড দিয়ে পাইকারি ডিলার খুঁজতে পারবেন এবং ডেলিভারি ও ছাড়ের পর আসল মোট দাম তুলনা করতে পারবেন।",
            "hinglish": "Nearby Suppliers mein aap GPS, area ya PIN code se wholesale dealers dhoondh sakte hain aur Net Cost = (Qty × Rate) − Discount + Delivery ke hisab se best offer compare kar sakte hain.",
            "benglish": "Nearby Suppliers-e apni GPS, area ba PIN code diye paikari dealer khujte parben ebong delivery o chhar er por asol dam compare korte parben.",
        },
    },
    {
        "id": "deploy_hosting",
        "keywords": (
            "deploy", "railway", "vercel", "github", "port", "host", "hosting", "docker", "alembic", "migration", "architecture", "project", "dukaaniq",
        ),
        "replies": {
            "en": "DukaanIQ runs as a split stack: the static frontend (frontend/) deploys on Vercel, the FastAPI backend (backend/) deploys via Docker on Railway (listening on $PORT or 8000) with Alembic migrations and Managed PostgreSQL, and pushing to GitHub main auto-deploys both.",
            "hi": "DukaanIQ दो हिस्सों में चलता है: फ्रंटएंड Vercel पर होस्ट है और FastAPI बैकएंड + PostgreSQL डेटाबेस Railway पर (पोर्ट $PORT/8000, Alembic माइग्रेशन के साथ) चलता है। GitHub main पर push करने से दोनों अपने आप अपडेट होते हैं।",
            "bn": "DukaanIQ দুটি অংশে চলে: ফ্রন্টএন্ড Vercel-এ এবং FastAPI ব্যাকএন্ড + PostgreSQL ডেটাবেস Railway-তে ($PORT/8000 পোর্টে, Alembic মাইগ্রেশনসহ) চলে। GitHub main-এ push করলেই দুটোই অটো-আপডেট হয়।",
            "hinglish": "DukaanIQ ka frontend Vercel par aur FastAPI backend + PostgreSQL database Railway par ($PORT/8000, Alembic migrations ke saath) deploy hota hai. GitHub main par push karne se dono auto-deploy hote hain.",
            "benglish": "DukaanIQ-er frontend Vercel-e ar FastAPI backend + PostgreSQL database Railway-te ($PORT/8000, Alembic migration shoho) deploy hoy. GitHub main-e push korlei dutoi auto-deploy hoy.",
        },
    },
    {
        "id": "soundbox_upi",
        "keywords": ("soundbox", "upi", "speaker", "beep", "announcement", "awaz", "chime", "साउंडबॉक्स", "সাউন্ডবক্স"),
        "replies": {
            "en": "The DukaanIQ Soundbox fetches your real today's UPI collection from /api/v1/dashboard/summary, plays a dual-tone chime, and announces the live UPI amount in your selected language (never fake numbers).",
            "hi": "DukaanIQ साउंडबॉक्स /api/v1/dashboard/summary से आज की असली UPI वसूली लेकर बीप के साथ आपकी चुनी हुई भाषा में बोलकर सुनाता है।",
            "bn": "DukaanIQ সাউন্ডবক্স /api/v1/dashboard/summary থেকে আজকের আসল UPI আদায়ের হিসাব নিয়ে আপনার নির্বাচিত ভাষায় ঘোষণা করে।",
            "hinglish": "DukaanIQ Soundbox /api/v1/dashboard/summary se aaj ki real UPI collection fetch karke chime ke saath aapki language mein bolkar sunata hai.",
            "benglish": "DukaanIQ Soundbox /api/v1/dashboard/summary theke aajker asol UPI collection niye chime-er shathe apnar bhashay bole shonay.",
        },
    },
    {
        "id": "ledger_dashboard",
        "keywords": ("ledger", "hisab", "kitab", "dashboard", "kpi", "csv", "pdf", "export", "undo", "लेजर", "ড্যাশবোর্ড", "লেজার"),
        "replies": {
            "en": "Dashboard (#dashboard) shows live Sales, Net Profit, Loss Alerts, Pending Udhar, and Low Stock Radar. Hisab-Kitab Ledger (#ledger) logs every Cash/UPI/Udhar entry with CSV export, and AI actions include a 10-second Undo window.",
            "hi": "डैशबोर्ड पर आज की बिक्री, मुनाफा, नुकसान अलर्ट, बकाया उधार और कम स्टॉक दिखता है। हिसाब-किताब लेजर में हर लेन-देन और CSV एक्सपोर्ट उपलब्ध है, और AI एंट्री में 10 सेकंड का Undo विकल्प मिलता है।",
            "bn": "ড্যাশবোর্ডে আজকের বিক্রি, লাভ, ক্ষতির সতর্কতা, বকেয়া ও কম স্টক দেখা যায়। হিসাব-খাতা লেজারে সব লেনদেন ও CSV এক্সপোর্ট আছে এবং AI অ্যাকশনে ১০ সেকেন্ডের Undo সুবিধা রয়েছে।",
            "hinglish": "Dashboard par aaj ki bikri, profit, loss alert, pending udhar aur low stock dikhta hai. Hisab-Kitab Ledger mein har entry aur CSV export milta hai, aur AI writes par 10-second Undo window hoti hai.",
            "benglish": "Dashboard-e aajker bikri, lav, khotir alert, baki ar kom stock dekha jay. Hisab-Khata Ledger-e shob entry o CSV export ache ebong AI action-e 10 second-er Undo option thake.",
        },
    },
]


def resolve_project_knowledge(question: str, language: str, shop_context: Optional[Dict[str, Any]] = None) -> Optional[str]:
    """Return an accurate, language-matched answer for DukaanIQ project/data/feature questions."""
    q_low = (question or "").strip().lower()
    if not q_low:
        return None
    lang = language if language in ("en", "hi", "bn", "hinglish", "benglish") else "hinglish"

    best_topic = None
    best_score = 0
    for topic in _KNOWLEDGE_TOPICS:
        score = sum(1 for kw in topic["keywords"] if kw in q_low)
        if score > best_score:
            best_score = score
            best_topic = topic

    if best_topic and best_score >= 1:
        ans = best_topic["replies"].get(lang) or best_topic["replies"]["en"]
        if best_topic["id"] == "sync_update" and shop_context:
            sales = shop_context.get("today_sales")
            prods = shop_context.get("active_products_count")
            if sales is not None and prods is not None:
                ans += f" (Live status: {prods} active products, today's sales {sales}.)"
        return ans
    return None
