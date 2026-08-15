import os
import hmac
import secrets
import time
from threading import Lock
from flask import Flask, jsonify, render_template, request, session, redirect, url_for, Response
from python.gate_controller import GateController
from functools import wraps
from dotenv import load_dotenv

load_dotenv()


def required_env(name):
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Variável de ambiente obrigatória ausente: {name}")
    if value.casefold().startswith("replace-with-"):
        raise RuntimeError(f"Substitua o valor de exemplo da variável {name}.")
    return value


def env_bool(name, default=False):
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def env_int(name, default, minimum, maximum):
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError as exc:
        raise RuntimeError(f"{name} deve ser um número inteiro.") from exc
    if not minimum <= value <= maximum:
        raise RuntimeError(f"{name} deve estar entre {minimum} e {maximum}.")
    return value

# --- Configurações ---
# Carregue as credenciais exclusivamente por variáveis de ambiente.
DEVICE_SCHEME = os.getenv("DVR_SCHEME", "http").strip().lower()
if DEVICE_SCHEME not in {"http", "https"}:
    raise RuntimeError("DVR_SCHEME deve ser 'http' ou 'https'.")
DEVICE_IP = f"{required_env('DVR_IP')}:{required_env('DVR_PORT')}"
DEVICE_BASE_URL = f"{DEVICE_SCHEME}://{DEVICE_IP}"
DEVICE_USER = required_env("DVR_USER")
DEVICE_PASS = required_env("DVR_PASS")

# Para o sistema de login, o Flask precisa de uma chave secreta para gerenciar as sessões
SECRET_KEY = required_env("FLASK_SECRET_KEY")
if len(SECRET_KEY) < 32:
    raise RuntimeError("FLASK_SECRET_KEY deve ter pelo menos 32 caracteres aleatórios.")

# Exemplo de usuários. Em uma aplicação real, isso viria de um banco de dados.
# A pasta 'instance' que você mencionou é o local ideal para um arquivo de banco de dados SQLite.
USERS = {
    required_env("SEED_ADMIN_USERNAME"): required_env("SEED_ADMIN_PASSWORD"),
    required_env("SEED_TEST_USERNAME"): required_env("SEED_TEST_PASSWORD"),
}
DUMMY_PASSWORD = secrets.token_urlsafe(32)
for configured_username, configured_password in USERS.items():
    if len(configured_password) < 12 or configured_password.casefold() == configured_username.casefold():
        raise RuntimeError("As senhas dos usuários configurados devem ter pelo menos 12 caracteres.")


# --- Inicialização ---
app = Flask(
    __name__,
    template_folder="python/templates",
    static_folder="python/static",
)

# Crie uma única instância do controlador para toda a aplicação
# Isso permite que ele gerencie e armazene em cache o ID da sessão
gate_controller = GateController(
    base_url=DEVICE_BASE_URL,
    username=DEVICE_USER,
    password=DEVICE_PASS,
    verify_tls=env_bool("DVR_VERIFY_TLS", DEVICE_SCHEME == "https"),
    cooldown_seconds=env_int("GATE_COOLDOWN_SECONDS", 10, 1, 300),
)

app.config['SECRET_KEY'] = SECRET_KEY
APP_ENV = os.getenv("APP_ENV", "development").strip().lower()
if APP_ENV not in {"development", "testing", "production"}:
    raise RuntimeError("APP_ENV deve ser development, testing ou production.")
app.config['SESSION_COOKIE_SECURE'] = env_bool(
    "SESSION_COOKIE_SECURE", APP_ENV == "production"
)
if APP_ENV == "production" and not app.config['SESSION_COOKIE_SECURE']:
    raise RuntimeError("SESSION_COOKIE_SECURE não pode ser desativado em produção.")
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['MAX_CONTENT_LENGTH'] = env_int("MAX_CONTENT_LENGTH", 65536, 1024, 1048576)
trusted_hosts = [host.strip() for host in os.getenv("TRUSTED_HOSTS", "").split(",") if host.strip()]
if APP_ENV == "production" and (not trusted_hosts or "*" in trusted_hosts):
    raise RuntimeError("TRUSTED_HOSTS deve listar hosts explícitos em produção.")
if trusted_hosts:
    app.config["TRUSTED_HOSTS"] = trusted_hosts

LOGIN_MAX_ATTEMPTS = env_int("LOGIN_MAX_ATTEMPTS", 5, 1, 20)
LOGIN_WINDOW_SECONDS = env_int("LOGIN_WINDOW_SECONDS", 300, 30, 3600)
_login_attempts = {}
_login_attempts_lock = Lock()


