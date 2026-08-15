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

# --- FUNÇÃO DE AUTENTICAÇÃO COM SELENIUM ---

def autenticar_com_selenium(base_url, usuario, senha):
    """
    Realiza a autenticação usando um navegador Selenium em modo headless (invisível).
    """
    session_id = None
    options = webdriver.ChromeOptions()

    # --- MODO HEADLESS ATIVADO AQUI ---
    # A linha abaixo instrui o Selenium a rodar o Chrome sem abrir uma janela.
    options.add_argument('--headless')

    # Opções adicionais para estabilidade em modo headless
    options.add_argument('--no-sandbox')
    options.add_argument('--disable-dev-shm-usage')
    options.add_argument('--window-size=1920,1080') # Define um tamanho de janela para evitar problemas de layout
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option('useAutomationExtension', False)

    driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)
    driver.set_page_load_timeout(20)

    try:
        login_url = f"{base_url.rstrip('/')}/"
        print(f"Abrindo a página de login em modo headless (invisível): {login_url}")
        driver.get(login_url)

        username_locator = (By.XPATH, "//input[@type='text' or @type='email']")
        password_locator = (By.XPATH, "//input[@type='password']")
        login_button_locator = (By.XPATH, "//button[@type='submit' or contains(., 'Login') or contains(., 'Entrar')]")

        print("Aguardando os campos de login...")
        wait = WebDriverWait(driver, 15)

        user_field = wait.until(EC.visibility_of_element_located(username_locator))
        pass_field = wait.until(EC.visibility_of_element_located(password_locator))
        login_button = wait.until(EC.element_to_be_clickable(login_button_locator))

        print("Campos encontrados! Preenchendo as credenciais...")
        user_field.send_keys(usuario)
        pass_field.send_keys(senha)

        print("Clicando no botão de login...")
        login_button.click()

        print("Aguardando a confirmação do login...")
        time.sleep(5)

        print("Tentando extrair o session ID dos cookies...")
        session_cookie = driver.get_cookie("DSSDI")

        if session_cookie:
            session_id = session_cookie['value']
            print("\n>>> AUTENTICAÇÃO BEM-SUCEDIDA; sessão obtida. <<<")
        else:
            print("\nERRO: Não foi possível encontrar o cookie de sessão 'DSSDI' após o login.")
            driver.save_screenshot("tela_pos_login_headless.png")
            print("Um print da tela foi salvo como 'tela_pos_login_headless.png' para depuração.")

    except Exception as e:
        print(f"\nOcorreu um erro durante a automação com Selenium: {e}")
        driver.save_screenshot("erro_selenium_headless.png")
        print("Um print da tela no momento do erro foi salvo como 'erro_selenium_headless.png'.")
    finally:
        print("Fechando o navegador em segundo plano.")
        driver.quit()

    return session_id


# --- Função para abrir o portão (sem alterações) ---

def abrir_portao(session_id):
    if not session_id:
        print("\nNão foi possível abrir o portão. Sessão inválida.")
        return

    url = f"{DEVICE_URL}/RPC2"
    payload = {
        "method": "accessControl.openDoor",
        "params": {"channel": 0, "combo": {"seq": 0}},
        "id": 3,
        "session": session_id
    }
    headers = {'Content-Type': 'application/json; charset=UTF-8'}

    try:
        print("\nEnviando comando para abrir o portão...")
        response = requests.post(url, data=json.dumps(payload), headers=headers, timeout=10)
        response.raise_for_status()
        print("Comando para abrir o portão enviado com sucesso!")
    except requests.exceptions.RequestException as e:
        print(f"Erro ao enviar comando para abrir o portão: {e}")


# --- Execução Principal ---

if __name__ == "__main__":
    session_id = autenticar_com_selenium(DEVICE_URL, USUARIO, SENHA)

    if session_id:
        abrir_portao(session_id)
