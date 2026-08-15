"""Configuração compartilhada pelos protótipos legados.

Os valores operacionais são carregados exclusivamente do .env na raiz.
"""

import os
from pathlib import Path

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")


def required_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Variável de ambiente obrigatória ausente: {name}")
    if value.casefold().startswith("replace-with-"):
        raise RuntimeError(f"Substitua o valor de exemplo da variável {name}.")
    return value


DVR_SCHEME = os.getenv("DVR_SCHEME", "http").strip().lower()
if DVR_SCHEME not in {"http", "https"}:
    raise RuntimeError("DVR_SCHEME deve ser 'http' ou 'https'.")

DVR_IP = required_env("DVR_IP")
DVR_PORT = int(required_env("DVR_PORT"))
USERNAME = required_env("DVR_USER")
PASSWORD = required_env("DVR_PASS")

DEVICE_ADDRESS = f"{DVR_IP}:{DVR_PORT}"
DEVICE_BASE_URL = f"{DVR_SCHEME}://{DEVICE_ADDRESS}"
LOGIN_URL = f"{DEVICE_BASE_URL}/"
RPC_URL = f"{DEVICE_BASE_URL}/RPC2"

# Somente o protótipo manual sem autenticação utiliza este valor.
SESSION_ID = os.getenv("DVR_SESSION_ID", "").strip()