def login_attempt_is_limited(key):
    cutoff = time.monotonic() - LOGIN_WINDOW_SECONDS
    with _login_attempts_lock:
        attempts = [timestamp for timestamp in _login_attempts.get(key, []) if timestamp >= cutoff]
        _login_attempts[key] = attempts
        return len(attempts) >= LOGIN_MAX_ATTEMPTS


def record_login_attempt(key, succeeded):
    with _login_attempts_lock:
        if succeeded:
            _login_attempts.pop(key, None)
        else:
            _login_attempts.setdefault(key, []).append(time.monotonic())


@app.after_request
def add_security_headers(response):
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; script-src 'self'; style-src 'self'; "
        "img-src 'self' data:; object-src 'none'; base-uri 'self'; "
        "form-action 'self'; frame-ancestors 'none'",
    )
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if request.path.startswith("/api/") or request.path == "/login":
        response.headers.setdefault("Cache-Control", "no-store")
    return response

# --- Sistema de Autenticação ---

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'username' not in session:
            return redirect(url_for('login', next=request.url))
        return f(*args, **kwargs)
    return decorated_function


def csrf_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        supplied = request.headers.get('X-CSRF-Token', '') or request.form.get('csrf_token', '')
        expected = session.get('csrf_token', '')
        if not supplied or not expected or not hmac.compare_digest(supplied, expected):
            return Response("Falha de verificação CSRF.", status=403, mimetype='text/plain')
        return f(*args, **kwargs)
    return decorated_function

@app.route('/login', methods=['GET', 'POST'])
def login():
    if 'csrf_token' not in session:
        session['csrf_token'] = secrets.token_urlsafe(32)
    if request.method == 'POST':
        supplied_csrf = request.form.get('csrf_token', '')
        expected_csrf = session.get('csrf_token', '')
        if not supplied_csrf or not hmac.compare_digest(supplied_csrf, expected_csrf):
            return render_template('login.html', error="Requisição inválida.", csrf_token=expected_csrf), 403
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        if len(username) > 80 or len(password) > 256:
            return render_template('login.html', error="Credenciais inválidas", csrf_token=expected_csrf), 401
        login_key = f"{request.remote_addr or 'unknown'}:{username.casefold()}"
        if login_attempt_is_limited(login_key):
            return render_template(
                'login.html',
                error="Muitas tentativas. Aguarde antes de tentar novamente.",
                csrf_token=expected_csrf,
            ), 429
        expected_password = USERS.get(username, DUMMY_PASSWORD)
        password_valid = hmac.compare_digest(expected_password, password)
        if username in USERS and password_valid:
            record_login_attempt(login_key, succeeded=True)
            session.clear()
            session['username'] = username
            session['csrf_token'] = secrets.token_urlsafe(32)
            return redirect(url_for('control_panel'))
        else:
            record_login_attempt(login_key, succeeded=False)
            return render_template('login.html', error="Credenciais inválidas", csrf_token=expected_csrf)
    return render_template('login.html', csrf_token=session['csrf_token'])

@app.route('/logout', methods=['POST'])
@login_required
@csrf_required
def logout():
    session.clear()
    return redirect(url_for('login'))

# --- Rotas da Aplicação Web ---

@app.route('/')
@login_required
def control_panel():
    """
    Renderiza o painel de controle principal com os botões.
    """
    return render_template(
        'index.html',
        username=session['username'],
        csrf_token=session['csrf_token'],
    )

# --- Rotas da API (chamadas pelo JavaScript do frontend) ---

@app.route('/api/gate/vehicle/open', methods=['POST'])
@login_required
@csrf_required
def open_vehicle_gate_route():
    """
    Endpoint para abrir o portão de veículos.
    Utiliza o método do script original (acionando 2 saídas).
    """
    success, message = gate_controller.open_vehicle_gate()
    if success:
        return jsonify({"status": "success", "message": message}), 200
    else:
        # 503 Service Unavailable é um bom código para quando o serviço backend (o portão) falha.
        return jsonify({"status": "error", "message": message}), 503

@app.route('/api/gate/pedestrian/open', methods=['POST'])
@login_required
@csrf_required
def open_pedestrian_gate_route():
    """
    Endpoint para abrir o portão de pedestres.
    Aciona apenas 1 saída, conforme solicitado.
    """
    success, message = gate_controller.open_pedestrian_gate()
    if success:
        return jsonify({"status": "success", "message": message}), 200
    else:
        return jsonify({"status": "error", "message": message}), 503

if __name__ == '__main__':
    # Roda o servidor na rede local, acessível por outros dispositivos
    # Use 0.0.0.0 para ser acessível na rede, e não apenas no localhost
    # Desative o modo debug em produção
    app.run(host='0.0.0.0', port=5000, debug=False)
