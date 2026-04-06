from dotenv import load_dotenv
from pathlib import Path
ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')
load_dotenv(ROOT_DIR / 'backend' / '.env')

from fastapi import FastAPI, APIRouter, HTTPException, Request, Response
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import asyncio, os, uuid, bcrypt, jwt, logging, secrets, hashlib, hmac, json
from datetime import datetime, timezone, timedelta
from pydantic import BaseModel
from typing import Optional, List
from contextlib import asynccontextmanager
from urllib.parse import quote, unquote, urlencode, urlsplit, urlunsplit, parse_qsl
from google import genai
from google.genai import types as genai_types
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token
import requests

def split_csv_env(name: str, default: str = "") -> List[str]:
    raw = os.environ.get(name, default)
    return [item.strip() for item in raw.split(",") if item.strip()]


def env_flag(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}

def normalize_mongo_url(uri: str) -> str:
    uri = (uri or "").strip()
    if not uri:
        raise RuntimeError("MONGO_URL environment variable is required")
    if not (uri.startswith("mongodb://") or uri.startswith("mongodb+srv://")):
        return uri

    scheme, rest = uri.split("://", 1)
    authority, sep, path = rest.partition("/")
    if "@" not in authority:
        return uri

    credentials, host = authority.rsplit("@", 1)
    if ":" not in credentials:
        return uri

    username, password = credentials.split(":", 1)
    normalized_username = quote(unquote(username), safe="")
    normalized_password = quote(unquote(password), safe="")
    normalized = f"{scheme}://{normalized_username}:{normalized_password}@{host}"
    if sep:
        normalized += f"/{path}"
    return normalized


mongo_url = normalize_mongo_url(os.environ.get("MONGO_URL"))
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ.get('DB_NAME', 'fitsync_gym')]
JWT_SECRET = os.environ.get('JWT_SECRET', secrets.token_hex(32))
JWT_ALG = "HS256"
SEED_DATABASE = env_flag("SEED_DATABASE", True)
CORS_ORIGINS = split_csv_env(
    "CORS_ORIGINS",
    "http://localhost:3000,http://localhost:8081,http://localhost:19006",
)
RAZORPAY_KEY_ID = os.environ.get("RAZORPAY_KEY_ID", "").strip()
RAZORPAY_KEY_SECRET = os.environ.get("RAZORPAY_KEY_SECRET", "").strip()
RAZORPAY_WEBHOOK_SECRET = os.environ.get("RAZORPAY_WEBHOOK_SECRET", "").strip()
RAZORPAY_BASE_URL = os.environ.get("RAZORPAY_BASE_URL", "https://api.razorpay.com/v1").strip().rstrip("/")
PAYMENT_RETURN_URL = os.environ.get("PAYMENT_RETURN_URL", "").strip()

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# ─── Models ────────────────────────────────────────
class RegisterIn(BaseModel):
    email: str
    password: str
    name: str
    phone: str = ""
    role: str = "member"

class LoginIn(BaseModel):
    email: str
    password: str

class GoogleSessionIn(BaseModel):
    id_token: str

class ResetPwIn(BaseModel):
    new_password: str

class GymCreateIn(BaseModel):
    name: str
    address: str = ""
    phone: str = ""

class JoinGymIn(BaseModel):
    gym_code: str

class MemberCreateIn(BaseModel):
    email: str
    name: str
    phone: str = ""
    temporary_password: str = ""

class StaffCreateIn(BaseModel):
    email: str
    name: str
    phone: str = ""
    temporary_password: str = ""

class PlanIn(BaseModel):
    plan_name: str
    duration_days: int
    price: float
    active: bool = True

class PlanUpdateIn(BaseModel):
    plan_name: Optional[str] = None
    duration_days: Optional[int] = None
    price: Optional[float] = None
    active: Optional[bool] = None

class ScanIn(BaseModel):
    member_id: str
    method: str = "manual"

class CashReqIn(BaseModel):
    plan_id: str

class AssistantIn(BaseModel):
    message: str

class PaymentIn(BaseModel):
    member_id: str
    amount: float
    method: str = "cash"
    plan_name: str = ""
    note: str = ""

class MemberUpdateIn(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    suspended: Optional[bool] = None

class PurchasePlanIn(BaseModel):
    plan_id: str
    method: str = "card"

class RazorpayPaymentLinkIn(BaseModel):
    plan_id: str
    method: str = "card"

class RazorpayReturnVerifyIn(BaseModel):
    session_id: str
    razorpay_payment_id: str
    razorpay_payment_link_id: str
    razorpay_payment_link_reference_id: str
    razorpay_payment_link_status: str
    razorpay_signature: str

class StaffIssueIn(BaseModel):
    title: str
    description: str = ""

class SetRoleIn(BaseModel):
    role: str

class ReferralIn(BaseModel):
    referred_phone: str
    referred_name: str = ""

class BroadcastIn(BaseModel):
    title: str
    message: str
    target_segment: str = "all"

class OfferIn(BaseModel):
    title: str
    description: str
    valid_till: str
    audience: str = "all"

class WhatsAppTemplateIn(BaseModel):
    template_type: str
    member_name: str = ""
    plan_name: str = ""
    offer_title: str = ""
    gym_name: str = ""

# ─── Auth Helpers ──────────────────────────────────
def hp(pw: str) -> str:
    return bcrypt.hashpw(pw.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

def vp(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode('utf-8'), hashed.encode('utf-8'))

def make_token(uid: str, email: str, role: str, hours=24) -> str:
    return jwt.encode({"sub": uid, "email": email, "role": role, "exp": datetime.now(timezone.utc) + timedelta(hours=hours), "type": "access"}, JWT_SECRET, algorithm=JWT_ALG)

def make_refresh(uid: str) -> str:
    return jwt.encode({"sub": uid, "exp": datetime.now(timezone.utc) + timedelta(days=7), "type": "refresh"}, JWT_SECRET, algorithm=JWT_ALG)

async def current_user(request: Request) -> dict:
    token = request.cookies.get("access_token")
    if not token:
        auth = request.headers.get("Authorization", "")
        if auth.startswith("Bearer "):
            token = auth[7:]
    if not token:
        raise HTTPException(401, "Not authenticated")
    try:
        p = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALG])
        if p.get("type") != "access":
            raise HTTPException(401, "Invalid token")
        u = await db.users.find_one({"user_id": p["sub"]}, {"_id": 0})
        if not u:
            raise HTTPException(401, "User not found")
        u.pop("password_hash", None)
        return u
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, "Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Invalid token")


async def require_gym_owner_access(gym_id: str, request: Request) -> dict:
    u = await current_user(request)
    if u["role"] not in ["owner", "super_admin"]:
        raise HTTPException(403, "Forbidden")
    if u["role"] == "owner" and u.get("gym_id") != gym_id:
        raise HTTPException(403, "You can only manage plans for your own gym")
    return u


def validate_plan_fields(plan_name: Optional[str] = None, duration_days: Optional[int] = None, price: Optional[float] = None):
    if plan_name is not None and not plan_name.strip():
        raise HTTPException(400, "Plan name is required")
    if duration_days is not None and duration_days <= 0:
        raise HTTPException(400, "Plan duration must be greater than 0")
    if price is not None and price < 0:
        raise HTTPException(400, "Plan price cannot be negative")


def normalize_payment_method(method: str) -> str:
    normalized = (method or "").strip().lower()
    allowed = {"card", "upi", "qr", "cash"}
    if normalized not in allowed:
        raise HTTPException(400, "Unsupported payment method")
    return normalized


def build_gateway_reference(prefix: str = "TX") -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return prefix + "".join(secrets.choice(alphabet) for _ in range(6))


async def build_cash_code(plan_name: str) -> str:
    cleaned = "".join(ch for ch in (plan_name or "").upper() if ch.isalnum())
    prefix = (cleaned[:2] or "CS").ljust(2, "X")
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    for _ in range(20):
        candidate = prefix + "".join(secrets.choice(alphabet) for _ in range(4))
        exists = await db.cash_payment_requests.count_documents({"cash_code": candidate}, limit=1)
        if not exists:
            return candidate
    raise HTTPException(500, "Could not generate unique cash payment code")


def razorpay_is_configured() -> bool:
    return bool(RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET)


def require_razorpay_configured():
    if not razorpay_is_configured():
        raise HTTPException(503, "Razorpay is disabled until RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET are set on the backend.")


def build_payment_return_url(request: Request, session_id: str) -> str:
    base_url = PAYMENT_RETURN_URL
    if not base_url:
        origin = (request.headers.get("origin") or "").strip()
        if origin.startswith("http://") or origin.startswith("https://"):
            base_url = origin.rstrip("/") + "/payment-return"
        else:
            public_origin = next((origin for origin in CORS_ORIGINS if origin.startswith("http")), "")
            if public_origin:
                base_url = public_origin.rstrip("/") + "/payment-return"
    if not base_url:
        raise HTTPException(500, "Set PAYMENT_RETURN_URL or include a public frontend origin in CORS_ORIGINS before starting Razorpay payments.")

    parsed = urlsplit(base_url)
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    query["session_id"] = session_id
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(query), parsed.fragment))


