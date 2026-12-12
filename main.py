import os, re, hmac, hashlib, secrets, smtplib, ssl
from email.message import EmailMessage
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

import psycopg
from psycopg.rows import dict_row
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, EmailStr, Field

BASE_DIR = Path(__file__).resolve().parent
DATABASE_URL = os.getenv("DATABASE_URL", "").replace("postgres://", "postgresql://", 1)
APP_SECRET = os.getenv("APP_SECRET", "")
COOKIE_NAME = "vasanin_session"
app = FastAPI(title="Vasanin Messenger")
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")

class RegisterData(BaseModel):
    username: str = Field(min_length=3, max_length=24)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)

class LoginData(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)

def db():
    if not DATABASE_URL:
        raise HTTPException(503, "База данных ещё не подключена в Render.")
    return psycopg.connect(DATABASE_URL, row_factory=dict_row, connect_timeout=10)

def init_db():
    if not DATABASE_URL:
        return
    with db() as conn:
        conn.execute("""
          CREATE TABLE IF NOT EXISTS users (
            id BIGSERIAL PRIMARY KEY,
            username VARCHAR(24) NOT NULL UNIQUE,
            email VARCHAR(254) NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            email_verified BOOLEAN NOT NULL DEFAULT FALSE,
            verify_hash TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
          )
        """)

def password_hash(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return salt.hex() + "$" + digest.hex()

def password_ok(password: str, saved: str) -> bool:
    try:
        salt_hex, digest_hex = saved.split("$", 1)
        actual = password_hash(password, bytes.fromhex(salt_hex)).split("$", 1)[1]
        return hmac.compare_digest(actual, digest_hex)
    except Exception:
        return False

def make_session(user_id: int) -> str:
    payload = f"{user_id}.{int((datetime.now(timezone.utc)+timedelta(days=14)).timestamp())}"
    sig = hmac.new(APP_SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return payload + "." + sig

def session_user(request: Request):
    if not APP_SECRET:
        raise HTTPException(503, "Не задан APP_SECRET в Render.")
    token = request.cookies.get(COOKIE_NAME, "")
    try:
        user_id, expires, signature = token.split(".", 2)
        payload = f"{user_id}.{expires}"
        expected = hmac.new(APP_SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected) or int(expires) < int(datetime.now(timezone.utc).timestamp()):
            return None
        with db() as conn:
            return conn.execute("SELECT id, username, email FROM users WHERE id=%s AND email_verified=TRUE", (int(user_id),)).fetchone()
    except Exception:
        return None

def send_verification(email: str, token: str):
    host = os.getenv("SMTP_HOST")
    user = os.getenv("SMTP_USER")
    password = os.getenv("SMTP_PASSWORD")
    sender = os.getenv("SMTP_FROM", user or "")
    if not all([host, user, password, sender]):
        raise HTTPException(503, "Почта не настроена. Добавь SMTP_HOST, SMTP_USER, SMTP_PASSWORD и SMTP_FROM в Render.")
    port = int(os.getenv("SMTP_PORT", "465"))
    link = os.getenv("APP_BASE_URL", "").rstrip("/") + "/api/verify?token=" + quote(token)
    msg = EmailMessage()
    msg["Subject"] = "Подтверждение регистрации — Vasanin"
    msg["From"] = sender
    msg["To"] = email
    msg.set_content(f"Привет! Подтверди адрес электронной почты, перейдя по ссылке:\n\n{link}\n\nЕсли ты не регистрировался, просто проигнорируй письмо.")
    context = ssl.create_default_context()
    with smtplib.SMTP_SSL(host, port, context=context, timeout=20) as smtp:
        smtp.login(user, password)
        smtp.send_message(msg)

@app.on_event("startup")
def startup():
    init_db()

@app.get("/api/health")
async def health():
    return {"status": "ok", "service": "messenger"}

@app.post("/api/register")
def register(data: RegisterData, response: Response):
    if not re.fullmatch(r"[A-Za-z0-9_]{3,24}", data.username):
        raise HTTPException(400, "Логин: 3–24 символа, только латинские буквы, цифры и _.")
    token = secrets.token_urlsafe(32)
    verify_hash = hashlib.sha256(token.encode()).hexdigest()
    with db() as conn:
        exists = conn.execute("SELECT 1 FROM users WHERE lower(email)=lower(%s) OR lower(username)=lower(%s)", (str(data.email), data.username)).fetchone()
        if exists:
            raise HTTPException(409, "Такой email или логин уже занят.")
        conn.execute("INSERT INTO users(username,email,password_hash,verify_hash) VALUES(%s,%s,%s,%s)", (data.username, str(data.email).lower(), password_hash(data.password), verify_hash))
    try:
        send_verification(str(data.email), token)
    except Exception:
        with db() as conn:
            conn.execute("DELETE FROM users WHERE verify_hash=%s", (verify_hash,))
        raise
    return {"message": "Письмо для подтверждения отправлено. Проверь почту."}

@app.get("/api/verify")
def verify(token: str):
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    with db() as conn:
        user = conn.execute("UPDATE users SET email_verified=TRUE, verify_hash=NULL WHERE verify_hash=%s RETURNING id", (token_hash,)).fetchone()
    if not user:
        return RedirectResponse("/?verified=invalid", status_code=303)
    response = RedirectResponse("/?verified=1", status_code=303)
    response.set_cookie(COOKIE_NAME, make_session(user["id"]), httponly=True, secure=True, samesite="lax", max_age=14*24*3600)
    return response

@app.post("/api/login")
def login(data: LoginData, response: Response):
    with db() as conn:
        user = conn.execute("SELECT id, username, email, password_hash, email_verified FROM users WHERE lower(email)=lower(%s)", (str(data.email),)).fetchone()
    if not user or not password_ok(data.password, user["password_hash"]):
        raise HTTPException(401, "Неверный email или пароль.")
    if not user["email_verified"]:
        raise HTTPException(403, "Сначала подтверди email по ссылке из письма.")
    response.set_cookie(COOKIE_NAME, make_session(user["id"]), httponly=True, secure=True, samesite="lax", max_age=14*24*3600)
    return {"user": {"id": user["id"], "username": user["username"], "email": user["email"]}}

@app.get("/api/me")
def me(request: Request):
    user = session_user(request)
    if not user:
        raise HTTPException(401, "Не авторизован.")
    return {"user": user}

@app.post("/api/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE_NAME, httponly=True, secure=True, samesite="lax")
    return {"ok": True}

@app.get("/")
async def index():
    return FileResponse(BASE_DIR / "static" / "index.html")
