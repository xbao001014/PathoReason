"""Insert a preverified RGB tissue crop at native resolution and verify the saved pixels."""
import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path

from PIL import Image


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def insert(layout, crop, output, x, y):
    with Image.open(layout) as background, Image.open(crop) as patch:
        if output.suffix.lower() != ".png" or patch.format != "PNG" or patch.mode != "RGB":
            raise ValueError("Use an RGB PNG crop and a new PNG output")
        if background.mode != "RGB" or any(im.getexif().get(274, 1) != 1 for im in (background, patch)):
            raise ValueError("Use orientation-normalized RGB sources")
        right, bottom = x + patch.width, y + patch.height
        if min(x, y) < 0 or right > background.width or bottom > background.height:
            raise ValueError("Crop extends outside the layout")
        original = patch.tobytes()
        composed = background.copy()
        composed.paste(patch, (x, y))
        box = (x, y, right, bottom)
        profile = background.info.get("icc_profile")
        if profile != patch.info.get("icc_profile"):
            raise ValueError("Prepare both inputs in the same documented color profile")
        with tempfile.TemporaryDirectory(dir=output.parent) as work:
            candidate = Path(work) / "candidate.png"
            composed.save(candidate, format="PNG", icc_profile=profile)
            with Image.open(candidate) as saved:
                if saved.crop(box).tobytes() != original:
                    raise ValueError("Saved pixels differ from input crop")
            # Publish only the validated file, without replacing an existing output.
            os.link(candidate, output)
    return {"layout_sha256": digest(layout), "crop_sha256": digest(crop),
            "output_sha256": digest(output), "box_xyxy": box,
            "decoded_crop_rgb_sha256": hashlib.sha256(original).hexdigest()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("layout", "crop", "output"):
        parser.add_argument(name, type=Path)
    for name in ("x", "y"):
        parser.add_argument(name, type=int)
    print(json.dumps(insert(**vars(parser.parse_args())), indent=2))
