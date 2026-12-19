"""Модель камеры и проверка полей."""
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Optional

from . import config


@dataclass
class Camera:
    id: int
    name: str
    lat: float
    lon: float
    radius_m: int = config.DEFAULT_RADIUS_M
    status: str = config.STATUS_PLANNED
    model: str = ""
    height_m: Optional[float] = None
    power: str = ""
    install_date: str = ""
    note: str = ""

    def copy(self, **changes) -> "Camera":
        return replace(self, **changes)

    @property
    def visible_on_map(self) -> bool:
        return config.STATUS_COLORS.get(self.status) is not None


class ValidationError(ValueError):
    pass


def parse_float(text) -> Optional[float]:
    """Число из строки: принимает и запятую, и точку. Пустая строка — None."""
    if text is None:
        return None
    s = str(text).strip().replace(" ", "").replace(" ", "")
    if not s:
        return None
    return float(s.replace(",", "."))


def validate(cam: Camera) -> Camera:
    """Проверяет и нормализует камеру. Бросает ValidationError с понятным текстом."""
    name = (cam.name or "").strip()
    if not name:
        raise ValidationError("Укажите наименование")
    if not (-90 <= cam.lat <= 90):
        raise ValidationError("Широта должна быть от -90 до 90")
    if not (-180 <= cam.lon <= 180):
        raise ValidationError("Долгота должна быть от -180 до 180")
    if cam.radius_m is None or cam.radius_m < 1:
        raise ValidationError("Радиус должен быть целым числом больше нуля")
    if cam.height_m is not None and cam.height_m < 0:
        raise ValidationError("Высота не может быть отрицательной")
    if cam.status not in config.STATUSES:
        raise ValidationError(f"Неизвестный статус: {cam.status}")
    date = (cam.install_date or "").strip()
    if date:
        try:
            datetime.strptime(date, "%Y-%m-%d")
        except ValueError:
            raise ValidationError("Дата установки — в формате ГГГГ-ММ-ДД")
    return cam.copy(
        name=name,
        model=(cam.model or "").strip(),
        lat=round(cam.lat, 6),
        lon=round(cam.lon, 6),
        radius_m=int(cam.radius_m),
        power=(cam.power or "").strip(),
        install_date=date,
        note=(cam.note or "").strip(),
    )