async def razorpay_request(method: str, path: str, payload: Optional[dict] = None):
    require_razorpay_configured()

    def send():
        response = requests.request(
            method.upper(),
            f"{RAZORPAY_BASE_URL}/{path.lstrip('/')}",
            auth=(RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET),
            json=payload,
            timeout=30,
        )
        if not response.ok:
            detail = response.text.strip()
            raise RuntimeError(detail[:400] or f"HTTP {response.status_code}")
        return response.json()

    try:
        return await asyncio.to_thread(send)
    except RuntimeError as exc:
        logger.error("Razorpay request failed: %s", exc)
        raise HTTPException(502, f"Razorpay request failed: {exc}")
    except requests.RequestException as exc:
        logger.error("Could not reach Razorpay: %s", exc)
        raise HTTPException(502, "Could not reach Razorpay")


def verify_razorpay_payment_link_signature(
    payment_link_id: str,
    payment_link_reference_id: str,
    payment_link_status: str,
    payment_id: str,
    signature: str,
) -> bool:
    if not RAZORPAY_KEY_SECRET:
        return False
    payload = "|".join([payment_link_id, payment_link_reference_id, payment_link_status, payment_id])
    expected = hmac.new(
        RAZORPAY_KEY_SECRET.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature)


def verify_razorpay_webhook_signature(body: bytes, signature: str) -> bool:
    if not RAZORPAY_WEBHOOK_SECRET:
        return False
    expected = hmac.new(
        RAZORPAY_WEBHOOK_SECRET.encode("utf-8"),
        body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature)


def clean_doc(doc: Optional[dict]) -> Optional[dict]:
    if not doc:
        return doc
    out = dict(doc)
    out.pop("_id", None)
    return out


def public_payment_session(session: Optional[dict]) -> Optional[dict]:
    session = clean_doc(session)
    if not session:
        return session
    return {
        "session_id": session.get("session_id"),
        "plan_id": session.get("plan_id"),
        "plan_name": session.get("plan_name"),
        "amount": session.get("amount"),
        "currency": session.get("currency", "INR"),
        "status": session.get("status"),
        "method_preference": session.get("method_preference"),
        "actual_method": session.get("actual_method"),
        "reference_id": session.get("reference_id"),
        "short_url": session.get("short_url"),
        "payment_id": session.get("payment_id"),
        "paid_at": session.get("paid_at"),
        "created_at": session.get("created_at"),
        "updated_at": session.get("updated_at"),
        "callback_url": session.get("callback_url"),
        "gateway": "razorpay",
    }


async def extract_razorpay_payment_details(link_data: dict) -> dict:
    payments = link_data.get("payments") or []
    for payment in payments:
        if str(payment.get("status", "")).lower() in {"captured", "authorized"}:
            return payment

    order_id = link_data.get("order_id")
    if order_id:
        order_payments = await razorpay_request("GET", f"/orders/{order_id}/payments")
        items = order_payments.get("items") or order_payments.get("payments") or []
        for payment in items:
            if str(payment.get("status", "")).lower() in {"captured", "authorized"}:
                return payment
    return {}


async def finalize_razorpay_payment_session(session: dict, link_data: dict, payment_data: Optional[dict], source: str):
    session = clean_doc(session) or {}
    if session.get("status") == "paid":
        stored = await db.razorpay_payment_links.find_one({"session_id": session["session_id"]}, {"_id": 0})
        return clean_doc(stored) or session

    plan = await db.membership_plans.find_one({"plan_id": session["plan_id"], "gym_id": session["gym_id"]}, {"_id": 0})
    if not plan:
        raise HTTPException(404, "Membership plan for this payment session was not found")

    member = await db.members.find_one({"gym_id": session["gym_id"], "member_id": session["member_id"]}, {"_id": 0})
    if not member:
        raise HTTPException(404, "Member for this payment session was not found")

    payment_data = payment_data or {}
    now = datetime.now(timezone.utc)
    end_date = (now + timedelta(days=plan["duration_days"])).isoformat()
    amount_paise = payment_data.get("amount") or link_data.get("amount") or int(round(float(session["amount"]) * 100))
    amount_rupees = round(float(amount_paise) / 100, 2)
    actual_method = (payment_data.get("method") or session.get("method_preference") or "card").strip().lower()
    payment_id = payment_data.get("id") or session.get("payment_id") or session["reference_id"]
    note = f"Razorpay payment via {source}"

    await db.members.update_one(
        {"gym_id": session["gym_id"], "member_id": session["member_id"]},
        {"$set": {
            "membership_status": "active",
            "membership_end_date": end_date,
            "plan_name": plan["plan_name"],
            "payment_status": "paid",
        }},
    )

    existing_payment = await db.payments.find_one({"reference_id": payment_id}, {"_id": 0})
    if not existing_payment:
        await db.payments.insert_one({
            "payment_id": f"pay_{uuid.uuid4().hex[:8]}",
            "gym_id": session["gym_id"],
            "member_id": session["member_id"],
            "amount": amount_rupees,
            "method": actual_method,
            "status": "completed",
            "plan_name": plan["plan_name"],
            "paid_at": now.isoformat(),
            "note": note,
            "reference_id": payment_id,
            "gateway": "razorpay",
            "gateway_link_id": session["razorpay_link_id"],
        })

    updates = {
        "status": "paid",
        "updated_at": now.isoformat(),
        "paid_at": now.isoformat(),
        "payment_id": payment_id,
        "actual_method": actual_method,
        "razorpay_status": link_data.get("status", "paid"),
        "razorpay_order_id": link_data.get("order_id") or session.get("razorpay_order_id"),
        "synced_via": source,
        "amount_paid": amount_rupees,
    }
    await db.razorpay_payment_links.update_one({"session_id": session["session_id"]}, {"$set": updates})
    stored = await db.razorpay_payment_links.find_one({"session_id": session["session_id"]}, {"_id": 0})
    return clean_doc(stored)


async def sync_razorpay_payment_session(session: dict, source: str = "poll"):
    session = clean_doc(session) or {}
    if session.get("status") == "paid":
        return session

    link_data = await razorpay_request("GET", f"/payment_links/{session['razorpay_link_id']}")
    status = str(link_data.get("status", session.get("status", ""))).lower()
    updates = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "razorpay_status": status,
        "short_url": link_data.get("short_url", session.get("short_url", "")),
        "razorpay_order_id": link_data.get("order_id") or session.get("razorpay_order_id"),
    }
    await db.razorpay_payment_links.update_one({"session_id": session["session_id"]}, {"$set": updates})

    if status == "paid":
        payment_data = await extract_razorpay_payment_details(link_data)
        return await finalize_razorpay_payment_session(session, link_data, payment_data, source)

    stored = await db.razorpay_payment_links.find_one({"session_id": session["session_id"]}, {"_id": 0})
    return clean_doc(stored)

# ─── Seed Import ──────────────────────────────────
from seed import seed_database

# ─── Lifespan ─────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        await db.users.create_index("email", unique=True)
        await db.users.create_index("user_id", unique=True)
        await db.users.create_index("google_sub", unique=True, sparse=True)
        await db.gyms.create_index("gym_id", unique=True)
        await db.gyms.create_index("code")
        await db.members.create_index([("gym_id", 1), ("member_id", 1)])
        await db.members.create_index([("gym_id", 1), ("user_id", 1)])
        await db.attendance_logs.create_index([("gym_id", 1), ("timestamp", -1)])
        await db.payments.create_index([("gym_id", 1), ("paid_at", -1)])
        await db.razorpay_payment_links.create_index([("session_id", 1)], unique=True)
        await db.razorpay_payment_links.create_index([("razorpay_link_id", 1)], unique=True)
        await db.razorpay_payment_links.create_index([("reference_id", 1)], unique=True)
        await db.razorpay_payment_links.create_index([("user_id", 1), ("created_at", -1)])
        if SEED_DATABASE:
            await seed_database(db)
        else:
            logger.info("Skipping seed data because SEED_DATABASE is disabled")
        logger.info("FitSync Gym API started")
    except Exception:
        logger.exception("Startup failed while connecting to MongoDB or preparing database indexes")
        raise
    yield
    client.close()

app = FastAPI(title="FitSync Gym API", lifespan=lifespan)
auth = APIRouter(prefix="/api/auth", tags=["Auth"])
api = APIRouter(prefix="/api", tags=["API"])


@app.get("/healthz", tags=["Infra"])
async def healthz():
    return {"status": "ok"}

