"""Файлы рядом с программой: cameras.csv, settings.json, резервные копии."""
import csv
import io
import json
import os
from datetime import datetime
from typing import List, Tuple

from . import config
from .models import Camera, ValidationError, parse_float, validate


# ---------------------------------------------------------------- CSV: запись

def _fmt_float(value, max_digits: int, fixed: bool) -> str:
    if value is None:
        return ""
    s = f"{value:.{max_digits}f}"
    if not fixed:
        s = s.rstrip("0").rstrip(".")
    return s.replace(".", config.CSV_DECIMAL)


def camera_to_row(cam: Camera) -> dict:
    return {
        "id": str(cam.id),
        "name": cam.name,
        "model": cam.model,
        "lat": _fmt_float(cam.lat, 6, fixed=True),
        "lon": _fmt_float(cam.lon, 6, fixed=True),
        "radius_m": str(int(cam.radius_m)),
        "height_m": _fmt_float(cam.height_m, 2, fixed=False),
        "power": cam.power,
        "status": cam.status,
        "install_date": cam.install_date,
        "note": cam.note,
    }


def cameras_to_csv_text(cameras: List[Camera]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=config.FIELDS, delimiter=config.CSV_DELIMITER,
                            lineterminator=config.CSV_LINE_END, quoting=csv.QUOTE_MINIMAL)
    writer.writeheader()
    for cam in cameras:
        writer.writerow(camera_to_row(cam))
    return buf.getvalue()


def save_cameras(path: str, cameras: List[Camera]) -> None:
    """Атомарная запись: сначала во временный файл, затем замена.

    Если файл открыт в Excel, Windows не даст его заменить — будет PermissionError,
    данные в памяти при этом не теряются.
    """
    text = cameras_to_csv_text(cameras)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding=config.CSV_ENCODING, newline="") as f:
        f.write(text)
    try:
        os.replace(tmp, path)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def ensure_csv(path: str) -> None:
    """Если файла нет — создать пустой с заголовком."""
    if not os.path.exists(path):
        save_cameras(path, [])


# ---------------------------------------------------------------- CSV: чтение

def _detect_delimiter(header_line: str) -> str:
    for d in (config.CSV_DELIMITER, ";", ",", "\t"):
        if d in header_line:
            return d
    return config.CSV_DELIMITER


def load_cameras(path: str) -> Tuple[List[Camera], List[str]]:
    """Читает CSV. Возвращает (камеры, список ошибок по строкам).

    Принимает файлы с BOM и без, с ';' / ',' / табуляцией, с десятичной запятой и точкой.
    Колонки сопоставляются по заголовку, их порядок не важен. Отсутствующие или
    повторяющиеся id перенумеровываются.
    """
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        text = f.read()
    lines = text.splitlines()
    if not lines or not lines[0].strip():
        return [], []
    delimiter = _detect_delimiter(lines[0])
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    if reader.fieldnames:
        reader.fieldnames = [(h or "").strip().lower() for h in reader.fieldnames]
    missing = [f for f in ("name", "lat", "lon") if f not in (reader.fieldnames or [])]
    if missing:
        return [], [f"В заголовке нет обязательных колонок: {', '.join(missing)}"]

    cameras: List[Camera] = []
    errors: List[str] = []
    used_ids = set()
    pending_without_id = []

    for line_no, row in enumerate(reader, start=2):
        get = lambda k: (row.get(k) or "").strip()  # noqa: E731
        if not any(get(k) for k in config.FIELDS):
            continue  # пустая строка
        try:
            lat = parse_float(get("lat"))
            lon = parse_float(get("lon"))
            if lat is None or lon is None:
                raise ValidationError("нет координат")
            radius = parse_float(get("radius_m"))
            status = get("status") or config.STATUS_PLANNED
            # регистр статуса не важен
            for s in config.STATUSES:
                if s.lower() == status.lower():
                    status = s
            cam = Camera(
                id=0,
                name=get("name"),
                model=get("model"),
                lat=lat,
                lon=lon,
                radius_m=int(round(radius)) if radius is not None else config.DEFAULT_RADIUS_M,
                height_m=parse_float(get("height_m")),
                power=get("power"),
                status=status,
                install_date=get("install_date"),
                note=get("note"),
            )
            cam = validate(cam)
        except (ValueError, ValidationError) as e:
            errors.append(f"Строка {line_no}: {e}")
            continue

        raw_id = get("id")
        try:
            cid = int(parse_float(raw_id)) if raw_id else None
        except ValueError:
            cid = None
        if cid is not None and cid > 0 and cid not in used_ids:
            cam.id = cid
            used_ids.add(cid)
        else:
            pending_without_id.append(cam)
        cameras.append(cam)

    next_id = max(used_ids, default=0) + 1
    for cam in pending_without_id:
        cam.id = next_id
        next_id += 1
    return cameras, errors


# ---------------------------------------------------------------- Резервные копии

def make_backup(cameras: List[Camera], backup_dir: str = None) -> str:
    backup_dir = backup_dir or config.BACKUP_DIR
    os.makedirs(backup_dir, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    path = os.path.join(backup_dir, f"cameras_backup_{stamp}.csv")
    n = 2
    while os.path.exists(path):
        path = os.path.join(backup_dir, f"cameras_backup_{stamp}_{n}.csv")
        n += 1
    save_cameras(path, cameras)
    return path


# ---------------------------------------------------------------- settings.json

def load_settings(path: str = None) -> dict:
    path = path or config.SETTINGS_PATH
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(data: dict, path: str = None) -> None:
    path = path or config.SETTINGS_PATH
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
