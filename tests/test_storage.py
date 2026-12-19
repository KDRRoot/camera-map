"""Проверка формата CSV и обратной совместимости импорта (критерии 5 и 6)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from camera_map import config, storage  # noqa: E402
from camera_map.models import Camera  # noqa: E402


def sample():
    return [
        Camera(id=1, name="Въезд во двор", model="Hikvision DS-2CD", lat=55.751244, lon=37.618423,
               radius_m=25, height_m=3.5, power="PoE", status=config.STATUS_INSTALLED,
               install_date="2026-05-01", note='Над воротами; «угол» "дома"'),
        Camera(id=2, name="Парковка", lat=-33.8, lon=151.2, radius_m=40, status=config.STATUS_PLANNED),
        Camera(id=5, name="Склад", lat=55.0, lon=37.0, radius_m=10, status=config.STATUS_REMOVED,
               note="многострочная\nзаметка"),
    ]


class CsvTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "cameras.csv")

    def test_format(self):
        storage.save_cameras(self.path, sample())
        raw = open(self.path, "rb").read()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"), "нет BOM")
        self.assertIn(b"\r\n", raw)
        text = raw.decode("utf-8-sig")
        header = text.split("\r\n")[0]
        self.assertEqual(header, ";".join(config.FIELDS))
        self.assertIn("55,751244;37,618423", text)
        self.assertIn(";3,5;", text)

    def test_roundtrip(self):
        cams = sample()
        storage.save_cameras(self.path, cams)
        loaded, errors = storage.load_cameras(self.path)
        self.assertEqual(errors, [])
        self.assertEqual(loaded, cams)

    def test_ensure_creates_header(self):
        storage.ensure_csv(self.path)
        loaded, errors = storage.load_cameras(self.path)
        self.assertEqual((loaded, errors), ([], []))

    def test_import_comma_csv_and_bad_rows(self):
        with open(self.path, "w", encoding="utf-8", newline="") as f:
            f.write("name,lat,lon,radius_m,status\n"
                    "А,55.1,37.2,15,установлена\n"
                    "Без координат,,,10,\n"
                    "Б,55.3,37.4,,\n")
        loaded, errors = storage.load_cameras(self.path)
        self.assertEqual([c.name for c in loaded], ["А", "Б"])
        self.assertEqual([c.id for c in loaded], [1, 2])
        self.assertEqual(loaded[0].status, config.STATUS_INSTALLED)
        self.assertEqual(loaded[1].radius_m, config.DEFAULT_RADIUS_M)
        self.assertEqual(len(errors), 1)

    def test_backup_name(self):
        path = storage.make_backup(sample(), os.path.join(self.dir, "backup"))
        self.assertRegex(os.path.basename(path), r"^cameras_backup_\d{4}-\d{2}-\d{2}_\d{4}\.csv$")
        path2 = storage.make_backup(sample(), os.path.join(self.dir, "backup"))
        self.assertNotEqual(path, path2)


if __name__ == "__main__":
    unittest.main()