# ─── Auth Routes ──────────────────────────────────
@auth.post("/register")
async def register(data: RegisterIn, response: Response):
    email = data.email.lower().strip()
    if await db.users.find_one({"email": email}):
        raise HTTPException(400, "Email already registered")
    uid = f"user_{uuid.uuid4().hex[:12]}"
    now = datetime.now(timezone.utc).isoformat()
    role = data.role if data.role in ["owner", "member"] else "member"
    user = {"user_id": uid, "email": email, "password_hash": hp(data.password), "name": data.name, "phone": data.phone, "role": role, "gym_id": None, "must_reset_password": False, "primary_auth_provider": "email", "linked_auth_providers": ["email"], "created_at": now, "updated_at": now, "last_login_at": now}
    await db.users.insert_one(user)
    tk = make_token(uid, email, role)
    rt = make_refresh(uid)
    user.pop("password_hash", None)
    user.pop("_id", None)
    return {"user": user, "access_token": tk, "refresh_token": rt}

@auth.post("/login")
async def login(data: LoginIn, response: Response):
    email = data.email.lower().strip()
    u = await db.users.find_one({"email": email}, {"_id": 0})
    if not u or not vp(data.password, u.get("password_hash", "")):
        raise HTTPException(401, "Invalid credentials")
    await db.users.update_one({"user_id": u["user_id"]}, {"$set": {"last_login_at": datetime.now(timezone.utc).isoformat()}})
    tk = make_token(u["user_id"], email, u["role"])
    rt = make_refresh(u["user_id"])
    u.pop("password_hash", None)
    return {"user": u, "access_token": tk, "refresh_token": rt}

@auth.get("/me")
async def me(request: Request):
    return await current_user(request)

@auth.post("/logout")
async def logout(response: Response):
    response.delete_cookie("access_token")
    response.delete_cookie("refresh_token")
    return {"message": "Logged out"}

@auth.post("/google-session")
async def google_session(data: GoogleSessionIn, response: Response):
    configured_client_ids = [client_id.strip() for client_id in os.environ.get("GOOGLE_CLIENT_IDS", "").split(",") if client_id.strip()]
    if not configured_client_ids:
        raise HTTPException(501, "Google sign-in is not configured yet. Set GOOGLE_CLIENT_IDS on the backend.")

    try:
        google_data = google_id_token.verify_oauth2_token(data.id_token, google_requests.Request())
        audience = (google_data.get("aud") or "").strip()
        if audience not in configured_client_ids:
            raise ValueError("Unexpected Google token audience")
        if not google_data.get("email_verified"):
            raise ValueError("Google account email is not verified")
        email = (google_data.get("email") or "").lower().strip()
        if not email:
            raise ValueError("Google account email missing")
    except Exception as e:
        logger.warning(f"Google auth verification failed: {e}")
        raise HTTPException(401, f"Google auth failed: {str(e)}")

    now = datetime.now(timezone.utc).isoformat()
    google_sub = google_data.get("sub", "")
    display_name = (google_data.get("name") or "").strip()
    existing = await db.users.find_one({"email": email}, {"_id": 0})
    if existing:
        linked_auth_providers = existing.get("linked_auth_providers") or []
        if "google" not in linked_auth_providers:
            linked_auth_providers = [*linked_auth_providers, "google"]
        updates = {
            "last_login_at": now,
            "updated_at": now,
            "linked_auth_providers": linked_auth_providers,
        }
        if display_name:
            updates["name"] = display_name
        if google_sub and not existing.get("google_sub"):
            updates["google_sub"] = google_sub
        if not existing.get("primary_auth_provider"):
            updates["primary_auth_provider"] = "google"
        await db.users.update_one({"user_id": existing["user_id"]}, {"$set": updates})
        u = await db.users.find_one({"user_id": existing["user_id"]}, {"_id": 0})
    else:
        uid = f"user_{uuid.uuid4().hex[:12]}"
        u = {
            "user_id": uid,
            "email": email,
            "password_hash": "",
            "name": display_name,
            "phone": "",
            "role": "",
            "gym_id": None,
            "must_reset_password": False,
            "primary_auth_provider": "google",
            "linked_auth_providers": ["google"],
            "google_sub": google_sub,
            "created_at": now,
            "updated_at": now,
            "last_login_at": now,
        }
        await db.users.insert_one(u)

    u.pop("password_hash", None)
    u.pop("_id", None)
    tk = make_token(u["user_id"], email, u.get("role", ""))
    rt = make_refresh(u["user_id"])
    return {"user": u, "access_token": tk, "refresh_token": rt}

@auth.post("/reset-password")
async def reset_pw(data: ResetPwIn, request: Request):
    u = await current_user(request)
    await db.users.update_one({"user_id": u["user_id"]}, {"$set": {"password_hash": hp(data.new_password), "must_reset_password": False, "updated_at": datetime.now(timezone.utc).isoformat()}})
    return {"message": "Password updated"}

@auth.post("/set-role")
async def set_role(data: SetRoleIn, request: Request):
    u = await current_user(request)
    if data.role not in ["owner", "member", "staff"]:
        raise HTTPException(400, "Invalid role")
    await db.users.update_one({"user_id": u["user_id"]}, {"$set": {"role": data.role, "updated_at": datetime.now(timezone.utc).isoformat()}})
    updated = await db.users.find_one({"user_id": u["user_id"]}, {"_id": 0})
    updated.pop("password_hash", None)
    return updated

# ─── Gym Routes ───────────────────────────────────
@api.post("/gyms")
async def create_gym(data: GymCreateIn, request: Request):
    u = await current_user(request)
    gid = f"gym_{uuid.uuid4().hex[:8]}"
    code = uuid.uuid4().hex[:6].upper()
    gym = {"gym_id": gid, "name": data.name, "code": code, "owner_id": u["user_id"], "address": data.address, "phone": data.phone, "active": True, "subscription_status": "trial", "created_at": datetime.now(timezone.utc).isoformat()}
    await db.gyms.insert_one(gym)
    await db.users.update_one({"user_id": u["user_id"]}, {"$set": {"role": "owner", "gym_id": gid}})
    gym.pop("_id", None)
    return gym

@api.get("/gyms/{gym_id}")
async def get_gym(gym_id: str, request: Request):
    g = await db.gyms.find_one({"gym_id": gym_id}, {"_id": 0})
    if not g:
        raise HTTPException(404, "Gym not found")
    return g

@api.get("/gyms/code/{code}")
async def get_gym_by_code(code: str):
    g = await db.gyms.find_one({"code": code.upper()}, {"_id": 0})
    if not g:
        raise HTTPException(404, "Gym not found")
    return g

@api.post("/gyms/join")
async def join_gym(data: JoinGymIn, request: Request):
    u = await current_user(request)
    g = await db.gyms.find_one({"code": data.gym_code.upper()}, {"_id": 0})
    if not g:
        raise HTTPException(404, "Invalid gym code")
    existing = await db.members.find_one({"gym_id": g["gym_id"], "user_id": u["user_id"]})
    if existing:
        raise HTTPException(400, "Already a member of this gym")
    mid = f"mem_{uuid.uuid4().hex[:8]}"
    member = {"member_id": mid, "user_id": u["user_id"], "gym_id": g["gym_id"], "name": u["name"], "email": u["email"], "phone": u.get("phone", ""), "membership_status": "none", "membership_end_date": None, "plan_name": None, "payment_status": "none", "joined_at": datetime.now(timezone.utc).isoformat(), "suspended": False}
    await db.members.insert_one(member)
    await db.users.update_one({"user_id": u["user_id"]}, {"$set": {"role": "member", "gym_id": g["gym_id"]}})
    await db.attendance_status.insert_one({"gym_id": g["gym_id"], "member_id": mid, "checked_in": False, "last_scan_at": None})
    await db.notifications.insert_one({"notification_id": f"notif_{uuid.uuid4().hex[:8]}", "gym_id": g["gym_id"], "user_id": u["user_id"], "title": "Welcome!", "message": f"Welcome to {g['name']}! Check out membership plans.", "type": "welcome", "read": False, "created_at": datetime.now(timezone.utc).isoformat()})
    member.pop("_id", None)
    return member

# ─── Member Routes ────────────────────────────────
@api.get("/gyms/{gym_id}/members")
async def list_members(gym_id: str, request: Request):
    await current_user(request)
    return await db.members.find({"gym_id": gym_id}, {"_id": 0}).to_list(500)

