"""Analyze newly replaced camera snapshots with a local ONNX vehicle detector."""

import hashlib
import json
import logging
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import requests

from proxy import VisionAlert, app, db, env_bool, env_int


SHARE_DIR = Path(os.getenv("SHARE_DIR", "share")).resolve()
ALERTS_DIR = SHARE_DIR / "alerts"
MODEL_PATH = Path(os.getenv("VISION_MODEL_PATH", "/var/lib/portaria/models/ssd_mobilenet_v1_12.onnx"))
MODEL_URL = os.getenv(
    "VISION_MODEL_URL",
    "https://huggingface.co/onnxmodelzoo/ssd_mobilenet_v1_12/resolve/main/"
    "ssd_mobilenet_v1_12.onnx?download=true",
)
MODEL_SHA256 = os.getenv(
    "VISION_MODEL_SHA256",
    "b8fba5e404077d4048d27fcd1667e85e27e192eb9bf51e696c46a3acd7d21058",
).strip().lower()
VISION_ENABLED = env_bool("VISION_ENABLED", True)
VISION_POLL_SECONDS = env_int("VISION_POLL_SECONDS", 5, 1, 300)
VISION_ALERT_COOLDOWN_SECONDS = env_int(
    "VISION_ALERT_COOLDOWN_SECONDS", 3600, 60, 604800
)
VEHICLE_CONFIDENCE = float(os.getenv("VISION_CONFIDENCE", "0.45"))
if not 0.05 <= VEHICLE_CONFIDENCE <= 0.99:
    raise RuntimeError("VISION_CONFIDENCE deve estar entre 0.05 e 0.99.")

VEHICLE_LABELS = {
    3: "car",
    4: "motorcycle",
    6: "bus",
    8: "truck",
}
CAMERA_IMAGE_RE = re.compile(r"^camera_(\d+)\.jpg$")
ALERT_TYPE = "vehicle_in_street"


@dataclass(frozen=True)
class Detection:
    label: str
    confidence: float
    bounding_box: tuple[float, float, float, float]


def _as_list(value):
    return value.tolist() if hasattr(value, "tolist") else value


def _first_batch(value):
    value = _as_list(value)
    if isinstance(value, list) and value and isinstance(value[0], (list, tuple)):
        return value[0]
    return value


def _first_scalar(value):
    value = _as_list(value)
    while isinstance(value, (list, tuple)):
        value = value[0]
    return value


def point_in_polygon(x, y, polygon):
    """Return whether a normalized point is inside a polygon."""
    if not polygon:
        return True
    inside = False
    previous_x, previous_y = polygon[-1]
    for current_x, current_y in polygon:
        intersects = ((current_y > y) != (previous_y > y)) and (
            x < (previous_x - current_x) * (y - current_y) /
            (previous_y - current_y or 1e-12) + current_x
        )
        if intersects:
            inside = not inside
        previous_x, previous_y = current_x, current_y
    return inside


def parse_zones(raw=None):
    """Parse VISION_ZONES_JSON as {"channel": [[x, y], ...]} normalized points."""
    raw = os.getenv("VISION_ZONES_JSON", "{}") if raw is None else raw
    if not raw.strip():
        return {}
    try:
        configured = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError("VISION_ZONES_JSON deve ser um JSON v\u00e1lido.") from exc
    if not isinstance(configured, dict):
        raise RuntimeError("VISION_ZONES_JSON deve ser um objeto por canal.")

    zones = {}
    for channel, points in configured.items():
        try:
            channel_number = int(channel)
        except (TypeError, ValueError) as exc:
            raise RuntimeError("O canal da zona deve ser um n\u00famero inteiro.") from exc
        if not isinstance(points, list) or len(points) < 3:
            raise RuntimeError(f"A zona da c\u00e2mera {channel_number} precisa de 3 pontos.")
        normalized_points = []
        for point in points:
            if (
                not isinstance(point, list)
                or len(point) != 2
                or not all(isinstance(value, (int, float)) for value in point)
                or not all(0 <= value <= 1 for value in point)
            ):
                raise RuntimeError(
                    f"A zona da c\u00e2mera {channel_number} deve usar pontos [x, y] entre 0 e 1."
                )
            normalized_points.append((float(point[0]), float(point[1])))
        zones[channel_number] = normalized_points
    return zones


