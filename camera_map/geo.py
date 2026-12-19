"""Геометрия на сфере: круг заданного радиуса в метрах и расстояние между точками."""
import math

EARTH_RADIUS_M = 6371008.8


def destination(lat: float, lon: float, distance_m: float, bearing_deg: float):
    """Точка на расстоянии distance_m от (lat, lon) по азимуту bearing_deg."""
    d = distance_m / EARTH_RADIUS_M
    b = math.radians(bearing_deg)
    p1 = math.radians(lat)
    l1 = math.radians(lon)
    p2 = math.asin(math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(b))
    l2 = l1 + math.atan2(math.sin(b) * math.sin(d) * math.cos(p1),
                         math.cos(d) - math.sin(p1) * math.sin(p2))
    return math.degrees(p2), (math.degrees(l2) + 540) % 360 - 180


def circle_points(lat: float, lon: float, radius_m: float, segments: int = 72):
    """Многоугольник, приближающий круг. Первая точка — строго на восток от центра."""
    return [destination(lat, lon, radius_m, 90 + i * 360 / segments) for i in range(segments)]


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Расстояние по гаверсинусу, в метрах."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))
