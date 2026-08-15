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

# --- Configurações ---
DEVICE_URL = DEVICE_BASE_URL
USUARIO = USERNAME
SENHA = PASSWORD

# --- Localizadores que você descobriu (estão corretos) ---
user_locator = (By.ID, "loginUsername-inputEl")
pass_locator = (By.ID, "loginPassword-inputEl")
button_locator = (By.ID, "loginButton")
# -------------------------------------------------------------

def autenticar_e_abrir_portao(base_url, user, pwd):
    """
    Função final que autentica via Selenium e aciona o portão.
    """
    session_id = None
    options = webdriver.ChromeOptions()
    options.add_argument('--headless')
    options.add_argument('--no-sandbox')
    options.add_argument('--disable-dev-shm-usage')
    options.add_argument('--window-size=1920,1080')

    driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)

    try:
        login_url = f"{base_url.rstrip('/')}/"
        print(f"Iniciando autenticação invisível em {login_url}...")
        driver.get(login_url)
        wait = WebDriverWait(driver, 20)

        print("Aguardando formulário de login...")
        user_field = wait.until(EC.visibility_of_element_located(user_locator))
        pass_field = wait.until(EC.visibility_of_element_located(pass_locator))
        login_button = wait.until(EC.element_to_be_clickable(button_locator))

        print("Formulário encontrado. Preenchendo credenciais...")
        user_field.send_keys(user)
        pass_field.send_keys(pwd)

        print("Realizando login...")
        time.sleep(1)
        login_button.click()

        print("Aguardando a página carregar após o login...")
        time.sleep(5)

        # --- CORREÇÃO FINAL APLICADA AQUI ---
        # Trocando o nome do cookie para 'WebClientSessionID' que você descobriu.
        print("Procurando pelo cookie de sessão 'WebClientSessionID'...")
        session_cookie = driver.get_cookie("WebClientSessionID")

        if session_cookie:
            session_id = session_cookie['value']
            print("\n>>> AUTENTICAÇÃO BEM-SUCEDIDA; sessão obtida. <<<")

            # Chama a função para abrir o portão
            abrir_portao(session_id)
        else:
            print("\nERRO INESPERADO: O cookie 'WebClientSessionID' não foi encontrado após o login.")
            driver.save_screenshot("erro_cookie_final.png")
            print("Um print da tela foi salvo como 'erro_cookie_final.png'.")

    except Exception as e:
        print(f"\nOcorreu um erro crítico no script: {e}")
        driver.save_screenshot("erro_critico_selenium.png")
    finally:
        print("Processo finalizado. Fechando o navegador em segundo plano.")
        driver.quit()

def abrir_portao(session_id):
    """
    Usa o session ID obtido para enviar o comando de abertura do portão.
    """
    url = f"{DEVICE_URL}/RPC2"
    payload = {"method": "accessControl.openDoor", "params": {"channel": 0, "combo": {"seq": 0}}, "id": 99, "session": session_id}
    headers = {'Content-Type': 'application/json; charset=UTF-8'}

    try:
        print("\nEnviando comando para abrir o portão...")
        response = requests.post(url, data=json.dumps(payload), headers=headers, timeout=10)
        response.raise_for_status()
        print("Comando para abrir o portão enviado com sucesso!")
    except Exception as e:
        print(f"ERRO ao enviar o comando para o portão: {e}")

if __name__ == "__main__":
    autenticar_e_abrir_portao(DEVICE_URL, USUARIO, SENHA)
