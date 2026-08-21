import requests
import time
import os
import json
import secrets
import logging
import re
from datetime import datetime, timezone, timedelta
from threading import Thread, Event, Lock

# Selenium (para obter cookie de sessão do WebClient quando necessário)
try:
    from selenium import webdriver
    from selenium.webdriver.chrome.service import Service
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC
    from webdriver_manager.chrome import ChromeDriverManager
    SELENIUM_AVAILABLE = True
except Exception:
    SELENIUM_AVAILABLE = False
from flask import Flask, Response, request, session, jsonify, redirect, url_for, send_from_directory, render_template, g
import hashlib
from flask_cors import CORS  # Importa a biblioteca CORS
from requests.auth import HTTPDigestAuth
from dotenv import load_dotenv
from flask_sqlalchemy import SQLAlchemy
from celery import Celery
import redis as redis_lib
from sqlalchemy import text
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.middleware.proxy_fix import ProxyFix
from functools import wraps
from pathlib import Path

# Carrega as variáveis de ambiente do ficheiro .env
load_dotenv()


def env_bool(name, default=False):
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def env_int(name, default, minimum, maximum):
    raw = os.getenv(name, str(default)).strip()
    try:
        value = int(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} deve ser um número inteiro.") from exc
    if not minimum <= value <= maximum:
        raise RuntimeError(f"{name} deve estar entre {minimum} e {maximum}.")
    return value


def required_env(name):
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Variável de ambiente obrigatória ausente: {name}")
    if value.casefold().startswith("replace-with-"):
        raise RuntimeError(f"Substitua o valor de exemplo da variável {name}.")
    return value


APP_ENV = os.getenv("APP_ENV", "development").strip().lower()
if APP_ENV not in {"development", "testing", "production"}:
    raise RuntimeError("APP_ENV deve ser development, testing ou production.")
IS_PRODUCTION = APP_ENV == "production"

# --- Configurações do DVR ---
DVR_SCHEME = os.getenv("DVR_SCHEME", "http").strip().lower()
if DVR_SCHEME not in {"http", "https"}:
    raise RuntimeError("DVR_SCHEME deve ser 'http' ou 'https'.")
DVR_IP = required_env("DVR_IP")
DVR_PORT = required_env("DVR_PORT")
DVR_USER = required_env("DVR_USER")
DVR_PASS = required_env("DVR_PASS")
DVR_VERIFY_TLS = env_bool("DVR_VERIFY_TLS", DVR_SCHEME == "https")
DVR_BASE_URL = f"{DVR_SCHEME}://{DVR_IP}:{DVR_PORT}"
# Selenium/device session options
USE_SELENIUM_LOGIN = env_bool("USE_SELENIUM_LOGIN", True)
SELENIUM_HEADLESS = env_bool("SELENIUM_HEADLESS", True)
CHROME_BINARY = os.getenv("CHROME_BINARY")  # opcional
CHROMEDRIVER_PATH = os.getenv("CHROMEDRIVER_PATH")  # opcional
# --------------------------

app = Flask(__name__, template_folder='templates')
# Chave secreta para gerir sessões de login. Carrega de uma variável de ambiente
# para garantir persistência entre reinícios. Se não definida, gera uma aleatória.
# Em produção, DEVE ser uma string longa e aleatória definida no ambiente.
flask_secret_key = os.getenv("FLASK_SECRET_KEY", "").strip()
if not flask_secret_key:
    if IS_PRODUCTION:
        raise RuntimeError("FLASK_SECRET_KEY é obrigatória em produção.")
    flask_secret_key = secrets.token_hex(32)
elif len(flask_secret_key) < 32 or flask_secret_key.casefold().startswith("replace-with-"):
    raise RuntimeError("FLASK_SECRET_KEY deve ter pelo menos 32 caracteres aleatórios.")

session_cookie_secure = env_bool("SESSION_COOKIE_SECURE", IS_PRODUCTION)
if IS_PRODUCTION and not session_cookie_secure:
    raise RuntimeError("SESSION_COOKIE_SECURE não pode ser desativado em produção.")

app.config.update(
    SECRET_KEY=flask_secret_key,
    SQLALCHEMY_DATABASE_URI=os.getenv(
        "DATABASE_URL", "sqlite:///portaria.db"
    ).strip(),
    SQLALCHEMY_TRACK_MODIFICATIONS=False,
    SESSION_COOKIE_SECURE=session_cookie_secure,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=timedelta(
        days=env_int("SESSION_LIFETIME_DAYS", 30, 1, 90)
    ),
    MAX_CONTENT_LENGTH=env_int("MAX_CONTENT_LENGTH", 65536, 1024, 1048576),
    MAX_FORM_MEMORY_SIZE=env_int("MAX_FORM_MEMORY_SIZE", 16384, 1024, 262144),
    MAX_FORM_PARTS=env_int("MAX_FORM_PARTS", 50, 1, 200),
)

trusted_hosts = [
    host.strip() for host in os.getenv("TRUSTED_HOSTS", "").split(",") if host.strip()
]
if IS_PRODUCTION and not trusted_hosts:
    raise RuntimeError("TRUSTED_HOSTS é obrigatória em produção.")
if IS_PRODUCTION and "*" in trusted_hosts:
    raise RuntimeError("TRUSTED_HOSTS não pode usar curinga global em produção.")
if trusted_hosts:
    app.config["TRUSTED_HOSTS"] = trusted_hosts

if env_bool("TRUST_PROXY_HEADERS", False):
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

db = SQLAlchemy(app)

REDIS_URL = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0").strip()
REQUIRE_REDIS = env_bool("REQUIRE_REDIS", IS_PRODUCTION)
ASYNC_GATE_OPERATIONS = env_bool("ASYNC_GATE_OPERATIONS", IS_PRODUCTION)
redis_client = redis_lib.Redis.from_url(REDIS_URL, decode_responses=True)
celery = Celery("portaria", broker=REDIS_URL, backend=REDIS_URL)
celery.conf.update(
    task_default_queue="default",
    task_routes={
        "portaria.open_gate": {"queue": "gates"},
        "portaria.refresh_device_session": {"queue": "gates"},
    },
    task_track_started=True,
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
)

# CORS fica desativado por padrão. Habilite apenas origens confiáveis e explícitas.
cors_origins = [
    origin.strip()
    for origin in os.getenv("CORS_ALLOWED_ORIGINS", "").split(",")
    if origin.strip()
]
if cors_origins:
    if any(origin == "*" or origin.casefold() == "null" for origin in cors_origins):
        raise RuntimeError("CORS_ALLOWED_ORIGINS exige origens explícitas e confiáveis.")
    CORS(
        app,
        resources={r"/api/*": {"origins": cors_origins}, r"/gate/*": {"origins": cors_origins}},
        supports_credentials=True,
        methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-CSRF-Token", "X-Requested-With"],
    )

# Desativa o aviso apenas quando o operador opta explicitamente por TLS sem validação.
if DVR_SCHEME == "https" and not DVR_VERIFY_TLS:
    requests.packages.urllib3.disable_warnings()


@app.before_request
def prepare_request_security_context():
    g.csp_nonce = secrets.token_urlsafe(18)

# Injeta variáveis globais nos templates (ex.: CSRF token)
@app.context_processor
def inject_globals():
    return {
        'CSRF_TOKEN': session.get('csrf_token', ''),
        'CSP_NONCE': getattr(g, 'csp_nonce', ''),
    }

def _redis_is_available():
    try:
        return bool(redis_client.ping())
    except redis_lib.exceptions.RedisError:
        return False


@app.route('/health/live')
def health_live():
    return jsonify({"status": "ok"})


@app.route('/health/ready')
def health_ready():
    checks = {"database": False, "redis": False}
    try:
        db.session.execute(text("SELECT 1"))
        checks["database"] = True
    except Exception:
        db.session.rollback()
    checks["redis"] = _redis_is_available()
    ready = checks["database"] and (checks["redis"] or not REQUIRE_REDIS)
    return jsonify({"status": "ok" if ready else "unavailable", "checks": checks}), (200 if ready else 503)


