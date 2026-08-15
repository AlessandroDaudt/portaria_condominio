import time
import json
import requests
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager
from config import DEVICE_BASE_URL, PASSWORD, USERNAME

# --- Configurações Globais ---
DEVICE_URL = DEVICE_BASE_URL
USUARIO = USERNAME
SENHA = PASSWORD

def autenticar_via_selenium(base_url, user, pwd):
    """
    Realiza a autenticação com Selenium em modo invisível e retorna o ID da sessão.
    """
    print("Iniciando processo de autenticação...")
    session_id = None
    options = webdriver.ChromeOptions()
    options.add_argument('--headless')
    options.add_argument('--no-sandbox')
    options.add_argument('--disable-dev-shm-usage')
    options.add_argument('--window-size=1920,1080')

    driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)

    try:
        login_url = f"{base_url.rstrip('/')}/"
        driver.get(login_url)
        wait = WebDriverWait(driver, 20)

        # Localizadores que você descobriu
        user_locator = (By.ID, "loginUsername-inputEl")
        pass_locator = (By.ID, "loginPassword-inputEl")
        button_locator = (By.ID, "loginButton")

        print("Aguardando formulário de login...")
        user_field = wait.until(EC.visibility_of_element_located(user_locator))
        pass_field = wait.until(EC.visibility_of_element_located(pass_locator))
        login_button = wait.until(EC.element_to_be_clickable(button_locator))

        print("Preenchendo credenciais...")
        user_field.send_keys(user)
        pass_field.send_keys(pwd)

        print("Realizando login...")
        time.sleep(1)
        login_button.click()
        time.sleep(5)

        # Nome do cookie correto que você descobriu
        session_cookie = driver.get_cookie("WebClientSessionID")

        if session_cookie:
            session_id = session_cookie['value']
            print(">>> Autenticação bem-sucedida; sessão obtida. <<<")
        else:
            print("ERRO: O cookie 'WebClientSessionID' não foi encontrado após o login.")
            driver.save_screenshot("erro_autenticacao.png")

    except Exception as e:
        print(f"Ocorreu um erro crítico durante a autenticação: {e}")
        driver.save_screenshot("erro_critico_selenium.png")
    finally:
        driver.quit()
        return session_id

def controlar_portao(session_id):
    """
    Usa o session ID para enviar os comandos corretos de abrir e fechar o portão.
    (Baseado no seu código que funcionou)
    """
    if not session_id:
        print("\nOperação cancelada: Não foi possível obter um ID de sessão válido.")
        return

    url = f"{DEVICE_URL}/RPC2"
    # Headers que você usou e que funcionaram
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0",
        "Origin": DEVICE_URL,
        "Referer": f"{DEVICE_URL}/",
        "X-Requested-With": "XMLHttpRequest"
    }

    # Payload para ATIVAR a saída (abrir)
    ativar_payload = {
        "method": "configManager.setConfig",
        "params": {
            "name": "ExAlarmOut",
            "table": [{"Mode": 1}, {"Mode": 1}] # Apenas as saídas que você quer ativar
        },
        "id": 101, # ID pode ser qualquer número
        "session": session_id
    }

    # Payload para DESATIVAR a saída (fechar)
    desativar_payload = {
        "method": "configManager.setConfig",
        "params": {
            "name": "ExAlarmOut",
            "table": [{"Mode": 0}, {"Mode": 0}]
        },
        "id": 102,
        "session": session_id
    }

    activation_attempted = False
    try:
        print("\n⏩ Enviando comando para ABRIR o portão...")
        activation_attempted = True
        response_abrir = requests.post(url, headers=headers, json=ativar_payload, timeout=10)
        response_abrir.raise_for_status()
        print("Comando de abertura aceito pelo dispositivo.")

        # Espera 2 segundos antes de fechar
        time.sleep(2)

    except requests.exceptions.RequestException as e:
        print(f"ERRO ao se comunicar com o dispositivo: {e}")
    finally:
        if activation_attempted:
            try:
                print("\n⏹️ Enviando comando para FECHAR o portão...")
                response_fechar = requests.post(
                    url, headers=headers, json=desativar_payload, timeout=10
                )
                response_fechar.raise_for_status()
                print("Comando de fechamento aceito pelo dispositivo.")
            except requests.exceptions.RequestException as e:
                print(f"ERRO CRÍTICO ao desligar a saída: {e}")


# --- Execução Principal ---
if __name__ == "__main__":
    # Passo 1: Obter o ID da sessão automaticamente
    id_de_sessao = autenticar_via_selenium(DEVICE_URL, USUARIO, SENHA)

    # Passo 2: Usar o ID da sessão para controlar o portão
    controlar_portao(id_de_sessao)
