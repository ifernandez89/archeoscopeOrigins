import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from PIL import Image
from hybrid_water import prepare_hybrid


class HybridTests(unittest.TestCase):
    def test_footprint_and_cache(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            files = {"current_rgb_png": "data/rgb.png"}
            Image.new("RGB", (2, 1), (100, 80, 60)).save(root / "rgb.png")
            for i, kind in enumerate(("permanent", "flood")):
                mask = Image.new("RGBA", (2, 1))
                mask.putpixel((i, 0), (0, 229, 255, 138))
                mask.save(root / (kind + ".png"))
                files[kind + "_png"] = "data/" + kind + ".png"
            archive = {"sentinel2": [{"files": files}]}
            prepare_hybrid(root, archive)
            prepare_hybrid(root, archive)
            for i, kind in enumerate(("permanent", "flood")):
                with Image.open(root / files["hybrid_" + kind + "_png"][5:]) as result:
                    self.assertEqual(result.getpixel((1-i, 0))[3], 0)
                    r, g, b, a = result.getpixel((i, 0))
                    self.assertTrue(r > g > b and a == 255)
                with Image.open(root / (kind + ".png")) as original:
                    self.assertEqual(original.getpixel((i, 0)), (0, 229, 255, 138))
