"""Константы приложения. Всё, что может понадобиться поменять, — здесь."""
import os
import sys

APP_NAME = "Карта камер"
APP_VERSION = "1.0"


def app_dir() -> str:
    """Папка рядом с исполняемым файлом (а не текущая рабочая директория).

    В собранном PyInstaller .exe это папка самого .exe; при запуске из исходников —
    папка с main.py.
    """
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


APP_DIR = app_dir()
CSV_PATH = os.path.join(APP_DIR, "cameras.csv")
SETTINGS_PATH = os.path.join(APP_DIR, "settings.json")
BACKUP_DIR = os.path.join(APP_DIR, "backup")

# --- Формат CSV (раздел 5 ТЗ). Меняется только здесь. ---
CSV_ENCODING = "utf-8-sig"      # UTF-8 с BOM — чтобы Excel читал кириллицу
CSV_DELIMITER = ";"             # Excel в русской локали ждёт точку с запятой
CSV_DECIMAL = ","               # десятичный разделитель в числах
CSV_LINE_END = "\r\n"           # CRLF

FIELDS = [
    "id", "name", "model", "lat", "lon", "radius_m",
    "height_m", "power", "status", "install_date", "note",
]

# --- Справочники ---
STATUS_PLANNED = "Планируется"
STATUS_INSTALLED = "Установлена"
STATUS_BROKEN = "Неисправна"
STATUS_REMOVED = "Демонтирована"
STATUSES = [STATUS_PLANNED, STATUS_INSTALLED, STATUS_BROKEN, STATUS_REMOVED]

POWER_TYPES = ["", "PoE", "12V", "220V"]

# Цвет круга по статусу; None — не отображать на карте
STATUS_COLORS = {
    STATUS_PLANNED: "#8a8f98",
    STATUS_INSTALLED: "#2e9e44",
    STATUS_BROKEN: "#d33a2c",
    STATUS_REMOVED: None,
}

DEFAULT_RADIUS_M = 30
DEFAULT_POSITION = (55.755800, 37.617300)  # Москва, центр — если ещё ничего нет
DEFAULT_ZOOM = 16

# --- Тайловые слои ---
TILES_LIGHT = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
# Тёмный слой строится из этих же тайлов локальным затемнением (map_view.darken_tile):
# бесплатные тёмные слои вроде CARTO dark_all теперь требуют API-ключ.
TILES_DARK = TILES_LIGHT
TILE_MAX_ZOOM = 19
USER_AGENT = f"CameraMap/{APP_VERSION} (personal desktop app)"