def extract_detections(outputs, image_shape, zone=None):
    """Extract vehicle classes from SSD-MobileNet ONNX outputs."""
    if len(outputs) < 4:
        raise RuntimeError("O modelo ONNX retornou menos de quatro sa\u00eddas.")
    image_height, image_width = image_shape[:2]
    image_width = max(float(image_width), 1.0)
    image_height = max(float(image_height), 1.0)
    boxes = _first_batch(outputs[1])
    scores = _first_batch(outputs[2])
    classes = _first_batch(outputs[3])
    number = int(float(_first_scalar(outputs[0])))
    detections = []

    for index in range(min(number, len(boxes), len(scores), len(classes))):
        confidence = float(scores[index])
        label = VEHICLE_LABELS.get(int(float(classes[index])))
        if label is None or confidence < VEHICLE_CONFIDENCE:
            continue
        top, left, bottom, right = (float(value) for value in boxes[index])
        bounding_box = (
            left * image_width,
            top * image_height,
            right * image_width,
            bottom * image_height,
        )
        x1, y1, x2, y2 = bounding_box
        bottom_center = ((x1 + x2) / 2 / image_width, y2 / image_height)
        if point_in_polygon(*bottom_center, zone):
            detections.append(Detection(label, confidence, bounding_box))
    return detections


def discover_camera_images(directory=SHARE_DIR):
    """Return (channel, path) pairs for the current camera images."""
    images = []
    for path in Path(directory).glob("camera_*.jpg"):
        match = CAMERA_IMAGE_RE.fullmatch(path.name)
        if match:
            images.append((int(match.group(1)), path))
    return sorted(images, key=lambda item: item[0])


def ensure_model_file():
    """Download and checksum the small ONNX model on first use."""
    if MODEL_PATH.exists() and MODEL_PATH.stat().st_size > 1_000_000:
        return MODEL_PATH
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = MODEL_PATH.with_name(f".{MODEL_PATH.name}.{os.getpid()}.tmp")
    digest = hashlib.sha256()
    try:
        logging.info("Baixando modelo local de ve\u00edculos para %s", MODEL_PATH)
        with requests.get(MODEL_URL, stream=True, timeout=(15, 180)) as response:
            response.raise_for_status()
            with temporary.open("wb") as output:
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        output.write(chunk)
                        digest.update(chunk)
        if MODEL_SHA256 and digest.hexdigest().lower() != MODEL_SHA256:
            raise RuntimeError("Checksum SHA-256 do modelo ONNX n\u00e3o confere.")
        os.replace(temporary, MODEL_PATH)
    finally:
        if temporary.exists():
            temporary.unlink()
    return MODEL_PATH


class OnnxVehicleDetector:
    def __init__(self, model_path=None, session=None):
        if session is None:
            import onnxruntime as ort

            session = ort.InferenceSession(
                str(model_path or ensure_model_file()),
                providers=["CPUExecutionProvider"],
            )
        self.session = session
        self.input_name = session.get_inputs()[0].name

    def analyze(self, image_path, zone=None):
        import cv2
        import numpy as np

        image = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
        if image is None:
            raise RuntimeError(f"N\u00e3o foi poss\u00edvel ler {image_path}.")
        rgb_image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        input_data = np.expand_dims(rgb_image.astype(np.uint8), axis=0)
        outputs = self.session.run(None, {self.input_name: input_data})
        return extract_detections(outputs, image.shape[:2], zone), image