@app.route('/health')
def health():
    return health_ready()

# -----------------
# Configuração de streaming
# -----------------
PREFER_DVR_MJPEG = env_bool("PREFER_DVR_MJPEG", True)
SNAPSHOT_STREAM_FPS = env_int("SNAPSHOT_STREAM_FPS", 4, 1, 12)
STREAM_DEBUG = env_bool("STREAM_DEBUG", False)
_snapshot_workers = {}

class SnapshotWorker:
    """Mantém captura contínua de snapshots de um canal e guarda o último frame em memória."""
    def __init__(self, channel, fps=SNAPSHOT_STREAM_FPS):
        self.channel = channel
        self.fps = max(1, int(fps))
        self.interval = 1.0 / float(self.fps)
        self.last_frame = None
        self.last_ts = 0.0
        self.stop_event = Event()
        self.thread = Thread(target=self._run, daemon=True)

    def start(self):
        if not self.thread.is_alive():
            self.thread.start()

    def _run(self):
        snapshot_url = f"{DVR_BASE_URL}/cgi-bin/snapshot.cgi?channel={self.channel}"
        auth = HTTPDigestAuth(DVR_USER, DVR_PASS)
        while not self.stop_event.is_set():
            t0 = time.time()
            try:
                r = requests.get(snapshot_url, auth=auth, timeout=6, verify=DVR_VERIFY_TLS)
                if r.ok and r.content:
                    self.last_frame = r.content
                    self.last_ts = time.time()
            except Exception:
                # mantém último frame e tenta novamente
                pass
            # respeita o intervalo alvo, sem atrasar se a requisição já atrasou demais
            elapsed = time.time() - t0
            if elapsed < self.interval:
                time.sleep(self.interval - elapsed)

def get_or_start_snapshot_worker(channel):
    w = _snapshot_workers.get(channel)
    if not w:
        w = SnapshotWorker(channel)
        _snapshot_workers[channel] = w
        w.start()
    return w

# Converte respostas 401 em redirecionamento para a página de login
# apenas para rotas não-API, evitando quebrar fetch() do frontend.
@app.after_request
def redirect_unauthorized(response):
    try:
        if response.status_code == 401 and not request.path.startswith('/api/'):
            response = redirect(url_for('login_page'))
    except Exception:
        pass

    nonce = getattr(g, "csp_nonce", "")
    response.headers.setdefault(
        "Content-Security-Policy",
        "; ".join(
            [
                "default-src 'self'",
                f"script-src 'self' 'nonce-{nonce}' https://cdn.tailwindcss.com",
                "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
                "font-src 'self' https://fonts.gstatic.com",
                "img-src 'self' data: https://placehold.co",
                "connect-src 'self'",
                "object-src 'none'",
                "base-uri 'self'",
                "form-action 'self'",
                "frame-ancestors 'none'",
            ]
        ),
    )
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault(
        "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
    )
    if request.path.startswith("/api/") or request.path == "/login":
        response.headers.setdefault("Cache-Control", "no-store")
    return response

# -----------------
# Login via Selenium (igual ao script) – faz login a cada uso e retorna SessionID
# -----------------

def get_session_via_selenium_once():
    if not SELENIUM_AVAILABLE:
        logging.error("Selenium não está disponível no ambiente atual.")
        return None
    options = webdriver.ChromeOptions()
    if SELENIUM_HEADLESS:
        options.add_argument('--headless')
    options.add_argument('--no-sandbox')
    options.add_argument('--disable-dev-shm-usage')
    options.add_argument('--window-size=1920,1080')
    if CHROME_BINARY:
        options.binary_location = CHROME_BINARY
    driver = None
    session_id = None
    try:
        service = Service(CHROMEDRIVER_PATH) if CHROMEDRIVER_PATH else Service(ChromeDriverManager().install())
        driver = webdriver.Chrome(service=service, options=options)
        login_url = f"{DVR_BASE_URL}/"
        driver.get(login_url)
        wait = WebDriverWait(driver, 20)
        user_locator = (By.ID, "loginUsername-inputEl")
        pass_locator = (By.ID, "loginPassword-inputEl")
        button_locator = (By.ID, "loginButton")

        user_field = wait.until(EC.visibility_of_element_located(user_locator))
        pass_field = wait.until(EC.visibility_of_element_located(pass_locator))
        login_button = wait.until(EC.element_to_be_clickable(button_locator))

        user_field.send_keys(DVR_USER)
        pass_field.send_keys(DVR_PASS)
        time.sleep(1)
        login_button.click()
        # Igual ao script: aguarda 5s e pega o cookie
        time.sleep(5)
        session_cookie = driver.get_cookie("WebClientSessionID")
        if session_cookie:
            session_id = session_cookie.get('value')
        else:
            logging.error("Cookie WebClientSessionID não encontrado após login.")
            driver.save_screenshot("erro_autenticacao.png")
    except Exception as e:
        logging.critical(f"Erro crítico durante autenticação Selenium: {e}")
        try:
            if driver:
                driver.save_screenshot("erro_critico_selenium.png")
        except Exception:
            pass
    finally:
        try:
            if driver:
                driver.quit()
        except Exception:
            pass
    return session_id

# -----------------
# Cache de sessão do dispositivo (10 min) + refresh em background
# -----------------
_device_session_id = None
_device_session_expiry = 0.0
_device_session_lock = Lock()
_SESSION_TTL_SECONDS = 10 * 60
_session_refresh_stop = Event()
_session_refresh_thread = None
_startup_lock = Lock()
_background_started = False

def invalidate_device_session():
    global _device_session_id, _device_session_expiry
    with _device_session_lock:
        _device_session_id = None
        _device_session_expiry = 0.0

def get_device_session_cached(force_refresh=False):
    """Retorna uma sessão válida do dispositivo, usando cache de 10min.
    Se force_refresh=True, força renovação imediata via Selenium."""
    global _device_session_id, _device_session_expiry
    if not USE_SELENIUM_LOGIN:
        logging.error("Login Selenium está desativado por configuração.")
        return None
    now = time.time()
    with _device_session_lock:
        if not force_refresh and _device_session_id and now < _device_session_expiry:
            return _device_session_id
    # Fora do lock, faz login pesado
    new_session = get_session_via_selenium_once()
    if new_session:
        with _device_session_lock:
            _device_session_id = new_session
            _device_session_expiry = time.time() + _SESSION_TTL_SECONDS
        logging.info("Sessão do dispositivo atualizada (cache 10min).")
        return new_session
    logging.error("Falha ao atualizar a sessão do dispositivo.")
    return None

def _session_refresh_loop():
    while not _session_refresh_stop.is_set():
        try:
            get_device_session_cached(force_refresh=True)
        except Exception as e:
            logging.error(f"Erro no refresh de sessão em background: {e}")
        # Aguarda próximo ciclo (10min)
        _session_refresh_stop.wait(_SESSION_TTL_SECONDS)

def start_session_refresher():
    global _session_refresh_thread
    if _session_refresh_thread and _session_refresh_thread.is_alive():
        return
    _session_refresh_thread = Thread(target=_session_refresh_loop, daemon=True)
    _session_refresh_thread.start()

def _ensure_background_threads():
    global _background_started
    if not _background_started:
        with _startup_lock:
            if not _background_started:
                try:
                    # Garante criação de tabelas novas (ex.: RememberToken)
                    with app.app_context():
                        db.create_all()
                except Exception as e:
                    logging.error(f"Falha ao criar tabelas: {e}")
                start_session_refresher()
                _background_started = True

# -----------------
# Monitor de estado dos portões (1 e 2)
# -----------------

stop_monitor_event = Event()
monitor_thread_started = False