@api.post("/gyms/{gym_id}/members")
async def add_member(gym_id: str, data: MemberCreateIn, request: Request):
    u = await current_user(request)
    if u["role"] not in ["owner", "super_admin"]:
        raise HTTPException(403, "Forbidden")
    uid = f"user_{uuid.uuid4().hex[:12]}"
    now = datetime.now(timezone.utc).isoformat()
    pw = data.temporary_password or "Temp@123"
    user_doc = {"user_id": uid, "email": data.email.lower(), "password_hash": hp(pw), "name": data.name, "phone": data.phone, "role": "member", "gym_id": gym_id, "must_reset_password": True, "primary_auth_provider": "email", "linked_auth_providers": ["email"], "created_at": now, "updated_at": now, "last_login_at": None}
    try:
        await db.users.insert_one(user_doc)
    except Exception:
        raise HTTPException(400, "Email already exists")
    mid = f"mem_{uuid.uuid4().hex[:8]}"
    member = {"member_id": mid, "user_id": uid, "gym_id": gym_id, "name": data.name, "email": data.email.lower(), "phone": data.phone, "membership_status": "none", "membership_end_date": None, "plan_name": None, "payment_status": "none", "joined_at": now, "suspended": False}
    await db.members.insert_one(member)
    await db.attendance_status.insert_one({"gym_id": gym_id, "member_id": mid, "checked_in": False, "last_scan_at": None})
    member.pop("_id", None)
    return member

@api.put("/gyms/{gym_id}/members/{member_id}")
async def update_member(gym_id: str, member_id: str, data: MemberUpdateIn, request: Request):
    u = await current_user(request)
    if u["role"] not in ["owner", "super_admin"]:
        raise HTTPException(403, "Forbidden")
    updates = {k: v for k, v in data.model_dump().items() if v is not None}
    if updates:
        await db.members.update_one({"gym_id": gym_id, "member_id": member_id}, {"$set": updates})
    return await db.members.find_one({"gym_id": gym_id, "member_id": member_id}, {"_id": 0})

@api.get("/gyms/{gym_id}/members/search")
async def search_members(gym_id: str, q: str = "", request: Request = None):
    if request:
        await current_user(request)
    if not q:
        return await db.members.find({"gym_id": gym_id}, {"_id": 0}).to_list(50)
    return await db.members.find({"gym_id": gym_id, "$or": [{"name": {"$regex": q, "$options": "i"}}, {"member_id": {"$regex": q, "$options": "i"}}, {"email": {"$regex": q, "$options": "i"}}]}, {"_id": 0}).to_list(50)

# ─── Staff Routes ─────────────────────────────────
@api.get("/gyms/{gym_id}/staff")
async def list_staff(gym_id: str, request: Request):
    await current_user(request)
    return await db.staff.find({"gym_id": gym_id}, {"_id": 0}).to_list(100)

@api.post("/gyms/{gym_id}/staff")
async def add_staff(gym_id: str, data: StaffCreateIn, request: Request):
    u = await current_user(request)
    if u["role"] not in ["owner", "super_admin"]:
        raise HTTPException(403, "Forbidden")
    uid = f"user_{uuid.uuid4().hex[:12]}"
    now = datetime.now(timezone.utc).isoformat()
    pw = data.temporary_password or "Staff@123"
    user_doc = {"user_id": uid, "email": data.email.lower(), "password_hash": hp(pw), "name": data.name, "phone": data.phone, "role": "staff", "gym_id": gym_id, "must_reset_password": True, "primary_auth_provider": "email", "linked_auth_providers": ["email"], "created_at": now, "updated_at": now, "last_login_at": None}
    try:
        await db.users.insert_one(user_doc)
    except Exception:
        raise HTTPException(400, "Email already exists")
    sid = f"staff_{uuid.uuid4().hex[:8]}"
    staff = {"staff_id": sid, "user_id": uid, "gym_id": gym_id, "name": data.name, "email": data.email.lower(), "phone": data.phone, "active": True, "created_at": now}
    await db.staff.insert_one(staff)
    staff.pop("_id", None)
    return staff

# ─── Plan Routes ──────────────────────────────────
@api.get("/gyms/{gym_id}/plans")
async def list_plans(gym_id: str):
    return await db.membership_plans.find({"gym_id": gym_id, "active": True}, {"_id": 0}).sort("duration_days", 1).to_list(50)

@api.get("/gyms/{gym_id}/plans/manage")
async def list_manageable_plans(gym_id: str, request: Request):
    await require_gym_owner_access(gym_id, request)
    return await db.membership_plans.find({"gym_id": gym_id}, {"_id": 0}).sort("created_at", -1).to_list(100)

@api.post("/gyms/{gym_id}/plans")
async def create_plan(gym_id: str, data: PlanIn, request: Request):
    await require_gym_owner_access(gym_id, request)
    validate_plan_fields(plan_name=data.plan_name, duration_days=data.duration_days, price=data.price)
    pid = f"plan_{uuid.uuid4().hex[:8]}"
    now = datetime.now(timezone.utc).isoformat()
    plan = {"plan_id": pid, "gym_id": gym_id, "plan_name": data.plan_name.strip(), "duration_days": data.duration_days, "price": data.price, "active": data.active, "created_at": now, "updated_at": now}
    await db.membership_plans.insert_one(plan)
    plan.pop("_id", None)
    return plan

@api.put("/gyms/{gym_id}/plans/{plan_id}")
async def update_plan(gym_id: str, plan_id: str, data: PlanUpdateIn, request: Request):
    await require_gym_owner_access(gym_id, request)
    updates = {k: v for k, v in data.model_dump().items() if v is not None}
    if not updates:
        raise HTTPException(400, "No plan updates provided")
    validate_plan_fields(
        plan_name=updates.get("plan_name"),
        duration_days=updates.get("duration_days"),
        price=updates.get("price"),
    )
    if "plan_name" in updates:
        updates["plan_name"] = updates["plan_name"].strip()
    updates["updated_at"] = datetime.now(timezone.utc).isoformat()
    result = await db.membership_plans.update_one({"gym_id": gym_id, "plan_id": plan_id}, {"$set": updates})
    if not result.matched_count:
        raise HTTPException(404, "Plan not found")
    return await db.membership_plans.find_one({"gym_id": gym_id, "plan_id": plan_id}, {"_id": 0})

@api.delete("/gyms/{gym_id}/plans/{plan_id}")
async def delete_plan(gym_id: str, plan_id: str, request: Request):
    await require_gym_owner_access(gym_id, request)
    result = await db.membership_plans.delete_one({"gym_id": gym_id, "plan_id": plan_id})
    if not result.deleted_count:
        raise HTTPException(404, "Plan not found")
    return {"message": "Plan deleted"}

# ─── Attendance Routes ────────────────────────────
@api.post("/gyms/{gym_id}/attendance/scan")
async def scan_attendance(gym_id: str, data: ScanIn, request: Request):
    await current_user(request)
    member = await db.members.find_one({"gym_id": gym_id, "member_id": data.member_id}, {"_id": 0})
    if not member:
        raise HTTPException(404, "Member not found")
    if member.get("suspended"):
        raise HTTPException(400, "Member suspended")
    status = await db.attendance_status.find_one({"gym_id": gym_id, "member_id": data.member_id})
    if status and status.get("last_scan_at"):
        last = datetime.fromisoformat(status["last_scan_at"]) if isinstance(status["last_scan_at"], str) else status["last_scan_at"]
        if last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
        if (datetime.now(timezone.utc) - last).total_seconds() < 30:
            raise HTTPException(400, "Duplicate scan, wait 30 seconds")
    checked_in = not (status.get("checked_in", False) if status else False)
    now = datetime.now(timezone.utc).isoformat()
    await db.attendance_status.update_one({"gym_id": gym_id, "member_id": data.member_id}, {"$set": {"checked_in": checked_in, "last_scan_at": now}}, upsert=True)
    log = {"log_id": f"log_{uuid.uuid4().hex[:8]}", "gym_id": gym_id, "member_id": data.member_id, "member_name": member["name"], "type": "check_in" if checked_in else "check_out", "method": data.method, "timestamp": now}
    await db.attendance_logs.insert_one(log)
    log.pop("_id", None)
    return {"status": "checked_in" if checked_in else "checked_out", "member_name": member["name"], "log": log}

@api.get("/gyms/{gym_id}/attendance/today")
async def today_attendance(gym_id: str, request: Request):
    await current_user(request)
    today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    return await db.attendance_logs.find({"gym_id": gym_id, "timestamp": {"$gte": today}}, {"_id": 0}).sort("timestamp", -1).to_list(500)

@api.get("/gyms/{gym_id}/attendance/logs")
async def attendance_logs(gym_id: str, request: Request, limit: int = 100):
    await current_user(request)
    return await db.attendance_logs.find({"gym_id": gym_id}, {"_id": 0}).sort("timestamp", -1).to_list(limit)

@api.get("/gyms/{gym_id}/attendance/status/{member_id}")
async def attendance_status(gym_id: str, member_id: str):
    s = await db.attendance_status.find_one({"gym_id": gym_id, "member_id": member_id}, {"_id": 0})
    return s or {"checked_in": False, "last_scan_at": None}

