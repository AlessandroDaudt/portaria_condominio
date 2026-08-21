"""Capture one current image per configured camera on a fixed schedule."""

import logging
import os
import time
from pathlib import Path
from threading import Event

import requests
from requests.auth import HTTPDigestAuth

from proxy import (
    DVR_BASE_URL,
    DVR_PASS,
    DVR_USER,
    DVR_VERIFY_TLS,
    Camera,
    app,
    db,
    env_int,
)


SHARE_DIR = Path(os.getenv("SHARE_DIR", "share")).resolve()
CAPTURE_INTERVAL_SECONDS = env_int(
    "CAMERA_SNAPSHOT_INTERVAL_SECONDS", 3600, 60, 86400
)
STOP_EVENT = Event()


def snapshot_path(output_dir, channel):
    return Path(output_dir) / f"camera_{int(channel)}.jpg"


def fetch_and_store_camera_snapshot(channel, output_dir=SHARE_DIR, request_get=None):
    """Fetch a snapshot and atomically replace the camera's shared image."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    destination = snapshot_path(output_dir, channel)
    temporary = destination.with_name(
        f".{destination.name}.{os.getpid()}.tmp"
    )
    request_get = request_get or requests.get
    url = f"{DVR_BASE_URL}/cgi-bin/snapshot.cgi?channel={int(channel)}"

    try:
        response = request_get(
            url,
            auth=HTTPDigestAuth(DVR_USER, DVR_PASS),
            timeout=10,
            verify=DVR_VERIFY_TLS,
        )
        response.raise_for_status()
        if not response.content:
            raise RuntimeError("The camera returned an empty snapshot.")
        temporary.write_bytes(response.content)
        os.replace(temporary, destination)
        return destination
    finally:
        if temporary.exists():
            temporary.unlink()


def capture_snapshots_once(output_dir=SHARE_DIR):
    """Capture all cameras currently configured in the database."""
    captured = 0
    failed = 0
    with app.app_context():
        cameras = Camera.query.order_by(Camera.channel_number.asc()).all()
        for camera in cameras:
            try:
                fetch_and_store_camera_snapshot(camera.channel_number, output_dir)
                captured += 1
                logging.info("Snapshot da câmera %s atualizado.", camera.channel_number)
            except Exception:
                failed += 1
                logging.exception(
                    "Falha ao atualizar snapshot da câmera %s.",
                    camera.channel_number,
                )
        db.session.remove()
    return captured, failed


def run_forever():
    logging.info(
        "Serviço de snapshots iniciado: intervalo=%ss diretório=%s",
        CAPTURE_INTERVAL_SECONDS,
        SHARE_DIR,
    )
    while not STOP_EVENT.is_set():
        started_at = time.monotonic()
        capture_snapshots_once()
        elapsed = time.monotonic() - started_at
        STOP_EVENT.wait(max(0, CAPTURE_INTERVAL_SECONDS - elapsed))


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    run_forever()