def check_and_reset_gates_loop():
    while not stop_monitor_event.is_set():
        try:
            sess = get_device_session_cached()
            if sess:
                rpc_url = f"{DVR_BASE_URL}/RPC2"
                headers = {
                    "Content-Type": "application/json",
                    "User-Agent": "Mozilla/5.0",
                    "Origin": DVR_BASE_URL,
                    "Referer": f"{DVR_BASE_URL}/",
                    "X-Requested-With": "XMLHttpRequest"
                }
                # Tenta obter estado atual
                get_payload = {
                    "method": "configManager.getConfig",
                    "params": {"name": "ExAlarmOut"},
                    "id": 1001,
                    "session": sess
                }
                need_off = False
                try:
                    resp = requests.post(rpc_url, json=get_payload, headers=headers, timeout=6, verify=DVR_VERIFY_TLS)
                    if resp.ok:
                        data = resp.json()
                        # Procura por tabela com estados. Estrutura pode variar; tentamos encontrar lista de dicts com 'Mode'
                        table = None
                        if isinstance(data, dict):
                            # Alguns firmwares trazem em 'result' ou direto em 'table'
                            table = (
                                (data.get('result') or {}).get('table')
                                if isinstance(data.get('result'), dict) else data.get('table')
                            )
                        if isinstance(table, list) and len(table) >= 2:
                            mode1 = table[0].get('Mode') if isinstance(table[0], dict) else 0
                            mode2 = table[1].get('Mode') if isinstance(table[1], dict) else 0
                            need_off = (mode1 == 1) or (mode2 == 1)
                        else:
                            # Estrutura inesperada, por segurança desliga
                            need_off = True
                    else:
                        # Falhou o get; por segurança tenta desligar
                        need_off = True
                except Exception:
                    need_off = True

                if need_off:
                    off_payload = {
                        "method": "configManager.setConfig",
                        "params": {"name": "ExAlarmOut", "table": [{"Mode": 0}, {"Mode": 0}]},
                        "id": 2002,
                        "session": sess
                    }
                    try:
                        r = requests.post(rpc_url, json=off_payload, headers=headers, timeout=6, verify=DVR_VERIFY_TLS)
                        if r.ok:
                            logging.info("Monitor: saídas 1/2 desligadas preventivamente.")
                    except Exception as e:
                        logging.error(f"Monitor: falha ao enviar desligar: {e}")
        except Exception as e:
            logging.error(f"Monitor: erro na verificação: {e}")
        finally:
            stop_monitor_event.wait(10)

def ensure_monitor_thread():
    global monitor_thread_started
    if not monitor_thread_started:
        # Evita iniciar duas vezes no modo debug com reloader
        if not app.debug or os.getenv('WERKZEUG_RUN_MAIN') == 'true':
            t = Thread(target=check_and_reset_gates_loop, daemon=True)
            t.start()
            monitor_thread_started = True

# --- Modelos do Banco de Dados ---

# Tabela de associação para a relação muitos-para-muitos entre Utilizadores e Câmaras
user_camera_permissions = db.Table('user_camera_permissions',
    db.Column('user_id', db.Integer, db.ForeignKey('user.id'), primary_key=True),
    db.Column('camera_id', db.Integer, db.ForeignKey('camera.id'), primary_key=True)
)

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    display_name = db.Column(db.String(100), nullable=True)
    email1 = db.Column(db.String(120), nullable=True)
    email2 = db.Column(db.String(120), nullable=True)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(20), nullable=False, default='user')  # 'admin' ou 'user'
    phone_numbers = db.relationship('PhoneNumber', backref='user', lazy='selectin', cascade="all, delete-orphan")
    cameras = db.relationship('Camera', secondary=user_camera_permissions, lazy='subquery',
        backref=db.backref('users', lazy=True))

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

class PhoneNumber(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    number = db.Column(db.String(30), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)

class Camera(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    channel_number = db.Column(db.Integer, unique=True, nullable=False)

class EventLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    # Se um utilizador for apagado, o seu ID nos logs será definido como NULL.
    user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='SET NULL'), nullable=True)
    event_type = db.Column(db.String(50), nullable=False) # Ex: 'LOGIN', 'GATE_OPEN'
    description = db.Column(db.String(200))
    # O backref precisa ser ajustado para lidar com a possibilidade de user ser None
    user = db.relationship('User', backref=db.backref('logs', lazy=True))


class VisionAlert(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    camera_channel = db.Column(db.Integer, nullable=False, index=True)
    alert_type = db.Column(db.String(50), nullable=False, index=True)
    object_label = db.Column(db.String(50), nullable=False)
    confidence = db.Column(db.Float, nullable=False)
    detection_count = db.Column(db.Integer, nullable=False, default=1)
    image_filename = db.Column(db.String(255), nullable=True)
    detected_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, index=True)
    last_seen_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    status = db.Column(db.String(20), nullable=False, default='open', index=True)
    acknowledged_at = db.Column(db.DateTime, nullable=True)
    acknowledged_by = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='SET NULL'), nullable=True)
    acknowledged_user = db.relationship('User', foreign_keys=[acknowledged_by])


class RememberToken(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
    token_hash = db.Column(db.String(64), unique=True, nullable=False, index=True)
    issued_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    user = db.relationship('User', backref=db.backref('remember_tokens', lazy=True, cascade="all, delete-orphan"))


REMEMBER_TOKEN_DAYS = env_int("REMEMBER_TOKEN_DAYS", 30, 1, 90)
LOGIN_MAX_ATTEMPTS = env_int("LOGIN_MAX_ATTEMPTS", 5, 1, 20)
LOGIN_WINDOW_SECONDS = env_int("LOGIN_WINDOW_SECONDS", 300, 30, 3600)
SNAPSHOT_FILENAME_RE = re.compile(r"^gate[12]_\d{8}_\d{6}_cam\d+\.jpg$")
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,80}$")
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
ALLOWED_ROLES = {'admin', 'user'}
DUMMY_PASSWORD_HASH = generate_password_hash(secrets.token_urlsafe(32))
_login_attempts = {}
_login_attempts_lock = Lock()


def login_attempt_is_limited(key):
    redis_key = "portaria:login:" + hashlib.sha256(key.encode("utf-8")).hexdigest()
    try:
        count = int(redis_client.get(redis_key) or 0)
        if count >= LOGIN_MAX_ATTEMPTS:
            return True
        return False
    except redis_lib.exceptions.RedisError:
        if REQUIRE_REDIS:
            return True
    now = time.monotonic()
    cutoff = now - LOGIN_WINDOW_SECONDS
    with _login_attempts_lock:
        attempts = [timestamp for timestamp in _login_attempts.get(key, []) if timestamp >= cutoff]
        if attempts:
            _login_attempts[key] = attempts
        else:
            _login_attempts.pop(key, None)
        return len(attempts) >= LOGIN_MAX_ATTEMPTS


def record_login_attempt(key, succeeded):
    redis_key = "portaria:login:" + hashlib.sha256(key.encode("utf-8")).hexdigest()
    try:
        if succeeded:
            redis_client.delete(redis_key)
        else:
            pipe = redis_client.pipeline()
            pipe.incr(redis_key)
            pipe.expire(redis_key, LOGIN_WINDOW_SECONDS)
            pipe.execute()
        return
    except redis_lib.exceptions.RedisError:
        if REQUIRE_REDIS:
            return
    with _login_attempts_lock:
        if succeeded:
            _login_attempts.pop(key, None)
            return
        attempts = _login_attempts.setdefault(key, [])
        attempts.append(time.monotonic())


def cameras_for_user(user):
    if user.role == 'admin':
        return Camera.query.order_by(Camera.channel_number.asc()).all()
    return sorted(user.cameras, key=lambda camera: camera.channel_number)


