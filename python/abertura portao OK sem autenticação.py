import requests
import time
from config import DEVICE_BASE_URL, SESSION_ID

# Sessões são segredos efêmeros; carregue apenas do .env local.
session_id = SESSION_ID
if not session_id:
    raise RuntimeError("Defina DVR_SESSION_ID no .env apenas para este diagnóstico manual.")

url = f"{DEVICE_BASE_URL}/RPC2"
headers = {
    "Content-Type": "application/json",
    "User-Agent": "Mozilla/5.0",
    "Origin": DEVICE_BASE_URL,
    "Referer": f"{DEVICE_BASE_URL}/",
    "X-Requested-With": "XMLHttpRequest"
}

# Ativar saída 1 e 2
ativar_payload = {
    "method": "configManager.setConfig",
    "params": {
        "name": "ExAlarmOut",
        "table": [
            {"Mode": 1},
            {"Mode": 1},
            {"Mode": 0},
            {"Mode": 0},
            {"Mode": 0},
            {"Mode": 0}
        ],
        "options": []
    },
    "id": 101,
    "session": session_id
}

# Desativar todas as saídas
desativar_payload = {
    "method": "configManager.setConfig",
    "params": {
        "name": "ExAlarmOut",
        "table": [
            {"Mode": 0},
            {"Mode": 0},
            {"Mode": 0},
            {"Mode": 0},
            {"Mode": 0},
            {"Mode": 0}
        ],
        "options": []
    },
    "id": 102,
    "session": session_id
}

# Executar
print("⏩ Abrindo portão...")
res1 = requests.post(url, headers=headers, json=ativar_payload)
print("Resposta:", res1.text)

time.sleep(2)

print("⏹️ Fechando portão...")
res2 = requests.post(url, headers=headers, json=desativar_payload)
print("Resposta:", res2.text)
