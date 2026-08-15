import requests
import time
import os
import json
import secrets
import logging
from datetime import datetime, timezone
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
from datetime import datetime, timedelta
from flask import Flask, Response, request, session, jsonify, redirect, url_for, send_from_directory, render_template
import hashlib
from flask_cors import CORS  # Importa a biblioteca CORS
from requests.auth import HTTPDigestAuth
from dotenv import load_dotenv
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
from pathlib import Path

# Carrega as variáveis de ambiente do ficheiro .env
load_dotenv()

# --- Configurações do DVR ---
DVR_IP = os.getenv("DVR_IP")
DVR_PORT = os.getenv("DVR_PORT")
DVR_USER = os.getenv("DVR_USER")
DVR_PASS = os.getenv("DVR_PASS")
# Selenium/device session options
USE_SELENIUM_LOGIN = os.getenv("USE_SELENIUM_LOGIN", "true").lower() in ("1", "true", "yes")
SELENIUM_HEADLESS = os.getenv("SELENIUM_HEADLESS", "true").lower() in ("1", "true", "yes")
CHROME_BINARY = os.getenv("CHROME_BINARY")  # opcional
CHROMEDRIVER_PATH = os.getenv("CHROMEDRIVER_PATH")  # opcional
# --------------------------

app = Flask(__name__, template_folder='templates')
# Chave secreta para gerir sessões de login. Carrega de uma variável de ambiente
# para garantir persistência entre reinícios. Se não definida, gera uma aleatória.
# Em produção, DEVE ser uma string longa e aleatória definida no ambiente.
app.config['SECRET_KEY'] = os.getenv('FLASK_SECRET_KEY', os.urandom(24))
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///portaria.db' # Usaremos um arquivo de banco de dados SQLite
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db = SQLAlchemy(app)
# CORS não é mais estritamente necessário se o HTML for servido pelo Flask,
# mas é bom manter para flexibilidade futura.
CORS(app, supports_credentials=True)

# Cookies de sessão mais seguros sob HTTPS
app.config['SESSION_COOKIE_SECURE'] = True
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'

# Desativa os avisos sobre conexões não seguras, pois estamos a aceder a um dispositivo local.
requests.packages.urllib3.disable_warnings()

# Injeta variáveis globais nos templates (ex.: CSRF token)
@app.context_processor
def inject_globals():
    return {
        'CSRF_TOKEN': session.get('csrf_token', '')
    }

# Healthcheck simples para Nginx/upstreams
@app.route('/health')
def health():
    return jsonify({"status": "ok"})

# -----------------
# Configuração de streaming
# -----------------
PREFER_DVR_MJPEG = os.getenv('PREFER_DVR_MJPEG', 'true').lower() in ("1", "true", "yes")
SNAPSHOT_STREAM_FPS = int(os.getenv('SNAPSHOT_STREAM_FPS', '4'))  # usado no fallback para gerar MJPEG via snapshots
STREAM_DEBUG = os.getenv('STREAM_DEBUG', 'false').lower() in ("1", "true", "yes")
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
        snapshot_url = f"http://{DVR_IP}:{DVR_PORT}/cgi-bin/snapshot.cgi?channel={self.channel}"
        auth = HTTPDigestAuth(DVR_USER, DVR_PASS)
        while not self.stop_event.is_set():
            t0 = time.time()
            try:
                r = requests.get(snapshot_url, auth=auth, timeout=6, verify=False)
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
            return redirect(url_for('login_page'))
    except Exception:
        pass
    return response

# -----------------
# Login via Selenium (igual ao script) – faz login a cada uso e retorna SessionID
# -----------------

def get_session_via_selenium_once():
    if not SELENIUM_AVAILABLE:
        logging.error("Selenium não está disponível no ambiente atual.")
        return None
    options = webdriver.ChromeOptions()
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
        login_url = f"http://{DVR_IP}:{DVR_PORT}/"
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