def authorize_camera(user, channel):
    camera = Camera.query.filter_by(channel_number=channel).first()
    if not camera:
        return None, Response("Câmera não encontrada.", status=404, mimetype='text/plain')
    if user.role != 'admin' and camera not in user.cameras:
        return None, Response("Acesso negado à câmera.", status=403, mimetype='text/plain')
    return camera, None


def validate_password(password, required=False):
    if password in (None, '') and not required:
        return None
    if not isinstance(password, str) or not 12 <= len(password) <= 128:
        return "A senha deve ter entre 12 e 128 caracteres."
    return None


def normalize_optional_text(value, max_length, field_name):
    if value is None:
        return None, None
    if not isinstance(value, str):
        return None, f"{field_name} deve ser texto."
    value = value.strip()
    if len(value) > max_length:
        return None, f"{field_name} excede o limite de {max_length} caracteres."
    return value or None, None


def validate_contact_data(data):
    display_name, error = normalize_optional_text(data.get('display_name'), 100, 'Nome de exibição')
    if error:
        return None, error
    email1, error = normalize_optional_text(data.get('email1'), 120, 'Email principal')
    if error:
        return None, error
    email2, error = normalize_optional_text(data.get('email2'), 120, 'Email secundário')
    if error:
        return None, error
    for email in (email1, email2):
        if email and not EMAIL_RE.fullmatch(email):
            return None, "Formato de email inválido."

    phone_numbers = data.get('phone_numbers', [])
    if not isinstance(phone_numbers, list) or len(phone_numbers) > 10:
        return None, "Forneça no máximo 10 números de telefone."
    clean_phones = []
    for number in phone_numbers:
        if not isinstance(number, str):
            return None, "Número de telefone inválido."
        number = number.strip()
        if number:
            if len(number) > 30:
                return None, "Número de telefone excede 30 caracteres."
            clean_phones.append(number)

    return {
        'display_name': display_name,
        'email1': email1,
        'email2': email2,
        'phone_numbers': clean_phones,
    }, None

# --- Decorador de Autenticação ---
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        user_id = session.get('user_id')
        if not user_id:
            return Response("Acesso não autorizado. Por favor, faça o login.", status=401, mimetype='text/plain')
        user = db.session.get(User, user_id)
        if not user:
            session.clear()
            return Response("Sessão inválida. Faça o login novamente.", status=401, mimetype='text/plain')
        g.current_user = user
        session['username'] = user.username
        session['role'] = user.role
        return f(*args, **kwargs)
    return decorated_function

def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        user = getattr(g, 'current_user', None)
        if not user:
            user_id = session.get('user_id')
            user = db.session.get(User, user_id) if user_id else None
        if not user or user.role != 'admin':
            return Response("Acesso restrito a administradores.", status=403, mimetype='text/plain')
        g.current_user = user
        return f(*args, **kwargs)
    return decorated_function


_gate_operation_lock = Lock()
_last_gate_operation_at = 0.0
GATE_COOLDOWN_SECONDS = env_int("GATE_COOLDOWN_SECONDS", 10, 1, 300)