def save_annotated_image(image, detections, destination):
    """Draw detections and atomically replace the alert image."""
    import cv2

    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.name}.{os.getpid()}.tmp.jpg")
    try:
        annotated = image.copy()
        for detection in detections:
            x1, y1, x2, y2 = (int(value) for value in detection.bounding_box)
            cv2.rectangle(annotated, (x1, y1), (x2, y2), (0, 0, 255), 3)
            cv2.putText(
                annotated,
                f"{detection.label} {detection.confidence:.0%}",
                (x1, max(25, y1 - 8)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.8,
                (0, 0, 255),
                2,
                cv2.LINE_AA,
            )
        if not cv2.imwrite(str(temporary), annotated):
            raise RuntimeError("N\u00e3o foi poss\u00edvel salvar a imagem anotada.")
        os.replace(temporary, destination)
    finally:
        if temporary.exists():
            temporary.unlink()


def record_vehicle_alert(channel, detections, image_filename):
    """Create or update one open alert per camera and vehicle rule."""
    now = datetime.utcnow()
    confidence = max(detection.confidence for detection in detections)
    dominant_label = max(detections, key=lambda detection: detection.confidence).label
    with app.app_context():
        alert = (
            VisionAlert.query
            .filter_by(camera_channel=channel, alert_type=ALERT_TYPE, status="open")
            .order_by(VisionAlert.last_seen_at.desc())
            .first()
        )
        if alert:
            alert.object_label = dominant_label
            alert.confidence = confidence
            alert.detection_count = len(detections)
            alert.image_filename = image_filename
            alert.last_seen_at = now
            db.session.commit()
            return alert, False

        previous = (
            VisionAlert.query
            .filter_by(camera_channel=channel, alert_type=ALERT_TYPE)
            .order_by(VisionAlert.last_seen_at.desc())
            .first()
        )
        if previous and (now - previous.last_seen_at).total_seconds() < VISION_ALERT_COOLDOWN_SECONDS:
            return previous, False

        alert = VisionAlert(
            camera_channel=channel,
            alert_type=ALERT_TYPE,
            object_label=dominant_label,
            confidence=confidence,
            detection_count=len(detections),
            image_filename=image_filename,
            detected_at=now,
            last_seen_at=now,
            status="open",
        )
        db.session.add(alert)
        db.session.commit()
        return alert, True


def process_camera_image(channel, image_path, detector, zones):
    zone = zones.get(channel)
    detections, image = detector.analyze(image_path, zone)
    if not detections:
        return None

    filename = f"camera_{channel}_vehicle_in_street.jpg"
    save_annotated_image(image, detections, ALERTS_DIR / filename)
    alert, created = record_vehicle_alert(channel, detections, filename)
    logging.info(
        "Ve\u00edculo detectado na c\u00e2mera %s: quantidade=%s confian\u00e7a=%.2f alerta_novo=%s id=%s",
        channel,
        len(detections),
        max(detection.confidence for detection in detections),
        created,
        alert.id,
    )
    return alert


def run_forever():
    if not VISION_ENABLED:
        logging.info("Vision worker desativado por VISION_ENABLED=false.")
        return

    zones = parse_zones()
    if not zones:
        logging.warning(
            "Nenhuma zona foi configurada; ve\u00edculos em qualquer parte da imagem gerar\u00e3o alerta."
        )
    detector = OnnxVehicleDetector()
    seen_markers = {}
    logging.info(
        "Vision worker iniciado: pasta=%s polling=%ss zonas=%s modelo=%s",
        SHARE_DIR,
        VISION_POLL_SECONDS,
        sorted(zones),
        MODEL_PATH,
    )

    while True:
        for channel, image_path in discover_camera_images():
            try:
                marker = (image_path.stat().st_mtime_ns, image_path.stat().st_size)
            except FileNotFoundError:
                continue
            if seen_markers.get(image_path) == marker:
                continue
            try:
                process_camera_image(channel, image_path, detector, zones)
            except Exception:
                logging.exception("Falha ao analisar a imagem da c\u00e2mera %s.", channel)
                continue
            seen_markers[image_path] = marker
        time.sleep(VISION_POLL_SECONDS)


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    run_forever()
