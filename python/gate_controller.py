import time
import requests
import logging
from threading import Lock
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager

# Setup basic logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

class GateController:
    """
    Manages authentication and gate control for the device.
    Caches the session ID to avoid frequent re-authentication.
    """
    SESSION_DURATION_SECONDS = 10 * 60  # Cache session for 10 minutes

    def __init__(self, base_url, username, password, verify_tls=True, cooldown_seconds=10):
        self.username = username
        self.password = password
        self.base_url = base_url.rstrip("/")
        self.verify_tls = verify_tls
        self.cooldown_seconds = max(1, int(cooldown_seconds))
        self.rpc_url = f"{self.base_url}/RPC2"
        self._session_id = None
        self._session_expiry = 0
        self._operation_lock = Lock()
        self._last_operation_at = 0.0

    def _authenticate_selenium(self):
        """
        Performs authentication using Selenium headless browser to get a session ID.
        """
        logging.info("Starting Selenium authentication process...")
        session_id = None
        options = webdriver.ChromeOptions()
        options.add_argument('--headless')
        options.add_argument('--no-sandbox')
        options.add_argument('--disable-dev-shm-usage')
        options.add_argument('--window-size=1920,1080')
        
        try:
            with webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options) as driver:
                driver.get(self.base_url)
                wait = WebDriverWait(driver, 20)
                
                logging.info("Waiting for login form...")
                user_field = wait.until(EC.visibility_of_element_located((By.ID, "loginUsername-inputEl")))
                pass_field = wait.until(EC.visibility_of_element_located((By.ID, "loginPassword-inputEl")))
                login_button = wait.until(EC.element_to_be_clickable((By.ID, "loginButton")))
                
                logging.info("Filling credentials...")
                user_field.send_keys(self.username)
                pass_field.send_keys(self.password)
                
                logging.info("Performing login...")
                time.sleep(1) # Small delay can help with some web apps
                login_button.click()
                
                # Wait for a potential redirect or element on the next page
                wait.until(lambda d: d.get_cookie("WebClientSessionID") is not None)
                
                session_cookie = driver.get_cookie("WebClientSessionID")
                
                if session_cookie:
                    session_id = session_cookie['value']
                    logging.info("Authentication successful. New session obtained.")
                else:
                    logging.error("Failed to find 'WebClientSessionID' cookie after login.")
                    driver.save_screenshot("error_authentication.png")
        except Exception as e:
            logging.critical(f"A critical error occurred during Selenium authentication: {e}")
        
        return session_id

    def _get_session_id(self):
        """
        Returns a valid session ID, fetching a new one if expired or not present.
        """
        if self._session_id and time.time() < self._session_expiry:
            logging.info("Using cached session ID.")
            return self._session_id

        logging.info("Session ID is invalid or expired. Fetching a new one.")
        self._session_id = self._authenticate_selenium()
        if self._session_id:
            self._session_expiry = time.time() + self.SESSION_DURATION_SECONDS
            return self._session_id
        
        logging.error("Could not obtain a valid session ID.")
        return None

    def _send_pulse_command(self, num_outputs):
        """
        Sends an activate command followed by a deactivate command to the specified outputs.
        
        :param num_outputs: The number of outputs to control (e.g., 2 for vehicle, 1 for pedestrian).
        """
        if not self._operation_lock.acquire(blocking=False):
            return False, "Another gate operation is already in progress."

        remaining = self.cooldown_seconds - (time.monotonic() - self._last_operation_at)
        if remaining > 0:
            self._operation_lock.release()
            return False, "Wait before starting another gate operation."

        try:
            return self._send_pulse_command_locked(num_outputs)
        finally:
            self._last_operation_at = time.monotonic()
            self._operation_lock.release()

    def _send_pulse_command_locked(self, num_outputs):
        session_id = self._get_session_id()
        if not session_id:
            logging.error("Operation cancelled: No valid session ID.")
            return False, "Authentication Failed"

        headers = {
            "Content-Type": "application/json",
            "User-Agent": "Mozilla/5.0",
            "Origin": self.base_url,
            "Referer": self.base_url + "/",
            "X-Requested-With": "XMLHttpRequest"
        }

        # The payload table is a list of objects, one for each output
        table_payload = [{"Mode": 1}] * num_outputs
        
        activate_payload = {
            "method": "configManager.setConfig",
            "params": {"name": "ExAlarmOut", "table": table_payload},
            "id": 101,
            "session": session_id
        }

        deactivate_payload = {
            "method": "configManager.setConfig",
            "params": {"name": "ExAlarmOut", "table": [{"Mode": 0}] * num_outputs},
            "id": 102,
            "session": session_id
        }

        activation_attempted = False
        operation_error = None
        try:
            logging.info(f"Sending ACTIVATE command for {num_outputs} output(s)...")
            activation_attempted = True
            response_activate = requests.post(
                self.rpc_url,
                headers=headers,
                json=activate_payload,
                timeout=10,
                verify=self.verify_tls,
            )
            response_activate.raise_for_status()
            logging.info("Activate command accepted by the device.")

            time.sleep(2) # Pulse duration
        except requests.exceptions.RequestException as e:
            logging.error(f"Failed to communicate with the device: {e}")
            if e.response is not None and e.response.status_code in [401, 403]:
                 self._session_id = None # Force re-authentication on next request
            operation_error = "Communication error while activating the gate."
        finally:
            if activation_attempted:
                try:
                    logging.info(f"Sending DEACTIVATE command for {num_outputs} output(s)...")
                    response_deactivate = requests.post(
                        self.rpc_url,
                        headers=headers,
                        json=deactivate_payload,
                        timeout=10,
                        verify=self.verify_tls,
                    )
                    response_deactivate.raise_for_status()
                    logging.info("Deactivate command accepted by the device.")
                except requests.exceptions.RequestException as e:
                    logging.error("Failed to deactivate the gate output: %s", e)
                    if e.response is not None and e.response.status_code in [401, 403]:
                        self._session_id = None
                    operation_error = "Communication error while deactivating the gate."

        if operation_error:
            return False, operation_error
        return True, "Gate command sent successfully."

    def open_vehicle_gate(self):
        """Opens the vehicle gate, which controls 2 outputs."""
        logging.info("Received request to open VEHICLE gate.")
        return self._send_pulse_command(num_outputs=2)

    def open_pedestrian_gate(self):
        """Opens the pedestrian gate, which controls 1 output."""
        logging.info("Received request to open PEDESTRIAN gate.")
        return self._send_pulse_command(num_outputs=1)