def single_gate_operation(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        global _last_gate_operation_at
        if kwargs.get("channel") not in (1, 2):
            return f(*args, **kwargs)
        if not _gate_operation_lock.acquire(blocking=False):
            return Response(
                "Já existe um acionamento de portão em andamento.",
                status=409,
                mimetype='text/plain',
            )
        remaining = GATE_COOLDOWN_SECONDS - (time.monotonic() - _last_gate_operation_at)
        if remaining > 0:
            _gate_operation_lock.release()
            retry_after = max(1, int(remaining) + 1)
            return Response(
                "Aguarde antes de realizar um novo acionamento.",
                status=429,
                headers={"Retry-After": str(retry_after)},
                mimetype='text/plain',
            )
        try:
            return f(*args, **kwargs)
        finally:
            _last_gate_operation_at = time.monotonic()
            _gate_operation_lock.release()
    return decorated_function

# --- Funções de Logging ---
def log_event(user_id, event_type, description):
    """Grava um evento no banco de dados."""
    try:
        new_log = EventLog(
            user_id=user_id,
            event_type=str(event_type)[:50],
            description=str(description)[:200],
        )
        db.session.add(new_log)
        db.session.commit()
    except Exception as e:
        print(f"Erro ao gravar log: {e}")
        db.session.rollback()


# --- Auto-login via remember_token ---
@app.before_request
def autologin_from_remember_cookie():
    try:
        if 'user_id' in session:
            return
        raw = request.cookies.get('remember_token')
        if not raw:
            return
        token_hash = _hash_token(raw)
        rec = RememberToken.query.filter_by(token_hash=token_hash).first()
        if not rec:
            return
        if rec.issued_at < datetime.utcnow() - timedelta(days=REMEMBER_TOKEN_DAYS):
            db.session.delete(rec)
            db.session.commit()
            return
        user = db.session.get(User, rec.user_id)
        if not user:
            return
        session.clear()
        session.permanent = True
        session['user_id'] = user.id
        session['username'] = user.username
        session['role'] = user.role
        session['csrf_token'] = secrets.token_urlsafe(32)
    except Exception as e:
        logging.error(f"Auto-login falhou: {e}")


def _hash_token(raw: str) -> str:
    try:
        h = hashlib.sha256()
        h.update(raw.encode('utf-8'))
        return h.hexdigest()
    except Exception:
        return ''


def issue_remember_token(user: 'User') -> str:
    token = secrets.token_urlsafe(32)
    token_hash = _hash_token(token)
    try:
        # Remove antigos tokens do usuário para manter 1 ativo
        RememberToken.query.filter_by(user_id=user.id).delete()
        db.session.add(RememberToken(user_id=user.id, token_hash=token_hash))
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logging.error(f"Falha ao gravar remember_token: {e}")
    return token


def clear_remember_tokens(user_id: int):
    try:
        RememberToken.query.filter_by(user_id=user_id).delete()
        db.session.commit()
    except Exception:
        db.session.rollback()


def set_remember_cookie(resp, token: str):
    max_age = REMEMBER_TOKEN_DAYS * 24 * 60 * 60
    resp.set_cookie(
        'remember_token', token,
        max_age=max_age,
        secure=app.config['SESSION_COOKIE_SECURE'],
        httponly=True,
        samesite='Lax',
        path='/'
    )
    return resp


def clear_remember_cookie(resp):
    resp.delete_cookie(
        'remember_token',
        path='/',
        secure=app.config['SESSION_COOKIE_SECURE'],
        httponly=True,
        samesite='Lax',
    )
    return resp


@app.before_request
def enforce_csrf_for_state_changes():
    if request.method not in {'POST', 'PUT', 'PATCH', 'DELETE'}:
        return None

    if request.headers.get('Sec-Fetch-Site', '').lower() == 'cross-site':
        return Response("Requisição cross-site bloqueada.", status=403, mimetype='text/plain')

    # O login ainda não possui token de sessão; o header customizado impede envio
    # por formulários cross-site e força preflight quando houver CORS.
    if request.endpoint == 'login':
        if request.headers.get('X-Requested-With') != 'XMLHttpRequest':
            return Response("Requisição de login inválida.", status=403, mimetype='text/plain')
        return None

    if 'user_id' not in session:
        return None

    csrf_header = request.headers.get('X-CSRF-Token', '')
    expected = session.get('csrf_token', '')
    if not csrf_header or not expected or not secrets.compare_digest(csrf_header, expected):
        return Response("Falha de verificação CSRF.", status=403, mimetype='text/plain')
    return None

# --- Rota para servir o Frontend ---
@app.route('/')
def index():
    """Redireciona para o dashboard se logado, ou para a página de login."""
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login_page'))

@app.route('/login')
def login_page():
    """Serve a página de login."""
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return render_template('login.html')

@app.route('/dashboard')
@login_required
def dashboard():
    """Serve o dashboard principal com câmaras e portões."""
    return render_template('dashboard.html')

@app.route('/users')
@login_required
@admin_required
def users_page():
    """Serve a página de gestão de utilizadores."""
    return render_template('users.html')

@app.route('/logs')
@login_required
@admin_required
def logs_page():
    """Serve a página de logs de eventos."""
    return render_template('logs.html')

@app.route('/profile')
@login_required
def profile_page():
    """Serve a página de edição de perfil do utilizador."""
    return render_template('profile.html') # No frontend, o JS desta página chamará openUserModal('user_edit', currentUserData.user_id)

# --- Rotas de Autenticação e API ---

# Rota para buscar o snapshot de uma câmera específica
@app.route('/camera/<int:channel>')
@login_required
def get_camera_snapshot(channel):
    """ Busca um snapshot da câmera através do DVR. """
    _, error_response = authorize_camera(g.current_user, channel)
    if error_response:
        return error_response
    snapshot_url = f"{DVR_BASE_URL}/cgi-bin/snapshot.cgi?channel={channel}"
    try:
        resp = requests.get(
            snapshot_url,
            auth=HTTPDigestAuth(DVR_USER, DVR_PASS),
            stream=True,
            timeout=5,
            verify=DVR_VERIFY_TLS
        )
        resp.raise_for_status()
        return Response(
            resp.iter_content(chunk_size=1024),
            content_type=resp.headers.get('content-type', 'image/jpeg'),
            headers={
                'Cache-Control': 'no-store, no-cache, max-age=0, must-revalidate',
                'Pragma': 'no-cache'
            }
        )
    except requests.exceptions.RequestException as e:
        print(f"Erro ao conectar-se à câmera {channel}: {e}")
        return "Erro de conexão com a câmera", 500

# Streaming MJPEG
@app.route('/camera/<int:channel>/stream')
@login_required
def stream_camera(channel):
    """
    Tenta transmitir MJPEG diretamente do DVR. Se não estiver disponível,
    faz fallback para um stream MJPEG gerado a partir de snapshots contínuos.
    """
    _, error_response = authorize_camera(g.current_user, channel)
    if error_response:
        return error_response

    # 1) Tenta proxy de MJPEG nativo do DVR (Dahua/Intelbras costuma expor este endpoint)
    if PREFER_DVR_MJPEG:
        # Tente primeiro o subtype=1 (substream), que já confirmamos responder 200
        candidates = [
            f"{DVR_BASE_URL}/cgi-bin/mjpg/video.cgi?channel={channel}&subtype=1",
            f"{DVR_BASE_URL}/cgi-bin/mjpg/video.cgi?channel={channel}&subtype=0",
            f"{DVR_BASE_URL}/cgi-bin/mjpg/video.cgi?channel={channel}",
        ]
        auth = HTTPDigestAuth(DVR_USER, DVR_PASS)
        for url in candidates:
            try:
                if STREAM_DEBUG:
                    print(f"[STREAM] Trying MJPEG upstream: {url}")
                headers = { 'User-Agent': 'Mozilla/5.0', 'Accept': '*/*', 'Connection': 'keep-alive' }
                upstream = requests.get(url, auth=auth, headers=headers, stream=True, timeout=10, verify=DVR_VERIFY_TLS)
                upstream.raise_for_status()
                ctype = upstream.headers.get('Content-Type', '')
                # Aceita se indicar multipart/x-mixed-replace (mjpeg)
                if 'multipart' in ctype.lower() or 'mjpeg' in ctype.lower():
                    def proxy_stream():
                        try:
                            for chunk in upstream.iter_content(chunk_size=4096):
                                if chunk:
                                    yield chunk
                        finally:
                            try:
                                upstream.close()
                            except Exception:
                                pass
                    if STREAM_DEBUG:
                        print(f"[STREAM] Upstream MJPEG selected: {url} ({ctype})")
                    return Response(
                        proxy_stream(),
                        headers={'Cache-Control': 'no-store', 'X-Stream-Source': 'upstream-mjpeg', 'X-Stream-Url': url},
                        content_type=ctype
                    )
            except Exception as e:
                if STREAM_DEBUG:
                    print(f"[STREAM] MJPEG upstream failed: {url} -> {e}")
                continue

    # 2) Fallback: gera MJPEG a partir de snapshots contínuos via um worker por canal
    worker = get_or_start_snapshot_worker(channel)
    boundary = 'frame'

    def snapshot_mjpeg():
        last_sent = 0.0
        try:
            while True:
                # aguarda novo frame
                if worker.last_frame is None or worker.last_ts <= last_sent:
                    time.sleep(0.01)
                    continue
                frame = worker.last_frame
                last_sent = worker.last_ts
                yield (b"--" + boundary.encode() + b"\r\n"
                       b"Content-Type: image/jpeg\r\n"
                       b"Cache-Control: no-store\r\n\r\n" + frame + b"\r\n")
        except GeneratorExit:
            return
        except Exception:
            return

    if STREAM_DEBUG:
        print(f"[STREAM] Falling back to snapshot MJPEG for channel {channel}")
    return Response(
        snapshot_mjpeg(),
        mimetype=f"multipart/x-mixed-replace; boundary={boundary}",
        headers={'Cache-Control': 'no-store', 'X-Stream-Source': 'snapshot-fallback', 'X-Stream-Url': 'snapshot-worker'}
    )

# Rota para servir snapshots salvos
SNAPSHOT_DIR = Path(os.getenv("SNAPSHOT_DIR", "snapshots")).resolve()
SNAPSHOT_DIR.mkdir(exist_ok=True)
SHARE_DIR = Path(os.getenv("SHARE_DIR", "share")).resolve()
VISION_ALERTS_DIR = SHARE_DIR / "alerts"
VISION_ALERT_FILENAME_RE = re.compile(r"^camera_\d+_vehicle_in_street\.jpg$")

@app.route('/snapshots/<path:filename>')
@login_required
@admin_required
def serve_snapshot(filename):
    if not SNAPSHOT_FILENAME_RE.fullmatch(filename):
        return Response("Snapshot não encontrado.", status=404, mimetype='text/plain')
    return send_from_directory(SNAPSHOT_DIR, filename, as_attachment=False)


@app.route('/vision-alerts/<int:alert_id>/image')
@login_required
def serve_vision_alert_image(alert_id):
    alert = db.session.get(VisionAlert, alert_id)
    if not alert or not VISION_ALERT_FILENAME_RE.fullmatch(alert.image_filename or ''):
        return Response("Imagem do alerta n\u00e3o encontrada.", status=404, mimetype='text/plain')
    camera = Camera.query.filter_by(channel_number=alert.camera_channel).first()
    if not camera:
        return Response("C\u00e2mera do alerta n\u00e3o encontrada.", status=404, mimetype='text/plain')
    if g.current_user.role != 'admin' and camera not in g.current_user.cameras:
        return Response("Acesso negado ao alerta.", status=403, mimetype='text/plain')
    return send_from_directory(VISION_ALERTS_DIR, alert.image_filename, as_attachment=False)

# Página rápida para acionar portão via atalho PWA/home screen
@app.route('/quick/gate/<int:channel>')
@login_required
def quick_gate(channel):
    # Segurança básica: só permite 1 e 2 como no endpoint normal
    if channel not in (1, 2):
        return Response("Portão não disponível.", status=404, mimetype='text/plain')
    # Renderiza uma página mínima que dispara o POST com CSRF ao carregar
    csrf = session.get('csrf_token', '')
    return render_template('quick_gate.html', channel=channel, csrf_token=csrf)

# Rota para acionar a saída de alarme (portão)
def perform_gate_operation(channel, user_id):
    """
    Envia o comando para acionar uma porta na Multi Box (ExAlarmOut)
    usando a API JSON-RPC, conforme descoberto na análise do ficheiro HAR.
    """
    user = db.session.get(User, user_id)
    if not user:
        logging.error("Utilizador %s não encontrado para o acionamento.", user_id)
        return Response("Utilizador não encontrado.", status=401, mimetype='text/plain')
    # Todos os utilizadores autenticados podem acionar portões disponíveis

    rpc_url = f"{DVR_BASE_URL}/RPC2"

    # Somente portões 1 e 2 são suportados e ambos usam o mesmo pulso (2 saídas ligadas simultaneamente)
    if channel not in (1, 2):
        return Response(f"Portão {channel} não disponível.", status=404, mimetype='text/plain')

    # Comportamento padrão: ligar duas saídas simultaneamente por 5s, depois desligar
    on_table = [{"Mode": 1}, {"Mode": 1}]
    off_table = [{"Mode": 0}, {"Mode": 0}]

    # 1) Tenta primeiro com a credencial estocada (cache de sessão do dispositivo)
    session_id = get_device_session_cached()
    if not session_id:
        return Response("Falha ao obter sessão do dispositivo (Selenium). Verifique Chrome/Driver/Internet ou defina CHROME_BINARY/CHROMEDRIVER_PATH.", status=502, mimetype='text/plain')

    # Payloads para os comandos JSON-RPC com session do WebClient
    on_payload = {
        "method": "configManager.setConfig",
        "params": {"name": "ExAlarmOut", "table": on_table},
        "id": 101,
        "session": session_id
    }
    off_payload = {
        "method": "configManager.setConfig",
        "params": {"name": "ExAlarmOut", "table": off_table},
        "id": 102,
        "session": session_id
    }

    try:
        # O uso de requests.Session pode ser instável com alguns servidores de DVR.
        # Faremos requisições separadas para garantir que cada uma seja uma nova conexão.

        headers = {
            "Content-Type": "application/json",
            "User-Agent": "Mozilla/5.0",
            "Origin": DVR_BASE_URL,
            "Referer": f"{DVR_BASE_URL}/",
            "X-Requested-With": "XMLHttpRequest"
        }

        def _get_exalarmout_modes(sess_id: str):
            """Tenta ler os estados atuais da tabela ExAlarmOut. Retorna lista de 'Mode' ou None."""
            get_payload = {
                "method": "configManager.getConfig",
                "params": {"name": "ExAlarmOut"},
                "id": 1001,
                "session": sess_id
            }
            try:
                r = requests.post(rpc_url, json=get_payload, headers=headers, timeout=6, verify=DVR_VERIFY_TLS)
                if not r.ok:
                    return None
                data = r.json()
                table = None
                if isinstance(data, dict):
                    table = ((data.get('result') or {}).get('table') if isinstance(data.get('result'), dict) else data.get('table'))
                if isinstance(table, list):
                    modes = []
                    for item in table:
                        if isinstance(item, dict) and 'Mode' in item:
                            modes.append(item.get('Mode'))
                    return modes if modes else None
            except Exception:
                return None
            return None

        def _pulse_with_session(sess_id: str):
            # Envia ON, verifica estado e sempre tenta OFF em um bloco finally.
            local_on_payload = dict(on_payload)
            local_on_payload['session'] = sess_id
            local_off_payload = dict(off_payload)
            local_off_payload['session'] = sess_id

            on_attempted = False
            try:
                logging.info(
                    "Utilizador %s acionando portão %s.", user.username, channel
                )
                on_attempted = True
                on_resp = requests.post(
                    rpc_url,
                    json=local_on_payload,
                    headers=headers,
                    timeout=8,
                    verify=DVR_VERIFY_TLS,
                )
                on_resp.raise_for_status()

                time.sleep(0.2)
                modes = _get_exalarmout_modes(sess_id)
                activated = isinstance(modes, list) and any(m == 1 for m in modes[:2])
                time.sleep(5)
                return activated, modes
            finally:
                if on_attempted:
                    off_resp = requests.post(
                        rpc_url,
                        json=local_off_payload,
                        headers=headers,
                        timeout=8,
                        verify=DVR_VERIFY_TLS,
                    )
                    off_resp.raise_for_status()
                    logging.info("Comando OFF confirmado para o portão %s.", channel)

        # 2) Tenta com a sessão em cache
        activated, modes = _pulse_with_session(session_id)

        # Não repete automaticamente um comando físico quando o estado não é confirmado.
        if not activated:
            invalidate_device_session()
            log_event(
                user_id,
                'GATE_UNCONFIRMED',
                f"Portão {channel}: pulso enviado, mas estado de ativação não confirmado.",
            )
            return Response(
                "Pulso enviado e desligamento solicitado, mas o estado de ativação não foi confirmado.",
                status=502,
                mimetype='text/plain',
            )

        # Captura snapshots das 4 primeiras câmeras e grava o evento com paths
        snapshot_paths = []
        try:
            cams = Camera.query.order_by(Camera.channel_number.asc()).limit(4).all()
            for cam in cams:
                snap_url = f"{DVR_BASE_URL}/cgi-bin/snapshot.cgi?channel={cam.channel_number}"
                r = requests.get(
                    snap_url,
                    auth=HTTPDigestAuth(DVR_USER, DVR_PASS),
                    timeout=6,
                    verify=DVR_VERIFY_TLS
                )
                if r.ok and r.content:
                    ts = datetime.now().strftime('%Y%m%d_%H%M%S')
                    fname = f"gate{channel}_{ts}_cam{cam.channel_number}.jpg"
                    fpath = SNAPSHOT_DIR / fname
                    with open(fpath, 'wb') as f:
                        f.write(r.content)
                    snapshot_paths.append(fname)
        except Exception as e:
            logging.error(f"Falha ao capturar snapshots: {e}")

        # Grava o evento no log, incluindo snapshots no texto
        desc = f"Portão {channel} acionado pelo utilizador {user.username}"
        if snapshot_paths:
            desc += f" [SNAPSHOTS]: {','.join(snapshot_paths)}"
        log_event(user_id, 'GATE_OPEN', desc)

        logging.info("Comando do portão %s concluído com sucesso.", channel)
        # Retorna uma pequena imagem transparente para que o evento 'onload' do JS (fetch) funcione
        return Response(
            (b'GIF89a\x01\x00\x01\x00\x80\x00\x00\xff\xff\xff\x00\x00\x00!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;'), 
            mimetype='image/gif'
        )

    except requests.exceptions.RequestException:
        logging.exception("Erro ao acionar ou desligar a saída do portão %s.", channel)
        return Response(
            "Falha de comunicação ao acionar o portão.",
            status=502,
            mimetype='text/plain',
        )

# Endpoint administrativo para renovar a sessão do dispositivo manualmente
GATE_LOCK_KEY = "portaria:gate:inflight"
GATE_COOLDOWN_KEY = "portaria:gate:last-request"
GATE_OPERATION_LOCK_TTL = env_int("GATE_OPERATION_LOCK_TTL", 90, 30, 600)
_RELEASE_REDIS_LOCK = """
if redis.call('get', KEYS[1]) == ARGV[1] then
    return redis.call('del', KEYS[1])
end
return 0
"""


def _release_gate_lock(token):
    if not token:
        return
    try:
        redis_client.eval(_RELEASE_REDIS_LOCK, 1, GATE_LOCK_KEY, token)
    except redis_lib.exceptions.RedisError:
        logging.exception("Falha ao liberar lock distribuído do portão.")


def _acquire_gate_request():
    token = secrets.token_urlsafe(24)
    try:
        if not redis_client.set(GATE_LOCK_KEY, token, nx=True, ex=GATE_OPERATION_LOCK_TTL):
            return None, ("Já existe um acionamento de portão em andamento.", 409, {})
        last_request = redis_client.get(GATE_COOLDOWN_KEY)
        if last_request:
            remaining = GATE_COOLDOWN_SECONDS - (time.time() - float(last_request))
            if remaining > 0:
                _release_gate_lock(token)
                retry_after = max(1, int(remaining) + 1)
                return None, (
                    "Aguarde antes de realizar um novo acionamento.",
                    429,
                    {"Retry-After": str(retry_after)},
                )
        redis_client.set(GATE_COOLDOWN_KEY, str(time.time()), ex=max(GATE_COOLDOWN_SECONDS * 2, 60))
        return token, None
    except (redis_lib.exceptions.RedisError, ValueError):
        _release_gate_lock(token)
        return None, ("A fila de acionamento está indisponível.", 503, {})


@celery.task(bind=True, name="portaria.open_gate")
def open_gate_task(self, channel, user_id, lock_token):
    try:
        with app.app_context():
            result = perform_gate_operation(channel, user_id)
        status_code = getattr(result, "status_code", 200)
        if status_code >= 400:
            return {"status": "failed", "channel": channel, "http_status": status_code}
        return {"status": "completed", "channel": channel}
    finally:
        _release_gate_lock(lock_token)


@single_gate_operation
def _perform_sync_gate(channel, user_id):
    return perform_gate_operation(channel, user_id)


@app.route('/gate/<int:channel>', methods=['POST'])
@login_required
def open_gate(channel):
    if channel not in (1, 2):
        return Response(f"Portão {channel} não disponível.", status=404, mimetype='text/plain')
    user_id = session.get('user_id')
    if ASYNC_GATE_OPERATIONS:
        lock_token, error = _acquire_gate_request()
        if error:
            message, status, headers = error
            return Response(message, status=status, headers=headers, mimetype='text/plain')
        try:
            job = open_gate_task.apply_async(
                args=[channel, user_id, lock_token],
                queue="gates",
            )
        except Exception:
            _release_gate_lock(lock_token)
            logging.exception("Falha ao publicar acionamento do portão.")
            return Response("Falha ao publicar o acionamento do portão.", status=503, mimetype='text/plain')
        log_event(user_id, 'GATE_REQUESTED', f"Acionamento do portão {channel} enfileirado.")
        return jsonify({"status": "queued", "job_id": job.id, "channel": channel}), 202
    return _perform_sync_gate(channel=channel, user_id=user_id)


@app.route('/api/admin/refresh-device-session', methods=['POST'])
@login_required
@admin_required
def refresh_device_session():
    if ASYNC_GATE_OPERATIONS:
        try:
            job = refresh_device_session_task.apply_async(queue="gates")
        except Exception:
            logging.exception("Falha ao publicar a renovação da sessão do dispositivo.")
            return Response("Fila do dispositivo indisponível.", status=503, mimetype='text/plain')
        return jsonify({"status": "queued", "job_id": job.id}), 202
    new_sess = get_device_session_cached(force_refresh=True)
    if new_sess:
        return jsonify({"message": "Sessão do dispositivo obtida com sucesso."})
    return Response("Falha ao obter a sessão do dispositivo.", status=502, mimetype='text/plain')


@celery.task(name="portaria.refresh_device_session")
def refresh_device_session_task():
    with app.app_context():
        return {"status": "ok"} if get_device_session_cached(force_refresh=True) else {"status": "failed"}


# --- Rotas de Autenticação e API ---

@app.route('/api/login', methods=['POST'])
def login():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return Response("Dados inválidos.", status=400, mimetype='text/plain')

    username = str(data.get('username', '')).strip()
    password = data.get('password', '')
    remember_me = data.get('remember_me') is True

    if not username or not isinstance(password, str) or len(username) > 80 or len(password) > 256:
        return Response("Nome de utilizador ou senha inválidos.", status=401, mimetype='text/plain')

    login_key = f"{request.remote_addr or 'unknown'}:{username.casefold()}"
    if login_attempt_is_limited(login_key):
        return Response(
            "Muitas tentativas de login. Aguarde antes de tentar novamente.",
            status=429,
            headers={"Retry-After": str(LOGIN_WINDOW_SECONDS)},
            mimetype='text/plain',
        )

    user = User.query.filter_by(username=username).first()
    password_valid = (
        user.check_password(password)
        if user
        else check_password_hash(DUMMY_PASSWORD_HASH, password)
    )

    if user and password_valid:
        record_login_attempt(login_key, succeeded=True)
        # Limpa qualquer sessão anterior para reduzir risco de fixação.
        session.clear()
        session.permanent = remember_me
        session['user_id'] = user.id
        session['username'] = user.username
        session['role'] = user.role
        session['csrf_token'] = secrets.token_urlsafe(32)
        log_event(user.id, 'LOGIN', f"Utilizador {username} logado com sucesso.")
        resp = jsonify({"message": "Login bem-sucedido!"})
        if remember_me:
            try:
                token = issue_remember_token(user)
                set_remember_cookie(resp, token)
            except Exception as e:
                logging.error(f"Falha ao definir remember_token: {e}")
        else:
            clear_remember_tokens(user.id)
            clear_remember_cookie(resp)
        return resp
    
    record_login_attempt(login_key, succeeded=False)
    return Response("Nome de utilizador ou senha inválidos.", status=401, mimetype='text/plain')

@app.route('/api/logout', methods=['POST'])
@login_required
def logout():
    user_id = session['user_id']
    username = session['username']
    log_event(user_id, 'LOGOUT', f"Utilizador {username} deslogado.")
    clear_remember_tokens(user_id)
    session.clear()
    resp = jsonify({"message": "Logout bem-sucedido!"})
    clear_remember_cookie(resp)
    return resp

@app.route('/api/session-data')
@login_required
def get_session_data():
    user = g.current_user
    cameras = cameras_for_user(user)

    # Prepara os dados para o frontend
    cameras_data = [{"id": cam.channel_number, "name": cam.name} for cam in cameras]
    # Expor apenas portões 1 e 2
    gates_data = [
        {"id": 1, "name": "Portão 1", "color": "blue"},
        {"id": 2, "name": "Portão 2", "color": "green"},
    ]

    is_admin = user.role == 'admin'

    return jsonify({
        "user_id": user.id,
        "username": user.username,
        "display_name": user.display_name or user.username,
        "is_admin": is_admin,
        "cameras": cameras_data,
        "gates": gates_data,
        "csrf_token": session.get('csrf_token', ''),
        # Adiciona os campos de perfil para a funcionalidade "Editar Meu Perfil"
        "email1": user.email1,
        "email2": user.email2,
        "phone_numbers": [p.number for p in user.phone_numbers]
    })

# --- Alertas de visão computacional ---

def serialize_vision_alert(alert):
    return {
        "id": alert.id,
        "camera_channel": alert.camera_channel,
        "alert_type": alert.alert_type,
        "object_label": alert.object_label,
        "confidence": round(float(alert.confidence), 4),
        "detection_count": alert.detection_count,
        "image_url": url_for("serve_vision_alert_image", alert_id=alert.id),
        "detected_at": alert.detected_at.isoformat() + "Z",
        "last_seen_at": alert.last_seen_at.isoformat() + "Z",
        "status": alert.status,
    }


@app.route('/api/alerts')
@login_required
def get_vision_alerts():
    status = request.args.get("status", "open").strip().lower()
    if status not in {"open", "acknowledged", "all"}:
        return Response("Status de alerta inválido.", status=400, mimetype='text/plain')

    query = VisionAlert.query
    if status != "all":
        query = query.filter_by(status=status)
    if g.current_user.role != 'admin':
        permitted_channels = [camera.channel_number for camera in g.current_user.cameras]
        if not permitted_channels:
            return jsonify([])
        query = query.filter(VisionAlert.camera_channel.in_(permitted_channels))
    query = query.order_by(VisionAlert.last_seen_at.desc()).limit(100)
    return jsonify([serialize_vision_alert(alert) for alert in query.all()])


@app.route('/api/alerts/<int:alert_id>/acknowledge', methods=['POST'])
@login_required
def acknowledge_vision_alert(alert_id):
    alert = db.session.get(VisionAlert, alert_id)
    if not alert:
        return Response("Alerta não encontrado.", status=404, mimetype='text/plain')
    camera = Camera.query.filter_by(channel_number=alert.camera_channel).first()
    if not camera:
        return Response("Câmera do alerta não encontrada.", status=404, mimetype='text/plain')
    if g.current_user.role != 'admin' and camera not in g.current_user.cameras:
        return Response("Acesso negado ao alerta.", status=403, mimetype='text/plain')
    alert.status = "acknowledged"
    alert.acknowledged_at = datetime.utcnow()
    alert.acknowledged_by = g.current_user.id
    db.session.commit()
    return jsonify(serialize_vision_alert(alert))


# --- Rotas de Administração ---

@app.route('/api/admin/users', methods=['POST'])
@login_required
@admin_required
def create_user():
    """Cria um novo utilizador."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return Response("Dados inválidos.", status=400, mimetype='text/plain')

    username = str(data.get('username', '')).strip()
    password = data.get('password')
    role = str(data.get('role', 'user')).strip().lower()

    if not USERNAME_RE.fullmatch(username):
        return Response(
            "O usuário deve ter de 3 a 80 caracteres: letras, números, ponto, hífen ou sublinhado.",
            status=400,
            mimetype='text/plain',
        )
    password_error = validate_password(password, required=True)
    if password_error:
        return Response(password_error, status=400, mimetype='text/plain')
    if role not in ALLOWED_ROLES:
        return Response("Função de utilizador inválida.", status=400, mimetype='text/plain')
    contact_data, contact_error = validate_contact_data(data)
    if contact_error:
        return Response(contact_error, status=400, mimetype='text/plain')

    if User.query.filter_by(username=username).first():
        return Response("O nome de utilizador já está em uso.", status=409, mimetype='text/plain')

    new_user = User(
        username=username,
        display_name=contact_data['display_name'],
        email1=contact_data['email1'],
        email2=contact_data['email2'],
        role=role,
    )
    new_user.set_password(password)

    for number_str in contact_data['phone_numbers']:
        db.session.add(PhoneNumber(number=number_str, user=new_user))

    db.session.add(new_user)
    db.session.commit()
    log_event(session['user_id'], 'USER_CREATE', f"Utilizador '{new_user.username}' (ID: {new_user.id}) criado pelo admin {session['username']}.")
    return jsonify({"message": "Utilizador criado com sucesso!"}), 201

@app.route('/api/admin/users')
@login_required
@admin_required
def get_users():
    """Retorna uma lista de todos os utilizadores (sem a senha)."""
    # Usar selectinload para carregar eficientemente a relação one-to-many
    users = User.query.options(db.selectinload(User.phone_numbers)).all()
    users_data = [{
        "id": u.id,
        "username": u.username,
        "display_name": u.display_name or u.username, # Fallback para o username
        "role": u.role,
        "email1": u.email1,
        "email2": u.email2,
        "phone_numbers": [p.number for p in u.phone_numbers]
    } for u in users]
    return jsonify(users_data)

@app.route('/api/admin/logs')
@login_required
@admin_required
def get_logs():
    """Retorna os últimos 200 logs de eventos."""
    logs = EventLog.query.order_by(EventLog.timestamp.desc()).limit(200).all()
    logs_data = []
    for log in logs:
        attachments = []
        desc = log.description or ''
        marker = '[SNAPSHOTS]:'
        if marker in desc:
            try:
                # Extrai lista após o marcador
                parts = desc.split(marker, 1)
                desc = parts[0].strip()
                files_part = parts[1].strip()
                # separar por vírgula
                for fn in files_part.split(','):
                    fn = fn.strip()
                    if fn:
                        attachments.append(fn)
            except Exception:
                pass
        # Converte UTC (armazenado) para horário local do servidor
        try:
            ts_local = log.timestamp.replace(tzinfo=timezone.utc).astimezone()
        except Exception:
            ts_local = log.timestamp
        logs_data.append({
            "id": log.id,
            "timestamp": ts_local.strftime('%d/%m/%Y %H:%M:%S'),
            "username": log.user.username if log.user else "Utilizador Apagado",
            "event_type": log.event_type,
            "description": desc,
            "attachments": attachments
        })
    return jsonify(logs_data)

@app.route('/api/admin/users/<int:user_id>', methods=['PUT', 'POST'])
@login_required
#@admin_required # Removido daqui para permitir que o próprio utilizador edite
def update_user(user_id):
    """Atualiza os dados de um utilizador."""
    # Verifica se o utilizador é admin ou se está a editar o seu próprio perfil
    is_admin = session.get('role') == 'admin'
    is_self = session.get('user_id') == user_id

    if not is_admin and not is_self:
        return Response("Acesso negado. Não tem permissão para editar este utilizador.", status=403, mimetype='text/plain')

    user_to_update = User.query.get_or_404(user_id)
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return Response("Dados inválidos.", status=400, mimetype='text/plain')

    new_username = data.get('username')
    new_password = data.get('password')
    contact_data, contact_error = validate_contact_data(data)
    if contact_error:
        return Response(contact_error, status=400, mimetype='text/plain')

    # Validação do nome de utilizador
    if not is_admin and 'username' in data and data['username'] != user_to_update.username:
        return Response("Não pode alterar o seu nome de login.", status=403, mimetype='text/plain')

    if new_username is not None:
        if not isinstance(new_username, str):
            return Response("Nome de utilizador inválido.", status=400, mimetype='text/plain')
        new_username = new_username.strip()
    if new_username and new_username != user_to_update.username:
        if not USERNAME_RE.fullmatch(new_username):
            return Response("Nome de utilizador inválido.", status=400, mimetype='text/plain')
        # Verifica se o novo nome de utilizador já existe
        if User.query.filter_by(username=new_username).first():
            return Response("O nome de utilizador já está em uso.", status=409, mimetype='text/plain')
        user_to_update.username = new_username

    user_to_update.display_name = contact_data['display_name']
    user_to_update.email1 = contact_data['email1']
    user_to_update.email2 = contact_data['email2']

    # Atualiza a senha se uma nova for fornecida e não for vazia
    if new_password:
        password_error = validate_password(new_password)
        if password_error:
            return Response(password_error, status=400, mimetype='text/plain')
        user_to_update.set_password(new_password)
        RememberToken.query.filter_by(user_id=user_to_update.id).delete()

    user_to_update.phone_numbers.clear() # Isso apaga os números existentes devido ao cascade="all, delete-orphan"
    for number_str in contact_data['phone_numbers']:
        user_to_update.phone_numbers.append(PhoneNumber(number=number_str, user=user_to_update))

    db.session.commit()
    log_event(session['user_id'], 'USER_UPDATE', f"Utilizador '{user_to_update.username}' (ID: {user_to_update.id}) atualizado pelo admin {session['username']}.")
    return jsonify({"message": "Utilizador atualizado com sucesso!"})

@app.route('/api/admin/users/<int:user_id>', methods=['DELETE'])
@login_required
@admin_required
def delete_user(user_id):
    """Apaga um utilizador."""
    if session.get('user_id') == user_id:
        return Response("Não pode apagar a sua própria conta de administrador.", status=403, mimetype='text/plain')

    user_to_delete = User.query.get_or_404(user_id)
    username_deleted = user_to_delete.username
    
    # Apaga as permissões de câmara manualmente antes de apagar o utilizador
    user_to_delete.cameras.clear()

    db.session.delete(user_to_delete)
    db.session.commit()

    log_event(session['user_id'], 'USER_DELETE', f"Utilizador '{username_deleted}' (ID: {user_id}) apagado pelo admin {session['username']}.")
    return jsonify({"message": "Utilizador apagado com sucesso!"})

if __name__ == '__main__':
    print("Iniciando servidor proxy na porta 1000...")
    print("Por favor, aceda a http://127.0.0.1:1000 no seu navegador.")
    # Executando na porta 1000 e host='0.0.0.0' (debug desativado)
    app.run(host='0.0.0.0', port=1000, debug=False)

