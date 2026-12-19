"""Главное окно: карта слева, панель управления справа, строка состояния снизу."""
import math
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, ttk
from typing import Dict, List, Optional, Tuple

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageTk

from . import config, geo, storage
from .map_view import MODE_MOVE, MODE_RESIZE, CameraMapView
from .models import Camera, ValidationError, parse_float, validate

FILTER_ALL = "Все статусы"
PANEL_WIDTH = 380

THEMES = {
    "light": {
        "map_bg": (241, 239, 234),
        "label": "#1c1c1c",
        "tree_bg": "#ffffff", "tree_fg": "#1c1c1c",
        "head_bg": "#e6e6e6", "head_fg": "#1c1c1c",
        "sel_bg": "#3b8ed0", "sel_fg": "#ffffff",
    },
    "dark": {
        "map_bg": (38, 38, 38),
        "label": "#f2f2f2",
        "tree_bg": "#2b2b2b", "tree_fg": "#e6e6e6",
        "head_bg": "#353535", "head_fg": "#e6e6e6",
        "sel_bg": "#1f6aa5", "sel_fg": "#ffffff",
    },
}


class ImportModeDialog(ctk.CTkToplevel):
    """Выбор режима импорта: заменить или дополнить."""

    def __init__(self, master, count: int, errors: int):
        super().__init__(master)
        self.title("Импорт CSV")
        self.resizable(False, False)
        self.result: Optional[str] = None
        text = f"В файле камер: {count}."
        if errors:
            text += f"\nПропущено строк с ошибками: {errors}."
        text += "\n\nКак загрузить данные?"
        ctk.CTkLabel(self, text=text, justify="left").grid(row=0, column=0, columnspan=3, padx=20, pady=(20, 12), sticky="w")
        ctk.CTkButton(self, text="Заменить все", width=120, command=lambda: self._done("replace")).grid(row=1, column=0, padx=(20, 6), pady=(0, 20))
        ctk.CTkButton(self, text="Дополнить", width=120, command=lambda: self._done("append")).grid(row=1, column=1, padx=6, pady=(0, 20))
        ctk.CTkButton(self, text="Отмена", width=100, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=lambda: self._done(None)).grid(row=1, column=2, padx=(6, 20), pady=(0, 20))
        self.protocol("WM_DELETE_WINDOW", lambda: self._done(None))
        self.transient(master)
        self.after(50, self._grab)

    def _grab(self):
        try:
            self.grab_set()
            self.focus_force()
        except tk.TclError:
            pass

    def _done(self, value):
        self.result = value
        self.grab_release()
        self.destroy()


