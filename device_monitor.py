"""Dedicated safety monitor for the Intelbras outputs.

The web process must remain stateless. This process owns the periodic safety
check that turns unexpected alarm outputs off.
"""

import logging

from proxy import check_and_reset_gates_loop


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.info("Starting Intelbras gate safety monitor")
    check_and_reset_gates_loop()