@api.get("/members/{member_id}/attendance")
async def member_attendance(member_id: str, request: Request, limit: int = 50):
    await current_user(request)
    return await db.attendance_logs.find({"member_id": member_id}, {"_id": 0}).sort("timestamp", -1).to_list(limit)

# ─── Payment Routes ───────────────────────────────
@api.get("/gyms/{gym_id}/payments")
async def list_payments(gym_id: str, request: Request, limit: int = 100):
    await current_user(request)
    return await db.payments.find({"gym_id": gym_id}, {"_id": 0}).sort("paid_at", -1).to_list(limit)

@api.post("/gyms/{gym_id}/payments")
async def record_payment(gym_id: str, data: PaymentIn, request: Request):
    u = await current_user(request)
    if u["role"] not in ["owner", "super_admin"]:
        raise HTTPException(403, "Forbidden")
    method = normalize_payment_method(data.method)
    pay = {"payment_id": f"pay_{uuid.uuid4().hex[:8]}", "gym_id": gym_id, "member_id": data.member_id, "amount": data.amount, "method": method, "status": "completed", "plan_name": data.plan_name, "paid_at": datetime.now(timezone.utc).isoformat(), "note": data.note, "reference_id": build_gateway_reference(method[:2].upper())}
    await db.payments.insert_one(pay)
    pay.pop("_id", None)
    return pay


@app.post("/api/payments/razorpay/webhook", tags=["Payments"])
async def razorpay_webhook(request: Request):
    if not RAZORPAY_WEBHOOK_SECRET:
        raise HTTPException(503, "Razorpay webhook secret is not configured")

    body = await request.body()
    signature = request.headers.get("X-Razorpay-Signature", "")
    if not verify_razorpay_webhook_signature(body, signature):
        raise HTTPException(401, "Invalid Razorpay webhook signature")

    try:
        event = json.loads(body.decode("utf-8"))
    except json.JSONDecodeError:
        raise HTTPException(400, "Invalid webhook payload")

    event_name = event.get("event", "")
    if event_name != "payment_link.paid":
        return {"received": True, "ignored": event_name}

    link_entity = (((event.get("payload") or {}).get("payment_link") or {}).get("entity") or {})
    payment_entity = (((event.get("payload") or {}).get("payment") or {}).get("entity") or {})
    reference_id = link_entity.get("reference_id")
    session = None
    if reference_id:
        session = await db.razorpay_payment_links.find_one({"reference_id": reference_id}, {"_id": 0})
    if not session and link_entity.get("id"):
        session = await db.razorpay_payment_links.find_one({"razorpay_link_id": link_entity["id"]}, {"_id": 0})
    if not session:
        return {"received": True, "ignored": "unknown_session"}

    await finalize_razorpay_payment_session(session, link_entity, payment_entity, "webhook")
    return {"received": True}

# ─── Cash Request Routes ─────────────────────────
@api.post("/gyms/{gym_id}/cash-requests")
async def create_cash_request(gym_id: str, data: CashReqIn, request: Request):
    u = await current_user(request)
    plan = await db.membership_plans.find_one({"plan_id": data.plan_id, "gym_id": gym_id}, {"_id": 0})
    if not plan:
        raise HTTPException(404, "Plan not found")
    member = await db.members.find_one({"gym_id": gym_id, "user_id": u["user_id"]}, {"_id": 0})
    if not member:
        raise HTTPException(404, "Member not found")
    existing_pending = await db.cash_payment_requests.find_one(
        {"gym_id": gym_id, "member_id": member["member_id"], "plan_id": data.plan_id, "status": "pending"},
        {"_id": 0},
    )
    if existing_pending:
        existing_expiry = datetime.fromisoformat(existing_pending["expires_at"])
        if existing_expiry.tzinfo is None:
            existing_expiry = existing_expiry.replace(tzinfo=timezone.utc)
        if existing_expiry > datetime.now(timezone.utc):
            return existing_pending
        await db.cash_payment_requests.update_one(
            {"request_id": existing_pending["request_id"]},
            {"$set": {"status": "expired"}},
        )
    rid = f"req_{uuid.uuid4().hex[:8]}"
    now = datetime.now(timezone.utc)
    cash_code = await build_cash_code(plan["plan_name"])
    req_doc = {"request_id": rid, "gym_id": gym_id, "member_id": member["member_id"], "member_name": member["name"], "plan_id": data.plan_id, "plan_name": plan["plan_name"], "amount": plan["price"], "status": "pending", "cash_code": cash_code, "expires_at": (now + timedelta(hours=24)).isoformat(), "created_at": now.isoformat(), "resolved_at": None, "resolved_by": None}
    await db.cash_payment_requests.insert_one(req_doc)
    req_doc.pop("_id", None)
    return req_doc

@api.get("/gyms/{gym_id}/cash-requests")
async def list_cash_requests(gym_id: str, request: Request):
    await current_user(request)
    reqs = await db.cash_payment_requests.find({"gym_id": gym_id}, {"_id": 0}).sort("created_at", -1).to_list(100)
    now = datetime.now(timezone.utc)
    for r in reqs:
        if r["status"] == "pending":
            exp = datetime.fromisoformat(r["expires_at"])
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if now > exp:
                r["status"] = "expired"
                await db.cash_payment_requests.update_one({"request_id": r["request_id"]}, {"$set": {"status": "expired"}})
    return reqs

@api.put("/gyms/{gym_id}/cash-requests/{request_id}/approve")
async def approve_cash_request(gym_id: str, request_id: str, request: Request):
    u = await current_user(request)
    if u["role"] not in ["owner", "super_admin"]:
        raise HTTPException(403, "Forbidden")
    req = await db.cash_payment_requests.find_one({"request_id": request_id, "gym_id": gym_id}, {"_id": 0})
    if not req:
        raise HTTPException(404, "Request not found")
    if req["status"] != "pending":
        raise HTTPException(400, f"Request already {req['status']}")
    now = datetime.now(timezone.utc)
    exp = datetime.fromisoformat(req["expires_at"])
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if now > exp:
        await db.cash_payment_requests.update_one({"request_id": request_id}, {"$set": {"status": "expired"}})
        raise HTTPException(400, "Request expired")
    plan = await db.membership_plans.find_one({"plan_id": req["plan_id"]}, {"_id": 0})
    end_date = (now + timedelta(days=plan["duration_days"])).isoformat()
    await db.members.update_one({"gym_id": gym_id, "member_id": req["member_id"]}, {"$set": {"membership_status": "active", "membership_end_date": end_date, "plan_name": req["plan_name"], "payment_status": "paid"}})
    await db.cash_payment_requests.update_one({"request_id": request_id}, {"$set": {"status": "approved", "resolved_at": now.isoformat(), "resolved_by": u["user_id"]}})
    await db.payments.insert_one({"payment_id": f"pay_{uuid.uuid4().hex[:8]}", "gym_id": gym_id, "member_id": req["member_id"], "amount": req["amount"], "method": "cash", "status": "completed", "plan_name": req["plan_name"], "paid_at": now.isoformat(), "note": "Cash payment approved", "reference_id": req.get("cash_code", "")})
    return {"message": "Approved"}

@api.put("/gyms/{gym_id}/cash-requests/{request_id}/reject")
async def reject_cash_request(gym_id: str, request_id: str, request: Request):
    u = await current_user(request)
    if u["role"] not in ["owner", "super_admin"]:
        raise HTTPException(403, "Forbidden")
    await db.cash_payment_requests.update_one({"request_id": request_id, "gym_id": gym_id}, {"$set": {"status": "rejected", "resolved_at": datetime.now(timezone.utc).isoformat(), "resolved_by": u["user_id"]}})
    return {"message": "Rejected"}

# ─── Analytics Routes ─────────────────────────────
@api.get("/gyms/{gym_id}/analytics/kpis")
async def gym_kpis(gym_id: str, request: Request):
    await current_user(request)
    total = await db.members.count_documents({"gym_id": gym_id})
    active = await db.members.count_documents({"gym_id": gym_id, "membership_status": "active"})
    expired = await db.members.count_documents({"gym_id": gym_id, "membership_status": "expired"})
    live = await db.attendance_status.count_documents({"gym_id": gym_id, "checked_in": True})
    now = datetime.now(timezone.utc)
    week = (now + timedelta(days=7)).isoformat()
    expiring = await db.members.count_documents({"gym_id": gym_id, "membership_status": "active", "membership_end_date": {"$lte": week, "$gte": now.isoformat()}})
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).isoformat()
    payments = await db.payments.find({"gym_id": gym_id, "paid_at": {"$gte": month_start}, "status": "completed"}, {"_id": 0, "amount": 1}).to_list(1000)
    monthly_revenue = sum(p["amount"] for p in payments)
    today = now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    today_checkins = await db.attendance_logs.count_documents({"gym_id": gym_id, "type": "check_in", "timestamp": {"$gte": today}})
    pending_cash = await db.cash_payment_requests.count_documents({"gym_id": gym_id, "status": "pending"})
    return {"total_members": total, "active_members": active, "expired_members": expired, "live_crowd": live, "expiring_soon": expiring, "monthly_revenue": round(monthly_revenue, 2), "today_checkins": today_checkins, "pending_cash_requests": pending_cash}

