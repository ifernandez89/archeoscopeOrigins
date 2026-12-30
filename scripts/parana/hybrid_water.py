"""Display-only textures. Never change classification masks or area metrics."""
from PIL import Image


def prepare_hybrid(out_dir, archive):
    for sensor, scenes in archive.items():
        for scene in scenes:
            files = scene["files"]
            rgb = None
            for kind, tint, weight in (("permanent", "#866e51", .12), ("flood", "#d2a15e", .44)):
                key = "hybrid_" + kind + "_png"
                source = out_dir / files[kind + "_png"].removeprefix("data/")
                dest = source.with_name("hybrid_v1_" + kind + ".png")
                if not dest.is_file():
                    with Image.open(source) as mask:
                        alpha = mask.convert("RGBA").getchannel("A")
                    color = Image.new("RGB", alpha.size, tint)
                    if sensor == "sentinel2" and files.get("current_rgb_png"):
                        if rgb is None:
                            with Image.open(out_dir / files["current_rgb_png"].removeprefix("data/")) as image:
                                rgb = image.convert("RGB")
                        color = Image.blend(rgb, color, weight)
                    # Source PNGs encode display opacity, not probability.
                    color.putalpha(alpha.point(lambda value: 255 if value else 0))
                    temp = dest.with_suffix(".tmp")
                    color.save(temp, format="PNG")
                    temp.replace(dest)
                files[key] = "data/" + dest.relative_to(out_dir).as_posix()
