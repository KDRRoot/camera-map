"""Карта на основе tkintermapview с перетаскиванием камер мышью.

Библиотека сама умеет только панорамировать карту. Здесь перехватываются нажатие,
движение и отпускание левой кнопки: если нажатие пришлось на центр камеры или край
её круга, вместо панорамирования двигается камера или меняется радиус.
"""
import io
from typing import Optional, Protocol, Tuple

import requests
from PIL import Image, ImageEnhance, ImageOps, ImageTk
from tkintermapview import TkinterMapView
from tkintermapview.utility_functions import decimal_to_osm

MODE_MOVE = "move"
MODE_RESIZE = "resize"

_HUE_SHIFT = [(v + 128) % 256 for v in range(256)]


def darken_tile(img: Image.Image) -> Image.Image:
    """Светлый тайл OSM -> тёмный: инверсия яркости с сохранением оттенков."""
    img = ImageOps.invert(img.convert("RGB"))
    h, s, v = img.convert("HSV").split()
    img = Image.merge("HSV", (h.point(_HUE_SHIFT), s, v)).convert("RGB")
    img = ImageEnhance.Contrast(img).enhance(0.85)
    return ImageEnhance.Brightness(img).enhance(0.9)


class DragHandler(Protocol):
    def hit_test(self, x: float, y: float) -> Optional[Tuple[int, str]]: ...
    def on_drag(self, cam_id: int, mode: str, x: float, y: float) -> None: ...
    def on_drag_end(self, cam_id: int, mode: str, moved: bool) -> None: ...


class CameraMapView(TkinterMapView):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.drag_handler: Optional[DragHandler] = None
        self._drag: Optional[Tuple[int, str]] = None
        self._drag_moved = False

    # ----------------------------------------------------------- координаты

    def geo_to_canvas(self, lat: float, lon: float) -> Tuple[float, float]:
        """Та же формула, что использует сама библиотека для маркеров и полигонов."""
        tile_x, tile_y = decimal_to_osm(lat, lon, round(self.zoom))
        w = self.lower_right_tile_pos[0] - self.upper_left_tile_pos[0]
        h = self.lower_right_tile_pos[1] - self.upper_left_tile_pos[1]
        x = (tile_x - self.upper_left_tile_pos[0]) / w * self.width
        y = (tile_y - self.upper_left_tile_pos[1]) / h * self.height
        return x, y

    def canvas_to_geo(self, x: float, y: float) -> Tuple[float, float]:
        return self.convert_canvas_coords_to_decimal_coords(x, y)

    def is_over_zoom_button(self, x: float, y: float) -> bool:
        items = self.canvas.find_overlapping(x, y, x, y)
        return any("button" in self.canvas.gettags(i) for i in items)

    # ----------------------------------------------------------- тайлы

    def set_dark_tiles(self, dark: bool, tile_server: str, max_zoom: int) -> None:
        """Тёмный слой: те же тайлы, затемнённые локально (инверсия + поворот оттенка).

        Бесплатные тёмные слои без ключа (CARTO и т.п.) больше не доступны, поэтому
        тёмная карта строится из светлой прямо в приложении.
        """
        self.dark_tiles = dark
        self.set_tile_server(tile_server, max_zoom=max_zoom)

    def request_image_from_server(self, tile_server: str, zoom: int, x: int, y: int):
        url = tile_server.replace("{x}", str(x)).replace("{y}", str(y)).replace("{z}", str(zoom))
        resp = requests.get(url, headers={"User-Agent": self.user_agent}, timeout=15)
        resp.raise_for_status()
        data = resp.content
        if not getattr(self, "dark_tiles", False):
            return io.BytesIO(data)
        img = darken_tile(Image.open(io.BytesIO(data)))
        out = io.BytesIO()
        img.save(out, format="PNG")
        out.seek(0)
        return out

    def set_background(self, color_rgb: Tuple[int, int, int]) -> None:
        """Цвет фона и заглушек незагруженных тайлов (чтобы в тёмной теме не мелькал светлый)."""
        hex_color = "#%02x%02x%02x" % color_rgb
        self.canvas.configure(bg=hex_color)
        self.empty_tile_image = ImageTk.PhotoImage(Image.new("RGB", (self.tile_size, self.tile_size), color_rgb))
        self.not_loaded_tile_image = ImageTk.PhotoImage(Image.new("RGB", (self.tile_size, self.tile_size), color_rgb))

    # ----------------------------------------------------------- мышь

    def mouse_click(self, event):
        self._drag = None
        self._drag_moved = False
        if self.drag_handler is not None and not self.is_over_zoom_button(event.x, event.y):
            self._drag = self.drag_handler.hit_test(event.x, event.y)
        super().mouse_click(event)

    def mouse_move(self, event):
        if self._drag is not None:
            self._drag_moved = True
            cam_id, mode = self._drag
            self.drag_handler.on_drag(cam_id, mode, event.x, event.y)
            return
        super().mouse_move(event)

    def mouse_release(self, event):
        if self._drag is not None:
            cam_id, mode = self._drag
            moved = self._drag_moved
            self._drag = None
            self._drag_moved = False
            self.fading_possible = True
            self.drag_handler.on_drag_end(cam_id, mode, moved)
            return
        if self.mouse_click_position == (event.x, event.y) and self.is_over_zoom_button(event.x, event.y):
            # клик по кнопкам «+»/«−» не должен создавать камеру
            self.fading_possible = True
            return
        super().mouse_release(event)