@api.get("/gyms/{gym_id}/analytics/attendance-chart")
async def attendance_chart(gym_id: str, request: Request):
    await current_user(request)
    now = datetime.now(timezone.utc)
    data = []
    for i in range(7):
        d = now - timedelta(days=6 - i)
        start = d.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
        end = d.replace(hour=23, minute=59, second=59, microsecond=0).isoformat()
        count = await db.attendance_logs.count_documents({"gym_id": gym_id, "type": "check_in", "timestamp": {"$gte": start, "$lte": end}})
        data.append({"day": d.strftime("%a"), "date": d.strftime("%m/%d"), "count": count})
    return data

@api.get("/gyms/{gym_id}/analytics/revenue-chart")
async def revenue_chart(gym_id: str, request: Request):
    await current_user(request)
    now = datetime.now(timezone.utc)
    data = []
    for i in range(6):
        if i == 0:
            d = now
        else:
            d = now.replace(day=1) - timedelta(days=30 * i)
        start = d.replace(day=1, hour=0, minute=0, second=0, microsecond=0).isoformat()
        next_m = (d.replace(day=28) + timedelta(days=4)).replace(day=1)
        end = next_m.isoformat()
        payments = await db.payments.find({"gym_id": gym_id, "paid_at": {"$gte": start, "$lt": end}, "status": "completed"}, {"_id": 0, "amount": 1}).to_list(1000)
        total = sum(p["amount"] for p in payments)
        data.append({"month": d.strftime("%b"), "revenue": round(total, 2)})
    return list(reversed(data))

@api.get("/gyms/{gym_id}/analytics/risk-members")
async def risk_members(gym_id: str, request: Request):
    await current_user(request)
    members = await db.members.find({"gym_id": gym_id, "membership_status": "active"}, {"_id": 0}).to_list(500)
    now = datetime.now(timezone.utc)
    risks = []
    for m in members:
        risk = "low"
        reasons = []
        if m.get("membership_end_date"):
            end = datetime.fromisoformat(m["membership_end_date"])
            if end.tzinfo is None:
                end = end.replace(tzinfo=timezone.utc)
            days_left = (end - now).days
            if days_left <= 7:
                risk = "high"
                reasons.append(f"Expiring in {days_left} days")
            elif days_left <= 15:
                if risk != "high":
                    risk = "medium"
                reasons.append(f"Expiring in {days_left} days")
        ten_days_ago = (now - timedelta(days=10)).isoformat()
        recent = await db.attendance_logs.count_documents({"member_id": m["member_id"], "type": "check_in", "timestamp": {"$gte": ten_days_ago}})
        if recent == 0:
            risk = "high"
            reasons.append("No attendance in 10 days")
        if risk != "low":
            risks.append({"member_id": m["member_id"], "name": m["name"], "risk": risk, "reasons": reasons})
    return sorted(risks, key=lambda x: 0 if x["risk"] == "high" else 1)

# ─── AI Assistant ─────────────────────────────────
@api.post("/gyms/{gym_id}/assistant/chat")
async def assistant_chat(gym_id: str, data: AssistantIn, request: Request):
    u = await current_user(request)
    try:
        total = await db.members.count_documents({"gym_id": gym_id})
        active = await db.members.count_documents({"gym_id": gym_id, "membership_status": "active"})
        expired = await db.members.count_documents({"gym_id": gym_id, "membership_status": "expired"})
        now = datetime.now(timezone.utc)
        week = (now + timedelta(days=7)).isoformat()
        expiring = await db.members.count_documents({"gym_id": gym_id, "membership_status": "active", "membership_end_date": {"$lte": week}})
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).isoformat()
        pmts = await db.payments.find({"gym_id": gym_id, "paid_at": {"$gte": month_start}}, {"_id": 0, "amount": 1}).to_list(1000)
        revenue = sum(p["amount"] for p in pmts)
        live = await db.attendance_status.count_documents({"gym_id": gym_id, "checked_in": True})
        system_msg = f"""You are FitSync Gym AI Assistant. Current gym data:
- Total members: {total}, Active: {active}, Expired: {expired}
- Expiring within 7 days: {expiring}
- Monthly revenue: ${revenue:.2f}
- Currently in gym: {live}
Answer concisely about gym operations. Provide actionable insights."""
        gemini_api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not gemini_api_key:
            return {"response": "AI assistant is disabled until you set your own GEMINI_API_KEY on the backend."}

        model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
        ai_client = genai.Client(api_key=gemini_api_key)
        resp = await asyncio.to_thread(
            ai_client.models.generate_content,
            model=model,
            contents=data.message,
            config=genai_types.GenerateContentConfig(
                system_instruction=system_msg,
                thinking_config=genai_types.ThinkingConfig(thinking_budget=0),
            ),
        )

        answer = (getattr(resp, "text", "") or "").strip()
        return {"response": answer or "AI assistant returned an empty response."}
    except Exception as e:
        logger.error(f"AI error: {e}")
        return {"response": f"AI assistant temporarily unavailable. Error: {str(e)}"}

# ─── Admin Routes ─────────────────────────────────
@api.get("/admin/gyms")
async def admin_list_gyms(request: Request):
    u = await current_user(request)
    if u["role"] != "super_admin":
        raise HTTPException(403, "Forbidden")
    gyms = await db.gyms.find({}, {"_id": 0}).to_list(500)
    for g in gyms:
        g["member_count"] = await db.members.count_documents({"gym_id": g["gym_id"]})
        g["active_members"] = await db.members.count_documents({"gym_id": g["gym_id"], "membership_status": "active"})
    return gyms

@api.get("/admin/stats")
async def admin_stats(request: Request):
    u = await current_user(request)
    if u["role"] != "super_admin":
        raise HTTPException(403, "Forbidden")
    total_gyms = await db.gyms.count_documents({})
    active_gyms = await db.gyms.count_documents({"active": True})
    total_members = await db.members.count_documents({})
    pmts = await db.payments.find({}, {"_id": 0, "amount": 1}).to_list(10000)
    total_revenue = sum(p["amount"] for p in pmts)
    return {"total_gyms": total_gyms, "active_gyms": active_gyms, "total_members": total_members, "total_revenue": round(total_revenue, 2)}

@api.put("/admin/gyms/{gym_id}/toggle")
async def toggle_gym(gym_id: str, request: Request):
    u = await current_user(request)
    if u["role"] != "super_admin":
        raise HTTPException(403, "Forbidden")
    gym = await db.gyms.find_one({"gym_id": gym_id}, {"_id": 0})
    if not gym:
        raise HTTPException(404, "Gym not found")
    new_active = not gym["active"]
    await db.gyms.update_one({"gym_id": gym_id}, {"$set": {"active": new_active}})
    return {"gym_id": gym_id, "active": new_active}

# ─── Notification Routes ─────────────────────────
@api.get("/notifications")
async def list_notifications(request: Request, limit: int = 50):
    u = await current_user(request)
    return await db.notifications.find({"user_id": u["user_id"]}, {"_id": 0}).sort("created_at", -1).to_list(limit)

@api.put("/notifications/{notification_id}/read")
async def mark_read(notification_id: str, request: Request):
    u = await current_user(request)
    await db.notifications.update_one({"notification_id": notification_id, "user_id": u["user_id"]}, {"$set": {"read": True}})
    return {"message": "Read"}

# ─── Member Self-Service ─────────────────────────
@api.get("/member/me")
async def get_my_membership(request: Request):
    u = await current_user(request)
    if not u.get("gym_id"):
        raise HTTPException(404, "Not in a gym")
    member = await db.members.find_one({"gym_id": u["gym_id"], "user_id": u["user_id"]}, {"_id": 0})
    if not member:
        raise HTTPException(404, "Member not found")
    status = await db.attendance_status.find_one({"gym_id": u["gym_id"], "member_id": member["member_id"]}, {"_id": 0})
    member["checked_in"] = status.get("checked_in", False) if status else False
    return member