@app.before_request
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
            sess = get_session_via_selenium_once()
            if sess:
                rpc_url = f"http://{DVR_IP}:{DVR_PORT}/RPC2"
                headers = {
                    "Content-Type": "application/json",
                    "User-Agent": "Mozilla/5.0",
                    "Origin": f"http://{DVR_IP}:{DVR_PORT}",
                    "Referer": f"http://{DVR_IP}:{DVR_PORT}/",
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
                    resp = requests.post(rpc_url, json=get_payload, headers=headers, timeout=6, verify=False)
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
                        r = requests.post(rpc_url, json=off_payload, headers=headers, timeout=6, verify=False)
                        if r.ok:
                            logging.info("Monitor: saídas 1/2 desligadas preventivamente.")
                    except Exception as e:
                        logging.error(f"Monitor: falha ao enviar desligar: {e}")
        except Exception as e:
            logging.error(f"Monitor: erro na verificação: {e}")
        finally:
            stop_monitor_event.wait(10)

@app.before_request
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


class RememberToken(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
    token_hash = db.Column(db.String(64), unique=True, nullable=False, index=True)
    issued_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    user = db.relationship('User', backref=db.backref('remember_tokens', lazy=True, cascade="all, delete-orphan"))

# --- Decorador de Autenticação ---
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            return Response("Acesso não autorizado. Por favor, faça o login.", status=401, mimetype='text/plain')
        return f(*args, **kwargs)
    return decorated_function

def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session or session.get('role') != 'admin':
            return Response("Acesso restrito a administradores.", status=403, mimetype='text/plain')
        # Se o login_required já foi usado, não precisamos verificar o user_id novamente.
        return f(*args, **kwargs)
    return decorated_function

# --- Funções de Logging ---
def log_event(user_id, event_type, description):
    """Grava um evento no banco de dados."""
    try:
        new_log = EventLog(user_id=user_id, event_type=event_type, description=description)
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
        user = User.query.get(rec.user_id)
        if not user:
            return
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
    max_age = 365 * 24 * 60 * 60
    resp.set_cookie(
        'remember_token', token,
        max_age=max_age,
        secure=True,
        httponly=True,
        samesite='Lax',
        path='/'
    )
    return resp


def clear_remember_cookie(resp):
    resp.delete_cookie('remember_token', path='/')
    return resp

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

# Define o tempo de vida da sessão permanente (por exemplo, 31 dias)
app.permanent_session_lifetime = timedelta(days=365)

# Rota para buscar o snapshot de uma câmera específica
@app.route('/camera/<int:channel>')
@login_required
def get_camera_snapshot(channel):
    """ Busca um snapshot da câmera através do DVR. """
    snapshot_url = f"http://{DVR_IP}:{DVR_PORT}/cgi-bin/snapshot.cgi?channel={channel}"
    try:
        resp = requests.get(
            snapshot_url,
            auth=HTTPDigestAuth(DVR_USER, DVR_PASS),
            stream=True,
            timeout=5,
            verify=False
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
    # Todos os utilizadores autenticados podem acessar todas as câmeras
    if not session.get('user_id'):
        return Response("Acesso não autorizado.", status=401, mimetype='text/plain')

    # 1) Tenta proxy de MJPEG nativo do DVR (Dahua/Intelbras costuma expor este endpoint)
    if PREFER_DVR_MJPEG:
        # Tente primeiro o subtype=1 (substream), que já confirmamos responder 200
        candidates = [
            f"http://{DVR_IP}:{DVR_PORT}/cgi-bin/mjpg/video.cgi?channel={channel}&subtype=1",
            f"http://{DVR_IP}:{DVR_PORT}/cgi-bin/mjpg/video.cgi?channel={channel}&subtype=0",
            f"http://{DVR_IP}:{DVR_PORT}/cgi-bin/mjpg/video.cgi?channel={channel}",
        ]
        auth = HTTPDigestAuth(DVR_USER, DVR_PASS)
        for url in candidates:
            try:
                if STREAM_DEBUG:
                    print(f"[STREAM] Trying MJPEG upstream: {url}")
                headers = { 'User-Agent': 'Mozilla/5.0', 'Accept': '*/*', 'Connection': 'keep-alive' }
                upstream = requests.get(url, auth=auth, headers=headers, stream=True, timeout=10, verify=False)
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
SNAPSHOT_DIR = Path("snapshots").resolve()
SNAPSHOT_DIR.mkdir(exist_ok=True)

@app.route('/snapshots/<path:filename>')
@login_required
def serve_snapshot(filename):
    return send_from_directory(SNAPSHOT_DIR, filename, as_attachment=False)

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
@app.route('/gate/<int:channel>', methods=['POST'])
@login_required
def open_gate(channel):
    """
    Envia o comando para acionar uma porta na Multi Box (ExAlarmOut)
    usando a API JSON-RPC, conforme descoberto na análise do ficheiro HAR.
    """
    # Verificação básica de CSRF via header
    csrf_header = request.headers.get('X-CSRF-Token', '')
    if not csrf_header or csrf_header != session.get('csrf_token'):
        return Response("Falha de verificacao CSRF.", status=403, mimetype='text/plain')

    user_id = session.get('user_id')
    user = User.query.get(user_id)
    # Todos os utilizadores autenticados podem acionar portões disponíveis

    rpc_url = f"http://{DVR_IP}:{DVR_PORT}/RPC2"

    # Somente portões 1 e 2 são suportados e ambos usam o mesmo pulso (2 saídas ligadas simultaneamente)
    if channel not in (1, 2):
        return Response(f"Portão {channel} não disponível.", status=404, mimetype='text/plain')

    # Comportamento padrão: ligar duas saídas simultaneamente por 2s, depois desligar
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
            "Origin": f"http://{DVR_IP}:{DVR_PORT}",
            "Referer": f"http://{DVR_IP}:{DVR_PORT}/",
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
                r = requests.post(rpc_url, json=get_payload, headers=headers, timeout=6, verify=False)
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
            # Envia ON, verifica estado, aguarda 2s e envia OFF. Retorna True se 'ativado' detectado.
            local_on_payload = dict(on_payload)
            local_on_payload['session'] = sess_id
            local_off_payload = dict(off_payload)
            local_off_payload['session'] = sess_id

            print(f"Utilizador '{user.username}' acionando ON (sessão cacheada={sess_id==session_id}) para a Multi Box (ExAlarmOut) canal {channel}...")
            on_resp = requests.post(rpc_url, json=local_on_payload, headers=headers, timeout=8, verify=False)
            on_resp.raise_for_status()
            print(f"Resposta da Multi Box (ON): {on_resp.status_code} - {on_resp.text.strip()}")

            # Pequena espera para o firmware refletir estado
            time.sleep(0.2)
            modes = _get_exalarmout_modes(sess_id)
            activated = False
            if isinstance(modes, list):
                activated = any((m == 1) for m in modes[:2])

            # Mantém o pulso por 5 segundos
            print("Aguardando 5 segundos...")
            time.sleep(5)

            print(f"Utilizador '{user.username}' acionando OFF para a Multi Box (ExAlarmOut) canal {channel}...")
            off_resp = requests.post(rpc_url, json=local_off_payload, headers=headers, timeout=8, verify=False)
            off_resp.raise_for_status()
            print(f"Resposta da Multi Box (OFF): {off_resp.status_code} - {off_resp.text.strip()}")

            return activated, modes

        # 2) Tenta com a sessão em cache
        activated, modes = _pulse_with_session(session_id)

        # 3) Se não conseguirmos ler ou estado diferente de 'ativado', executa coleta manual (força refresh) e tenta novamente
        if not activated:
            print("Estado não confirmado como 'ativado' ou leitura falhou. Forçando coleta manual de sessão (Selenium) e tentando novamente...")
            fresh_session = get_device_session_cached(force_refresh=True)
            if not fresh_session:
                return Response("Falha ao obter sessão do dispositivo (coleta manual).", status=502, mimetype='text/plain')
            activated2, modes2 = _pulse_with_session(fresh_session)
            if not activated2:
                return Response("Falha ao ativar saída após coleta manual de sessão.", status=502, mimetype='text/plain')

        # Captura snapshots das 4 primeiras câmeras e grava o evento com paths
        snapshot_paths = []
        try:
            cams = Camera.query.order_by(Camera.channel_number.asc()).limit(4).all()
            for cam in cams:
                snap_url = f"http://{DVR_IP}:{DVR_PORT}/cgi-bin/snapshot.cgi?channel={cam.channel_number}"
                r = requests.get(
                    snap_url,
                    auth=HTTPDigestAuth(DVR_USER, DVR_PASS),
                    timeout=6,
                    verify=False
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

        print("Comando de portão enviado com sucesso.")
        # Retorna uma pequena imagem transparente para que o evento 'onload' do JS (fetch) funcione
        return Response(
            (b'GIF89a\x01\x00\x01\x00\x80\x00\x00\xff\xff\xff\x00\x00\x00!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;'), 
            mimetype='image/gif'
        )

    except requests.exceptions.RequestException as e:
        error_message = f"Erro ao acionar a saída de alarme {channel}: {e}"
        print(error_message)
        return Response(error_message, status=500, mimetype='text/plain')

# Endpoint administrativo para renovar a sessão do dispositivo manualmente
@app.route('/api/admin/refresh-device-session', methods=['POST'])
@login_required
@admin_required
def refresh_device_session():
    new_sess = get_device_session_cached(force_refresh=True)
    if new_sess:
        return jsonify({"message": "Sessão do dispositivo obtida com sucesso."})
    return Response("Falha ao obter a sessão do dispositivo.", status=502, mimetype='text/plain')

# --- Rotas de Autenticação e API ---

@app.route('/api/login', methods=['POST'])
def login():
    data = request.get_json()
    username = data.get('username')
    password = data.get('password')
    remember_me = data.get('remember_me', False) # Pega o valor do checkbox

    user = User.query.filter_by(username=username).first()

    if user and user.check_password(password):
        session.permanent = remember_me # Define a sessão como permanente se "Lembrar Senha" estiver ativo
        session['user_id'] = user.id
        session['username'] = user.username
        session['role'] = user.role
        # Garantir sessão permanente por 1 ano
        session.permanent = True
        # Gera um token CSRF para proteger requisições que alteram estado
        session['csrf_token'] = secrets.token_urlsafe(32)
        log_event(user.id, 'LOGIN', f"Utilizador {username} logado com sucesso.")
        resp = jsonify({"message": "Login bem-sucedido!"})
        try:
            token = issue_remember_token(user)
            set_remember_cookie(resp, token)
        except Exception as e:
            logging.error(f"Falha ao definir remember_token: {e}")
        return resp
    
    return Response("Nome de utilizador ou senha inválidos.", status=401, mimetype='text/plain')

@app.route('/api/logout', methods=['POST'])
@login_required
def logout():
    log_event(session['user_id'], 'LOGOUT', f"Utilizador {session['username']} deslogado.")
    session.clear()
    return jsonify({"message": "Logout bem-sucedido!"})

@app.route('/api/session-data')
@login_required
def get_session_data():
    user = User.query.get(session['user_id'])
    
    # Todos os utilizadores têm acesso a todas as câmeras
    cameras = Camera.query.all()

    # Prepara os dados para o frontend
    cameras_data = [{"id": cam.channel_number, "name": cam.name} for cam in cameras]
    # Expor apenas portões 1 e 2
    gates_data = [{
        "id": cam.channel_number,
        "name": f"Portão {cam.channel_number}",
        "color": "blue" if cam.channel_number % 2 != 0 else "green"
    } for cam in cameras if cam.channel_number in (1, 2)]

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

# --- Rotas de Administração ---

@app.route('/api/admin/users', methods=['POST'])
@login_required
@admin_required
def create_user():
    """Cria um novo utilizador."""
    data = request.get_json()
    if not data:
        return Response("Dados inválidos.", status=400, mimetype='text/plain')

    username = data.get('username')
    password = data.get('password')

    if not username or not password:
        return Response("Nome de utilizador e senha são obrigatórios.", status=400, mimetype='text/plain')

    if User.query.filter_by(username=username).first():
        return Response(f"O nome de utilizador '{username}' já está em uso.", status=409, mimetype='text/plain')

    new_user = User(
        username=username,
        display_name=data.get('display_name'),
        email1=data.get('email1'),
        email2=data.get('email2'),
        # A role pode ser definida na criação, ou ter um padrão. Vamos manter o padrão 'user'.
        role=data.get('role', 'user') 
    )
    new_user.set_password(password)
    
    # Adiciona telefones se fornecidos
    phone_numbers = data.get('phone_numbers', [])
    if len(phone_numbers) > 10:
        return Response("Não é permitido mais de 10 números de telefone.", status=400, mimetype='text/plain')
    
    for number_str in phone_numbers:
        if number_str and number_str.strip():
            new_phone = PhoneNumber(number=number_str.strip(), user=new_user)
            db.session.add(new_phone)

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
    data = request.get_json()

    if not data:
        return Response("Dados inválidos.", status=400, mimetype='text/plain')

    new_username = data.get('username')
    new_display_name = data.get('display_name')
    new_password = data.get('password')
    new_email1 = data.get('email1')
    new_email2 = data.get('email2')
    new_phone_numbers = data.get('phone_numbers', [])

    # Validação do nome de utilizador
    if not is_admin and 'username' in data and data['username'] != user_to_update.username:
        return Response("Não pode alterar o seu nome de login.", status=403, mimetype='text/plain')

    if new_username and new_username != user_to_update.username:
        # Verifica se o novo nome de utilizador já existe
        if User.query.filter_by(username=new_username).first():
            return Response(f"O nome de utilizador '{new_username}' já está em uso.", status=409, mimetype='text/plain')
        user_to_update.username = new_username

    # Atualiza o nome de exibição (permite string vazia para remover)
    user_to_update.display_name = new_display_name
    user_to_update.email1 = new_email1
    user_to_update.email2 = new_email2

    # Atualiza a senha se uma nova for fornecida e não for vazia
    if new_password:
        user_to_update.set_password(new_password)

    # Validação e atualização dos números de telefone
    if len(new_phone_numbers) > 10:
        return Response("Não é permitido mais de 10 números de telefone.", status=400, mimetype='text/plain')

    # A forma mais simples de sincronizar é apagar os antigos e adicionar os novos.
    # Limpa os números de telefone existentes e adiciona os novos.
    user_to_update.phone_numbers.clear() # Isso apaga os números existentes devido ao cascade="all, delete-orphan"
    for number_str in new_phone_numbers:
        if number_str and number_str.strip(): # Ignora strings vazias ou só com espaços
            new_phone = PhoneNumber(number=number_str.strip(), user=user_to_update)
            user_to_update.phone_numbers.append(new_phone) # Adiciona à coleção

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