class App(ctk.CTk):
    def __init__(self):
        self.settings = storage.load_settings()
        self.theme = "dark" if self.settings.get("theme") == "dark" else "light"
        ctk.set_appearance_mode(self.theme)
        ctk.set_default_color_theme("blue")
        super().__init__()

        self.title(f"{config.APP_NAME}")
        self.geometry(self.settings.get("geometry") or "1280x800")
        self.minsize(1000, 700)

        self.cameras: Dict[int, Camera] = {}
        self.selected_id: Optional[int] = None
        self.map_objects: Dict[int, Tuple[object, object]] = {}
        self._icons: Dict[Tuple[str, bool, str], ImageTk.PhotoImage] = {}
        self._save_job = None
        self._dirty = False
        self._suppress_tree_event = False

        self._build_ui()
        self._load_data()
        self._apply_theme(self.theme, save=False)
        self._init_view()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ================================================================== UI

    def _build_ui(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=0, minsize=PANEL_WIDTH)
        self.grid_rowconfigure(0, weight=1)

        # ---- карта
        self.map = CameraMapView(self, corner_radius=0, max_zoom=config.TILE_MAX_ZOOM,
                                 user_agent=config.USER_AGENT)
        self.map.grid(row=0, column=0, sticky="nsew")
        self.map.drag_handler = self
        self.map.add_left_click_map_command(self._on_map_click)
        self.map.canvas.bind("<Motion>", self._on_map_motion)
        self.map.canvas.bind("<Leave>", lambda e: self.coords_label.configure(text=""))

        # ---- панель справа
        panel = ctk.CTkFrame(self, width=PANEL_WIDTH, corner_radius=0)
        panel.grid(row=0, column=1, sticky="nsew")
        panel.grid_propagate(False)
        panel.grid_columnconfigure(0, weight=1)
        panel.grid_rowconfigure(2, weight=1)
        pad = 12

        head = ctk.CTkFrame(panel, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=pad, pady=(pad, 6))
        head.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(head, text="Камеры", font=ctk.CTkFont(size=16, weight="bold")).grid(row=0, column=0, sticky="w")
        self.theme_switch = ctk.CTkSwitch(head, text="Тёмная тема", command=self._on_theme_toggle)
        self.theme_switch.grid(row=0, column=1, sticky="e")

        # поиск и фильтр
        flt = ctk.CTkFrame(panel, fg_color="transparent")
        flt.grid(row=1, column=0, sticky="ew", padx=pad)
        flt.grid_columnconfigure(0, weight=1)
        # без textvariable: с ним CTkEntry не показывает подсказку-плейсхолдер
        self.search_entry = ctk.CTkEntry(flt, placeholder_text="Поиск: наименование, модель")
        self.search_entry.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        self.search_entry.bind("<KeyRelease>", lambda e: self._refresh_list())
        self.filter_menu = ctk.CTkOptionMenu(flt, values=[FILTER_ALL] + config.STATUSES, width=130,
                                             command=lambda _: self._refresh_list())
        self.filter_menu.grid(row=0, column=1)

        # список
        tree_frame = ctk.CTkFrame(panel, fg_color="transparent")
        tree_frame.grid(row=2, column=0, sticky="nsew", padx=pad, pady=(8, 8))
        tree_frame.grid_columnconfigure(0, weight=1)
        tree_frame.grid_rowconfigure(0, weight=1)
        self.tree_style = ttk.Style(self)
        self.tree_style.theme_use("clam")
        self.tree = ttk.Treeview(tree_frame, columns=("id", "name", "status"), show="headings",
                                 selectmode="browse", style="Cam.Treeview")
        self.tree.heading("id", text="№")
        self.tree.heading("name", text="Наименование")
        self.tree.heading("status", text="Статус")
        self.tree.column("id", width=40, anchor="e", stretch=False)
        self.tree.column("name", width=180)
        self.tree.column("status", width=110, stretch=False)
        self.tree.grid(row=0, column=0, sticky="nsew")
        sb = ctk.CTkScrollbar(tree_frame, command=self.tree.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)

        # форма
        form = ctk.CTkFrame(panel)
        form.grid(row=3, column=0, sticky="ew", padx=pad)
        form.grid_columnconfigure(1, weight=1)
        self.fields: Dict[str, ctk.CTkBaseClass] = {}

        def row(r, label, widget, key):
            ctk.CTkLabel(form, text=label, anchor="w").grid(row=r, column=0, sticky="w", padx=(10, 8), pady=2)
            widget.grid(row=r, column=1, sticky="ew", padx=(0, 10), pady=2)
            self.fields[key] = widget

        self.id_label = ctk.CTkLabel(form, text="—", anchor="w")
        ctk.CTkLabel(form, text="№", anchor="w").grid(row=0, column=0, sticky="w", padx=(10, 8), pady=(8, 2))
        self.id_label.grid(row=0, column=1, sticky="ew", padx=(0, 10), pady=(8, 2))

        h = 28
        row(1, "Наименование *", ctk.CTkEntry(form, height=h), "name")
        row(2, "Модель", ctk.CTkEntry(form, height=h), "model")
        coords = ctk.CTkFrame(form, fg_color="transparent")
        coords.grid_columnconfigure((0, 1), weight=1)
        self.lat_entry = ctk.CTkEntry(coords, height=h)
        self.lon_entry = ctk.CTkEntry(coords, height=h)
        self.lat_entry.grid(row=0, column=0, sticky="ew", padx=(0, 4))
        self.lon_entry.grid(row=0, column=1, sticky="ew")
        row(3, "Широта, долгота *", coords, "_coords")
        self.fields["lat"], self.fields["lon"] = self.lat_entry, self.lon_entry
        row(4, "Радиус, м *", ctk.CTkEntry(form, height=h), "radius_m")
        row(5, "Высота, м", ctk.CTkEntry(form, height=h), "height_m")
        row(6, "Питание", ctk.CTkComboBox(form, values=config.POWER_TYPES, height=h), "power")
        row(7, "Статус *", ctk.CTkOptionMenu(form, values=config.STATUSES, height=h), "status")
        row(8, "Дата (ГГГГ-ММ-ДД)", ctk.CTkEntry(form, height=h), "install_date")
        row(9, "Примечание", ctk.CTkEntry(form, height=h), "note")
        ctk.CTkLabel(form, text="").grid(row=10, column=0, pady=2)
        self.fields["radius_m"].bind("<KeyRelease>", self._on_radius_typed)
        for key in ("name", "model", "lat", "lon", "radius_m", "height_m", "install_date", "note"):
            self.fields[key].bind("<Return>", lambda e: self._on_save())

        # кнопки
        btns = ctk.CTkFrame(panel, fg_color="transparent")
        btns.grid(row=4, column=0, sticky="ew", padx=pad, pady=(8, 4))
        btns.grid_columnconfigure((0, 1, 2), weight=1)
        ctk.CTkButton(btns, text="Добавить", command=self._on_add).grid(row=0, column=0, sticky="ew", padx=(0, 4))
        ctk.CTkButton(btns, text="Сохранить", command=self._on_save).grid(row=0, column=1, sticky="ew", padx=4)
        ctk.CTkButton(btns, text="Удалить", fg_color="#b23b3b", hover_color="#8f2d2d",
                      command=self._on_delete).grid(row=0, column=2, sticky="ew", padx=(4, 0))

        data_btns = ctk.CTkFrame(panel, fg_color="transparent")
        data_btns.grid(row=5, column=0, sticky="ew", padx=pad, pady=(4, pad))
        data_btns.grid_columnconfigure((0, 1), weight=1)
        style = dict(fg_color="transparent", border_width=1, text_color=("gray10", "gray90"))
        ctk.CTkButton(data_btns, text="Импорт CSV…", command=self._on_import, **style
                      ).grid(row=0, column=0, sticky="ew", padx=(0, 4))
        ctk.CTkButton(data_btns, text="Резервная копия", command=self._on_backup, **style
                      ).grid(row=0, column=1, sticky="ew", padx=(4, 0))

        # ---- строка состояния
        status = ctk.CTkFrame(self, height=26, corner_radius=0)
        status.grid(row=1, column=0, columnspan=2, sticky="ew")
        status.grid_columnconfigure(1, weight=1)
        self.count_label = ctk.CTkLabel(status, text="", anchor="w")
        self.count_label.grid(row=0, column=0, sticky="w", padx=10)
        self.message_label = ctk.CTkLabel(status, text="", anchor="w")
        self.message_label.grid(row=0, column=1, sticky="w", padx=20)
        self.coords_label = ctk.CTkLabel(status, text="", anchor="e", width=200)
        self.coords_label.grid(row=0, column=2, sticky="e", padx=10)

    # ================================================================== данные

    def _load_data(self):
        try:
            storage.ensure_csv(config.CSV_PATH)
            cams, errors = storage.load_cameras(config.CSV_PATH)
        except OSError as e:
            messagebox.showerror(config.APP_NAME, f"Не удалось открыть {config.CSV_PATH}:\n{e}")
            cams, errors = [], []
        self.cameras = {c.id: c for c in cams}
        if errors:
            messagebox.showwarning(config.APP_NAME, "При чтении cameras.csv пропущены строки:\n\n"
                                   + "\n".join(errors[:15]) + ("\n…" if len(errors) > 15 else ""))
        self._refresh_list()

    def _next_id(self) -> int:
        return max(self.cameras, default=0) + 1

    def _save_now(self):
        if self._save_job is not None:
            self.after_cancel(self._save_job)
            self._save_job = None
        try:
            storage.save_cameras(config.CSV_PATH, self._sorted_cameras())
            self._dirty = False
            self._message(f"Сохранено в {datetime.now():%H:%M:%S}")
            return True
        except OSError as e:
            self._dirty = True
            self._message(f"⚠ Не сохранено: {e.strerror or e}. Файл открыт в другой программе?", error=True)
            return False

    def _schedule_save(self, delay_ms: int = 400):
        self._dirty = True
        if self._save_job is not None:
            self.after_cancel(self._save_job)
        self._save_job = self.after(delay_ms, self._save_now)

    def _sorted_cameras(self) -> List[Camera]:
        return [self.cameras[k] for k in sorted(self.cameras)]

    def _message(self, text: str, error: bool = False):
        self.message_label.configure(text=text, text_color="#d33a2c" if error else ("gray30", "gray70"))

    # ================================================================== карта: рисование

    def _icon(self, color: str, selected: bool) -> ImageTk.PhotoImage:
        key = (color, selected, self.theme)
        if key not in self._icons:
            size = 20 if selected else 14
            scale = 4
            img = Image.new("RGBA", (size * scale, size * scale), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            ring = "#ffffff" if self.theme == "light" or not selected else "#ffffff"
            d.ellipse((0, 0, size * scale - 1, size * scale - 1), fill=ring)
            inset = (3 if selected else 2) * scale
            d.ellipse((inset, inset, size * scale - 1 - inset, size * scale - 1 - inset), fill=color)
            if selected:
                c = size * scale // 2
                r = 2 * scale
                d.ellipse((c - r, c - r, c + r, c + r), fill="#ffffff")
            img = img.resize((size, size), Image.LANCZOS)
            self._icons[key] = ImageTk.PhotoImage(img, master=self)
        return self._icons[key]

    def _remove_objects(self, cam_id: int):
        objs = self.map_objects.pop(cam_id, None)
        if objs:
            for o in objs:
                o.delete()

    def _draw_camera(self, cam: Camera):
        self._remove_objects(cam.id)
        if not cam.visible_on_map:
            return
        color = config.STATUS_COLORS[cam.status]
        selected = cam.id == self.selected_id
        poly = self.map.set_polygon(geo.circle_points(cam.lat, cam.lon, cam.radius_m),
                                    outline_color=color, fill_color=color,
                                    border_width=3 if selected else 2)
        marker = self.map.set_marker(cam.lat, cam.lon, text=cam.name,
                                     icon=self._icon(color, selected), icon_anchor="center",
                                     text_color=THEMES[self.theme]["label"],
                                     font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold" if selected else "normal"))
        self.map_objects[cam.id] = (poly, marker)

    def _update_geometry(self, cam: Camera):
        """Быстрое обновление при перетаскивании — без пересоздания объектов."""
        objs = self.map_objects.get(cam.id)
        if not objs:
            self._draw_camera(cam)
            return
        poly, marker = objs
        poly.position_list = geo.circle_points(cam.lat, cam.lon, cam.radius_m)
        poly.draw()
        marker.set_position(cam.lat, cam.lon)

    def _redraw_all(self):
        for cid in list(self.map_objects):
            self._remove_objects(cid)
        for cam in self._sorted_cameras():
            self._draw_camera(cam)

    # ================================================================== карта: мышь

    def hit_test(self, x: float, y: float) -> Optional[Tuple[int, str]]:
        """Что под курсором: центр камеры (перемещение) или край круга (радиус)."""
        order = sorted(self.cameras.values(), key=lambda c: c.id != self.selected_id)
        edge_hit = None
        for cam in order:
            if not cam.visible_on_map or cam.id not in self.map_objects:
                continue
            cx, cy = self.map.geo_to_canvas(cam.lat, cam.lon)
            ex, ey = self.map.geo_to_canvas(*geo.destination(cam.lat, cam.lon, cam.radius_m, 90))
            r_px = math.hypot(ex - cx, ey - cy)
            d = math.hypot(x - cx, y - cy)
            if d <= 10:
                return cam.id, MODE_MOVE
            if edge_hit is None and r_px > 14 and abs(d - r_px) <= 6:
                edge_hit = (cam.id, MODE_RESIZE)
        return edge_hit

    def on_drag(self, cam_id: int, mode: str, x: float, y: float):
        cam = self.cameras.get(cam_id)
        if cam is None:
            return
        if self.selected_id != cam_id:
            self._select(cam_id, center=False)
        if mode == MODE_MOVE:
            lat, lon = self.map.canvas_to_geo(x, y)
            cam.lat, cam.lon = round(lat, 6), round(lon, 6)
            self._set_entry(self.fields["lat"], f"{cam.lat:.6f}")
            self._set_entry(self.fields["lon"], f"{cam.lon:.6f}")
        else:
            lat, lon = self.map.canvas_to_geo(x, y)
            cam.radius_m = max(1, int(round(geo.distance_m(cam.lat, cam.lon, lat, lon))))
            self._set_entry(self.fields["radius_m"], str(cam.radius_m))
        self._update_geometry(cam)
        self.coords_label.configure(text=f"{cam.lat:.6f}, {cam.lon:.6f}" if mode == MODE_MOVE else f"R = {cam.radius_m} м")

    def on_drag_end(self, cam_id: int, mode: str, moved: bool):
        if moved:
            self._save_now()
        else:
            self._select(cam_id, center=False)

    def _on_map_motion(self, event):
        lat, lon = self.map.canvas_to_geo(event.x, event.y)
        self.coords_label.configure(text=f"{lat:.6f}, {lon:.6f}")
        hit = self.hit_test(event.x, event.y)
        cursor = ""
        if hit:
            cursor = "fleur" if hit[1] == MODE_MOVE else "sizing"
        if self.map.canvas.cget("cursor") != cursor:
            self.map.canvas.configure(cursor=cursor)

    def _on_map_click(self, coords):
        lat, lon = coords
        self._create_camera(lat, lon)

    # ================================================================== список

    def _filtered(self) -> List[Camera]:
        q = self.search_entry.get().strip().casefold()
        st = self.filter_menu.get()
        out = []
        for cam in self._sorted_cameras():
            if st != FILTER_ALL and cam.status != st:
                continue
            if q and q not in cam.name.casefold() and q not in cam.model.casefold():
                continue
            out.append(cam)
        return out

    def _refresh_list(self):
        if not hasattr(self, "tree"):
            return
        shown = self._filtered()
        self._suppress_tree_event = True
        try:
            self.tree.delete(*self.tree.get_children())
            for cam in shown:
                self.tree.insert("", "end", iid=str(cam.id), values=(cam.id, cam.name, cam.status),
                                 tags=(cam.status,))
            if self.selected_id is not None and self.tree.exists(str(self.selected_id)):
                self.tree.selection_set(str(self.selected_id))
                self.tree.see(str(self.selected_id))
        finally:
            self.after_idle(self._release_tree_suppress)
        total = len(self.cameras)
        on_map = sum(1 for c in self.cameras.values() if c.visible_on_map)
        self.count_label.configure(text=f"Камер: {total}   на карте: {on_map}   в списке: {len(shown)}")

    def _release_tree_suppress(self):
        self._suppress_tree_event = False

    def _on_tree_select(self, _event):
        if self._suppress_tree_event:
            return
        sel = self.tree.selection()
        if sel:
            self._select(int(sel[0]), center=True)

    # ================================================================== выбор и форма

    def _select(self, cam_id: Optional[int], center: bool):
        prev = self.selected_id
        self.selected_id = cam_id
        for cid in {prev, cam_id}:
            if cid is not None and cid in self.cameras:
                self._draw_camera(self.cameras[cid])
        cam = self.cameras.get(cam_id) if cam_id is not None else None
        self._fill_form(cam)
        self._suppress_tree_event = True
        try:
            if cam_id is not None and self.tree.exists(str(cam_id)):
                self.tree.selection_set(str(cam_id))
                self.tree.see(str(cam_id))
            else:
                self.tree.selection_remove(*self.tree.selection())
        finally:
            self.after_idle(self._release_tree_suppress)
        if center and cam is not None:
            self.map.set_position(cam.lat, cam.lon)

    @staticmethod
    def _set_entry(widget, text: str):
        if isinstance(widget, (ctk.CTkComboBox, ctk.CTkOptionMenu)):
            widget.set(text)
        else:
            widget.delete(0, "end")
            widget.insert(0, text)

    def _fill_form(self, cam: Optional[Camera]):
        if cam is None:
            self.id_label.configure(text="—")
            for key in ("name", "model", "lat", "lon", "radius_m", "height_m", "install_date", "note"):
                self._set_entry(self.fields[key], "")
            self._set_entry(self.fields["power"], "")
            self._set_entry(self.fields["status"], config.STATUS_PLANNED)
            return
        self.id_label.configure(text=str(cam.id))
        self._set_entry(self.fields["name"], cam.name)
        self._set_entry(self.fields["model"], cam.model)
        self._set_entry(self.fields["lat"], f"{cam.lat:.6f}")
        self._set_entry(self.fields["lon"], f"{cam.lon:.6f}")
        self._set_entry(self.fields["radius_m"], str(cam.radius_m))
        self._set_entry(self.fields["height_m"],
                        "" if cam.height_m is None else f"{cam.height_m:g}".replace(".", ","))
        self._set_entry(self.fields["power"], cam.power)
        self._set_entry(self.fields["status"], cam.status)
        self._set_entry(self.fields["install_date"], cam.install_date)
        self._set_entry(self.fields["note"], cam.note)

    def _form_to_camera(self, base: Camera) -> Camera:
        f = self.fields
        try:
            lat = parse_float(f["lat"].get())
            lon = parse_float(f["lon"].get())
        except ValueError:
            raise ValidationError("Координаты должны быть числами")
        if lat is None or lon is None:
            raise ValidationError("Укажите широту и долготу")
        try:
            radius = parse_float(f["radius_m"].get())
        except ValueError:
            raise ValidationError("Радиус должен быть числом")
        if radius is None or radius != int(radius):
            raise ValidationError("Радиус должен быть целым числом метров")
        try:
            height = parse_float(f["height_m"].get())
        except ValueError:
            raise ValidationError("Высота должна быть числом")
        return validate(base.copy(
            name=f["name"].get(), model=f["model"].get(), lat=lat, lon=lon,
            radius_m=int(radius), height_m=height, power=f["power"].get(),
            status=f["status"].get(), install_date=f["install_date"].get(), note=f["note"].get(),
        ))

    def _on_radius_typed(self, _event):
        """Число в поле радиуса сразу меняет круг на карте."""
        cam = self.cameras.get(self.selected_id) if self.selected_id is not None else None
        if cam is None:
            return
        try:
            r = parse_float(self.fields["radius_m"].get())
        except ValueError:
            return
        if r is None or r < 1 or r != int(r) or int(r) == cam.radius_m:
            return
        cam.radius_m = int(r)
        self._update_geometry(cam)
        self._schedule_save(600)

    # ================================================================== кнопки

    def _create_camera(self, lat: float, lon: float):
        cid = self._next_id()
        cam = Camera(id=cid, name=f"Камера {cid}", lat=round(lat, 6), lon=round(lon, 6))
        self.cameras[cid] = cam
        self._save_now()
        # чтобы новая камера была видна в списке, сбрасываем мешающий фильтр
        if self.filter_menu.get() not in (FILTER_ALL, cam.status):
            self.filter_menu.set(FILTER_ALL)
        self._refresh_list()
        self._select(cid, center=False)
        self.fields["name"].focus_set()
        self.fields["name"].select_range(0, "end")

    def _on_add(self):
        lat, lon = self.map.get_position()
        self._create_camera(lat, lon)

    def _on_save(self):
        if self.selected_id is None or self.selected_id not in self.cameras:
            messagebox.showinfo(config.APP_NAME, "Выберите камеру в списке или кликните по карте, чтобы создать новую.")
            return
        try:
            cam = self._form_to_camera(self.cameras[self.selected_id])
        except ValidationError as e:
            messagebox.showwarning(config.APP_NAME, str(e))
            return
        self.cameras[cam.id] = cam
        self._draw_camera(cam)
        self._fill_form(cam)
        self._save_now()
        self._refresh_list()

    def _on_delete(self):
        cam = self.cameras.get(self.selected_id) if self.selected_id is not None else None
        if cam is None:
            return
        if not messagebox.askyesno(config.APP_NAME, f"Удалить камеру «{cam.name}» (№ {cam.id})?"):
            return
        self._remove_objects(cam.id)
        del self.cameras[cam.id]
        self.selected_id = None
        self._fill_form(None)
        self._save_now()
        self._refresh_list()

    def _on_import(self):
        path = filedialog.askopenfilename(title="Импорт CSV", initialdir=config.APP_DIR,
                                          filetypes=[("CSV", "*.csv"), ("Все файлы", "*.*")])
        if not path:
            return
        try:
            cams, errors = storage.load_cameras(path)
        except (OSError, UnicodeDecodeError) as e:
            messagebox.showerror(config.APP_NAME, f"Не удалось прочитать файл:\n{e}")
            return
        if not cams:
            messagebox.showwarning(config.APP_NAME, "В файле нет камер."
                                   + ("\n\n" + "\n".join(errors[:15]) if errors else ""))
            return
        dlg = ImportModeDialog(self, len(cams), len(errors))
        self.wait_window(dlg)
        if dlg.result is None:
            return
        if dlg.result == "replace":
            if self.cameras:
                try:
                    storage.make_backup(self._sorted_cameras())
                except OSError:
                    pass
            self.cameras = {c.id: c for c in cams}
        else:
            next_id = self._next_id()
            for c in cams:
                c.id = next_id
                self.cameras[next_id] = c
                next_id += 1
        self.selected_id = None
        self._fill_form(None)
        self._save_now()
        self._redraw_all()
        self._refresh_list()
        self._fit_to_cameras()
        msg = f"Импортировано камер: {len(cams)}"
        if dlg.result == "replace":
            msg += " (прежние данные сохранены в папку backup)"
        if errors:
            msg += f"\n\nПропущено строк с ошибками: {len(errors)}:\n" + "\n".join(errors[:10])
        messagebox.showinfo(config.APP_NAME, msg)

    def _on_backup(self):
        try:
            path = storage.make_backup(self._sorted_cameras())
        except OSError as e:
            messagebox.showerror(config.APP_NAME, f"Не удалось создать резервную копию:\n{e}")
            return
        self._message(f"Резервная копия: backup\\{path.rsplit(chr(92), 1)[-1]}")

    # ================================================================== тема и вид

    def _on_theme_toggle(self):
        self._apply_theme("dark" if self.theme_switch.get() else "light", save=True)

    def _apply_theme(self, theme: str, save: bool):
        self.theme = theme
        ctk.set_appearance_mode(theme)
        if theme == "dark":
            self.theme_switch.select()
        else:
            self.theme_switch.deselect()
        t = THEMES[theme]
        self.map.set_background(t["map_bg"])
        self.map.set_dark_tiles(theme == "dark",
                                config.TILES_DARK if theme == "dark" else config.TILES_LIGHT,
                                max_zoom=config.TILE_MAX_ZOOM)
        s = self.tree_style
        s.configure("Cam.Treeview", background=t["tree_bg"], fieldbackground=t["tree_bg"],
                    foreground=t["tree_fg"], rowheight=24, borderwidth=0, font=("Segoe UI", 10))
        s.configure("Cam.Treeview.Heading", background=t["head_bg"], foreground=t["head_fg"],
                    relief="flat", font=("Segoe UI", 10, "bold"))
        s.map("Cam.Treeview", background=[("selected", t["sel_bg"])], foreground=[("selected", t["sel_fg"])])
        s.map("Cam.Treeview.Heading", background=[("active", t["head_bg"])])
        for status, color in config.STATUS_COLORS.items():
            self.tree.tag_configure(status, foreground=t["tree_fg"] if color is None or status == config.STATUS_PLANNED else color)
        self.tree.tag_configure(config.STATUS_REMOVED, foreground="#888888")
        self._redraw_all()
        if save:
            self._save_settings()

    def _init_view(self):
        s = self.settings
        if all(isinstance(s.get(k), (int, float)) for k in ("lat", "lon", "zoom")):
            self.map.set_position(s["lat"], s["lon"])
            self.map.set_zoom(int(s["zoom"]))
        elif self.cameras:
            self.after(300, self._fit_to_cameras)
        else:
            self.map.set_position(*config.DEFAULT_POSITION)
            self.map.set_zoom(config.DEFAULT_ZOOM)

    def _fit_to_cameras(self):
        cams = list(self.cameras.values())
        if not cams:
            return
        if len(cams) == 1:
            self.map.set_position(cams[0].lat, cams[0].lon)
            self.map.set_zoom(17)
            return
        lats = [c.lat for c in cams]
        lons = [c.lon for c in cams]
        if max(lats) - min(lats) < 1e-4 and max(lons) - min(lons) < 1e-4:
            self.map.set_position(lats[0], lons[0])
            self.map.set_zoom(17)
            return
        m = 0.0005
        self.map.fit_bounding_box((max(lats) + m, min(lons) - m), (min(lats) - m, max(lons) + m))

    def _save_settings(self):
        lat, lon = self.map.get_position()
        data = {
            "theme": self.theme,
            "lat": round(lat, 6),
            "lon": round(lon, 6),
            "zoom": int(round(self.map.zoom)),
            "geometry": self.geometry() if self.state() == "normal" else self.settings.get("geometry"),
        }
        try:
            storage.save_settings(data)
            self.settings = data
        except OSError:
            pass

    def _on_close(self):
        if self._dirty or self._save_job is not None:
            if not self._save_now():
                if not messagebox.askyesno(config.APP_NAME,
                                           "Не удалось записать cameras.csv (возможно, он открыт в Excel).\n"
                                           "Закройте файл и нажмите «Нет», чтобы повторить, или «Да», чтобы выйти без сохранения последних изменений."):
                    return
        self._save_settings()
        self.destroy()


def main():
    app = App()
    app.mainloop()