@api.post("/member/purchase-plan")
async def purchase_plan(data: PurchasePlanIn, request: Request):
    u = await current_user(request)
    if not u.get("gym_id"):
        raise HTTPException(400, "Not in a gym")
    plan = await db.membership_plans.find_one({"plan_id": data.plan_id, "gym_id": u["gym_id"]}, {"_id": 0})
    if not plan:
        raise HTTPException(404, "Plan not found")
    member = await db.members.find_one({"gym_id": u["gym_id"], "user_id": u["user_id"]}, {"_id": 0})
    if not member:
        raise HTTPException(404, "Member not found")
    now = datetime.now(timezone.utc)
    end = (now + timedelta(days=plan["duration_days"])).isoformat()
    payment_method = normalize_payment_method(data.method)
    payment_reference = build_gateway_reference(payment_method[:2].upper())
    await db.members.update_one({"member_id": member["member_id"]}, {"$set": {"membership_status": "active", "membership_end_date": end, "plan_name": plan["plan_name"], "payment_status": "paid"}})
    await db.payments.insert_one({"payment_id": f"pay_{uuid.uuid4().hex[:8]}", "gym_id": u["gym_id"], "member_id": member["member_id"], "amount": plan["price"], "method": payment_method, "status": "completed", "plan_name": plan["plan_name"], "paid_at": now.isoformat(), "note": f"{payment_method.upper()} purchase", "reference_id": payment_reference})
    return {"message": "Plan activated", "end_date": end, "method": payment_method, "reference_id": payment_reference}


@api.post("/member/razorpay/payment-links")
async def create_member_razorpay_payment_link(data: RazorpayPaymentLinkIn, request: Request):
    u = await current_user(request)
    require_razorpay_configured()
    if not u.get("gym_id"):
        raise HTTPException(400, "Not in a gym")

    plan = await db.membership_plans.find_one({"plan_id": data.plan_id, "gym_id": u["gym_id"]}, {"_id": 0})
    if not plan:
        raise HTTPException(404, "Plan not found")

    member = await db.members.find_one({"gym_id": u["gym_id"], "user_id": u["user_id"]}, {"_id": 0})
    if not member:
        raise HTTPException(404, "Member not found")

    method = normalize_payment_method(data.method)
    if method == "cash":
        raise HTTPException(400, "Use the cash request flow for cash payments")

    existing_items = await db.razorpay_payment_links.find(
        {"user_id": u["user_id"], "gym_id": u["gym_id"], "plan_id": data.plan_id, "status": {"$in": ["created", "issued"]}},
        {"_id": 0},
    ).sort("created_at", -1).to_list(1)
    if existing_items:
        existing = await sync_razorpay_payment_session(existing_items[0], "reuse")
        if existing and existing.get("status") in {"created", "issued"}:
            return public_payment_session(existing)

    session_id = f"rpl_{uuid.uuid4().hex[:12]}"
    reference_id = f"fs_{uuid.uuid4().hex[:12]}"
    callback_url = build_payment_return_url(request, session_id)
    amount_paise = int(round(float(plan["price"]) * 100))

    payload = {
        "amount": amount_paise,
        "currency": "INR",
        "accept_partial": False,
        "reference_id": reference_id,
        "description": f"{plan['plan_name']} membership for {member['name']}",
        "customer": {
            "name": member["name"],
            "email": u["email"],
            "contact": member.get("phone") or u.get("phone") or "",
        },
        "notify": {"sms": False, "email": False},
        "reminder_enable": False,
        "callback_url": callback_url,
        "callback_method": "get",
        "notes": {
            "gym_id": u["gym_id"],
            "member_id": member["member_id"],
            "plan_id": plan["plan_id"],
            "plan_name": plan["plan_name"],
            "user_id": u["user_id"],
            "preferred_method": method,
        },
    }
    link = await razorpay_request("POST", "/payment_links", payload)
    if not link.get("id") or not link.get("short_url"):
        raise HTTPException(502, "Razorpay did not return a usable payment link")
    now = datetime.now(timezone.utc).isoformat()
    session = {
        "session_id": session_id,
        "user_id": u["user_id"],
        "gym_id": u["gym_id"],
        "member_id": member["member_id"],
        "plan_id": plan["plan_id"],
        "plan_name": plan["plan_name"],
        "amount": float(plan["price"]),
        "currency": "INR",
        "status": str(link.get("status", "created")).lower(),
        "method_preference": method,
        "reference_id": reference_id,
        "callback_url": callback_url,
        "short_url": link.get("short_url", ""),
        "razorpay_link_id": link.get("id", ""),
        "razorpay_order_id": link.get("order_id"),
        "razorpay_status": str(link.get("status", "created")).lower(),
        "created_at": now,
        "updated_at": now,
        "paid_at": None,
        "payment_id": None,
        "actual_method": None,
        "gateway": "razorpay",
    }
    await db.razorpay_payment_links.insert_one(session)
    return public_payment_session(session)


@api.get("/member/razorpay/payment-links/{session_id}")
async def get_member_razorpay_payment_link(session_id: str, request: Request):
    u = await current_user(request)
    session = await db.razorpay_payment_links.find_one({"session_id": session_id, "user_id": u["user_id"]}, {"_id": 0})
    if not session:
        raise HTTPException(404, "Payment session not found")
    synced = await sync_razorpay_payment_session(session, "poll")
    return public_payment_session(synced)


@api.post("/member/razorpay/verify-return")
async def verify_member_razorpay_return(data: RazorpayReturnVerifyIn, request: Request):
    u = await current_user(request)
    require_razorpay_configured()
    session = await db.razorpay_payment_links.find_one({"session_id": data.session_id, "user_id": u["user_id"]}, {"_id": 0})
    if not session:
        raise HTTPException(404, "Payment session not found")
    if data.razorpay_payment_link_id != session.get("razorpay_link_id"):
        raise HTTPException(400, "Unexpected Razorpay payment link")
    if data.razorpay_payment_link_reference_id != session.get("reference_id"):
        raise HTTPException(400, "Unexpected Razorpay payment reference")
    if not verify_razorpay_payment_link_signature(
        data.razorpay_payment_link_id,
        data.razorpay_payment_link_reference_id,
        data.razorpay_payment_link_status,
        data.razorpay_payment_id,
        data.razorpay_signature,
    ):
        raise HTTPException(400, "Invalid Razorpay payment signature")

    link_data = await razorpay_request("GET", f"/payment_links/{session['razorpay_link_id']}")
    if str(link_data.get("status", data.razorpay_payment_link_status)).lower() != "paid":
        synced = await sync_razorpay_payment_session(session, "callback")
        return public_payment_session(synced)
    payment_data = await extract_razorpay_payment_details(link_data)
    if not payment_data:
        payment_data = {
            "id": data.razorpay_payment_id,
            "method": session.get("method_preference"),
            "amount": link_data.get("amount"),
        }
    finalized = await finalize_razorpay_payment_session(session, link_data, payment_data, "callback")
    return public_payment_session(finalized)

@api.get("/member/gym")
async def get_member_gym(request: Request):
    u = await current_user(request)
    if not u.get("gym_id"):
        raise HTTPException(404, "Not in a gym")
    g = await db.gyms.find_one({"gym_id": u["gym_id"]}, {"_id": 0})
    return g

# ─── Staff Issues ─────────────────────────────────
@api.post("/gyms/{gym_id}/staff-issues")
async def report_issue(gym_id: str, data: StaffIssueIn, request: Request):
    u = await current_user(request)
    issue = {"issue_id": f"issue_{uuid.uuid4().hex[:8]}", "gym_id": gym_id, "reported_by": u["user_id"], "reporter_name": u["name"], "title": data.title, "description": data.description, "status": "open", "created_at": datetime.now(timezone.utc).isoformat()}
    await db.staff_issues.insert_one(issue)
    issue.pop("_id", None)
    return issue

# ─── Referral Routes ──────────────────────────────
@api.get("/member/referral-code")
async def get_referral_code(request: Request):
    u = await current_user(request)
    if not u.get("gym_id"):
        raise HTTPException(404, "Not in a gym")
    member = await db.members.find_one({"gym_id": u["gym_id"], "user_id": u["user_id"]}, {"_id": 0})
    if not member:
        raise HTTPException(404, "Member not found")
    code = f"REF-{member['member_id'][-8:].upper()}"
    return {"referral_code": code, "member_id": member["member_id"], "member_name": member["name"]}

@api.post("/gyms/{gym_id}/referrals")
async def create_referral(gym_id: str, data: ReferralIn, request: Request):
    u = await current_user(request)
    member = await db.members.find_one({"gym_id": gym_id, "user_id": u["user_id"]}, {"_id": 0})
    if not member:
        raise HTTPException(404, "Member not found")
    ref = {"referral_id": f"ref_{uuid.uuid4().hex[:8]}", "gym_id": gym_id, "referrer_member_id": member["member_id"], "referrer_name": member["name"], "referred_phone": data.referred_phone, "referred_name": data.referred_name, "status": "pending", "discount_percent": 10, "created_at": datetime.now(timezone.utc).isoformat(), "converted_at": None}
    await db.referrals.insert_one(ref)
    ref.pop("_id", None)
    return ref

