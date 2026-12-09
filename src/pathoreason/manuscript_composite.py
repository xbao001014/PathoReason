"""Read-only evidence that a composite retained a specified image component.

This is pixel reuse verification, not a visual or scientific approval. It is
useful when a caption/footer edit must preserve an already reviewed method panel.
"""
from hashlib import sha256
from pathlib import Path


def _box(value, size):
    if (len(value) != 4 or any(type(v) is not int for v in value)
            or not (0 <= value[0] < value[2] <= size[0])
            or not (0 <= value[1] < value[3] <= size[1])):
        raise ValueError('composite_box_outside_image')
    return tuple(value)


def _read(path):
    from PIL import Image
    path = Path(path)
    if path.stat().st_size > 32*1024*1024:
        raise ValueError('composite_image_too_large')
    with Image.open(path) as image:
        if image.width*image.height > 40_000_000:
            raise ValueError('composite_image_too_large')
        # White is explicit: transparencies must not silently compare as black.
        rgba = image.convert('RGBA')
        background = Image.new('RGBA', rgba.size, 'white')
        background.alpha_composite(rgba)
        return background.convert('RGB')


def verify_component(source, target, source_box, target_box, resample='lanczos'):
    from PIL import Image, ImageChops
    modes = {'lanczos': Image.Resampling.LANCZOS,
             'nearest': Image.Resampling.NEAREST,
             'bicubic': Image.Resampling.BICUBIC}
    if resample not in modes:
        raise ValueError('composite_resample_invalid')
    original, composite = _read(source), _read(target)
    a, b = _box(source_box, original.size), _box(target_box, composite.size)
    expected = original.crop(a)
    size = (b[2]-b[0], b[3]-b[1])
    if expected.size != size:
        expected = expected.resize(size, modes[resample])
    observed = composite.crop(b)
    channels = ImageChops.difference(expected, observed).split()
    difference = ImageChops.lighter(ImageChops.lighter(channels[0], channels[1]), channels[2])
    changed = size[0]*size[1] - difference.histogram()[0]
    return {'status': 'matched' if changed == 0 else 'changed',
            'scope': 'specified_component_pixels_only',
            'source_sha256': sha256(Path(source).read_bytes()).hexdigest(),
            'target_sha256': sha256(Path(target).read_bytes()).hexdigest(),
            'source_box': list(a), 'target_box': list(b), 'resample': resample,
            'expected_pixels_sha256': sha256(expected.tobytes()).hexdigest(),
            'observed_pixels_sha256': sha256(observed.tobytes()).hexdigest(),
            'changed_pixels': changed,
            'visual_or_scientific_approval': False}