@api.get("/gyms/{gym_id}/referrals")
async def list_referrals(gym_id: str, request: Request):
    u = await current_user(request)
    if u["role"] == "member":
        member = await db.members.find_one({"gym_id": gym_id, "user_id": u["user_id"]}, {"_id": 0})
        if not member:
            return []
        return await db.referrals.find({"gym_id": gym_id, "referrer_member_id": member["member_id"]}, {"_id": 0}).to_list(100)
    return await db.referrals.find({"gym_id": gym_id}, {"_id": 0}).to_list(500)

@api.put("/gyms/{gym_id}/referrals/{referral_id}/convert")
async def convert_referral(gym_id: str, referral_id: str, request: Request):
    u = await current_user(request)
    if u["role"] not in ["owner", "super_admin"]:
        raise HTTPException(403, "Forbidden")
    ref = await db.referrals.find_one({"referral_id": referral_id, "gym_id": gym_id}, {"_id": 0})
    if not ref:
        raise HTTPException(404, "Referral not found")
    if ref["status"] == "converted":
        raise HTTPException(400, "Already converted")
    await db.referrals.update_one({"referral_id": referral_id}, {"$set": {"status": "converted", "converted_at": datetime.now(timezone.utc).isoformat()}})
    await db.notifications.insert_one({"notification_id": f"notif_{uuid.uuid4().hex[:8]}", "gym_id": gym_id, "user_id": ref["referrer_member_id"], "title": "Referral Converted!", "message": f"{ref['referred_name'] or ref['referred_phone']} joined! You earned a {ref['discount_percent']}% discount on your next renewal.", "type": "referral", "read": False, "created_at": datetime.now(timezone.utc).isoformat()})
    return {"message": "Referral converted", "discount_percent": ref["discount_percent"]}

@api.get("/member/referral-stats")
async def get_referral_stats(request: Request):
    u = await current_user(request)
    if not u.get("gym_id"):
        raise HTTPException(404, "Not in a gym")
    member = await db.members.find_one({"gym_id": u["gym_id"], "user_id": u["user_id"]}, {"_id": 0})
    if not member:
        raise HTTPException(404, "Member not found")
    total = await db.referrals.count_documents({"gym_id": u["gym_id"], "referrer_member_id": member["member_id"]})
    converted = await db.referrals.count_documents({"gym_id": u["gym_id"], "referrer_member_id": member["member_id"], "status": "converted"})
    earned_discount = converted * 10
    return {"total_referrals": total, "converted": converted, "pending": total - converted, "total_discount_earned": earned_discount}

# ─── Broadcast Routes ─────────────────────────────
@api.post("/gyms/{gym_id}/broadcasts")
async def create_broadcast(gym_id: str, data: BroadcastIn, request: Request):
    u = await current_user(request)
    if u["role"] not in ["owner", "super_admin"]:
        raise HTTPException(403, "Forbidden")
    bc = {"broadcast_id": f"bc_{uuid.uuid4().hex[:8]}", "gym_id": gym_id, "title": data.title, "message": data.message, "target_segment": data.target_segment, "status": "queued", "created_by": u["user_id"], "created_at": datetime.now(timezone.utc).isoformat(), "sent_at": None}
    await db.broadcasts.insert_one(bc)
    bc.pop("_id", None)
    return bc

@api.get("/gyms/{gym_id}/broadcasts")
async def list_broadcasts(gym_id: str, request: Request):
    await current_user(request)
    return await db.broadcasts.find({"gym_id": gym_id}, {"_id": 0}).sort("created_at", -1).to_list(100)

@api.put("/gyms/{gym_id}/broadcasts/{broadcast_id}/send")
async def send_broadcast(gym_id: str, broadcast_id: str, request: Request):
    u = await current_user(request)
    if u["role"] not in ["owner", "super_admin"]:
        raise HTTPException(403, "Forbidden")
    bc = await db.broadcasts.find_one({"broadcast_id": broadcast_id, "gym_id": gym_id}, {"_id": 0})
    if not bc:
        raise HTTPException(404, "Broadcast not found")
    segment = bc["target_segment"]
    query = {"gym_id": gym_id}
    if segment == "active":
        query["membership_status"] = "active"
    elif segment == "expired":
        query["membership_status"] = "expired"
    elif segment == "expiring":
        now = datetime.now(timezone.utc)
        query["membership_status"] = "active"
        query["membership_end_date"] = {"$lte": (now + timedelta(days=7)).isoformat()}
    members = await db.members.find(query, {"_id": 0, "user_id": 1, "name": 1}).to_list(1000)
    for m in members:
        await db.notifications.insert_one({"notification_id": f"notif_{uuid.uuid4().hex[:8]}", "gym_id": gym_id, "user_id": m["user_id"], "title": bc["title"], "message": bc["message"], "type": "broadcast", "read": False, "created_at": datetime.now(timezone.utc).isoformat()})
    await db.broadcasts.update_one({"broadcast_id": broadcast_id}, {"$set": {"status": "sent", "sent_at": datetime.now(timezone.utc).isoformat(), "recipients": len(members)}})
    return {"message": f"Broadcast sent to {len(members)} members", "recipients": len(members)}

# ─── Offer Routes ─────────────────────────────────
@api.post("/gyms/{gym_id}/offers")
async def create_offer(gym_id: str, data: OfferIn, request: Request):
    u = await current_user(request)
    if u["role"] not in ["owner", "super_admin"]:
        raise HTTPException(403, "Forbidden")
    offer = {"offer_id": f"offer_{uuid.uuid4().hex[:8]}", "gym_id": gym_id, "title": data.title, "description": data.description, "valid_till": data.valid_till, "audience": data.audience, "active": True, "created_at": datetime.now(timezone.utc).isoformat()}
    await db.offers.insert_one(offer)
    offer.pop("_id", None)
    return offer

@api.get("/gyms/{gym_id}/offers")
async def list_offers(gym_id: str, request: Request):
    await current_user(request)
    return await db.offers.find({"gym_id": gym_id}, {"_id": 0}).sort("created_at", -1).to_list(100)

@api.put("/gyms/{gym_id}/offers/{offer_id}/toggle")
async def toggle_offer(gym_id: str, offer_id: str, request: Request):
    u = await current_user(request)
    if u["role"] not in ["owner", "super_admin"]:
        raise HTTPException(403, "Forbidden")
    offer = await db.offers.find_one({"offer_id": offer_id, "gym_id": gym_id}, {"_id": 0})
    if not offer:
        raise HTTPException(404, "Offer not found")
    new_active = not offer["active"]
    await db.offers.update_one({"offer_id": offer_id}, {"$set": {"active": new_active}})
    return {"offer_id": offer_id, "active": new_active}

# ─── WhatsApp Template Routes ────────────────────
@api.post("/gyms/{gym_id}/whatsapp-templates")
async def generate_whatsapp_template(gym_id: str, data: WhatsAppTemplateIn, request: Request):
    u = await current_user(request)
    if u["role"] not in ["owner", "super_admin"]:
        raise HTTPException(403, "Forbidden")
    gym = await db.gyms.find_one({"gym_id": gym_id}, {"_id": 0})
    gym_name = gym["name"] if gym else data.gym_name or "Our Gym"
    if data.template_type == "renewal_reminder":
        msg = f"Hi {data.member_name or '[Member Name]'}! Your {data.plan_name or '[Plan]'} membership at {gym_name} is expiring soon. Renew now to keep your fitness streak going! Reply YES to renew or visit us today. Stay strong!"
    elif data.template_type == "offer_campaign":
        msg = f"Exciting news from {gym_name}! {data.offer_title or '[Offer Title]'} - Don't miss out on this limited-time deal! Visit us or reply INFO to learn more. Let's crush those goals together!"
    elif data.template_type == "welcome":
        msg = f"Welcome to {gym_name}, {data.member_name or '[Member Name]'}! We're thrilled to have you join our fitness family. Your journey starts now! See you at the gym!"
    elif data.template_type == "payment_reminder":
        msg = f"Hi {data.member_name or '[Member Name]'}, a friendly reminder that your payment for {data.plan_name or '[Plan]'} at {gym_name} is due. Please complete your payment to continue enjoying uninterrupted access!"
    else:
        msg = f"Hi! This is a message from {gym_name}. We'd love to see you back! Visit us today and check out our latest offers."
    whatsapp_url = f"https://wa.me/?text={msg.replace(' ', '%20').replace('!', '%21')}"
    return {"template": msg, "whatsapp_url": whatsapp_url, "type": data.template_type}

# ─── Include Routers + CORS ──────────────────────
app.include_router(auth)
app.include_router(api)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS or ["*"],
    allow_credentials=not (CORS_ORIGINS == ["*"] or not CORS_ORIGINS),
    allow_methods=["*"],
    allow_headers=["*"],
)
