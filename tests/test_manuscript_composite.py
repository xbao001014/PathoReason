from PIL import Image, ImageDraw
import pytest

from pathoreason.manuscript_composite import verify_component


def test_component_reuse_detects_lost_method_labels_but_allows_footer_edits(tmp_path):
    source = Image.new('RGB', (80, 60), 'white')
    ImageDraw.Draw(source).rectangle((10, 10, 20, 20), fill='black')
    source.save(tmp_path/'source.png')
    target = Image.new('RGB', (120, 100), 'white')
    target.paste(source, (20, 10))
    ImageDraw.Draw(target).rectangle((5, 85, 115, 90), fill='blue')
    target.save(tmp_path/'target.png')
    args = (tmp_path/'source.png', tmp_path/'target.png', [0, 0, 80, 60], [20, 10, 100, 70])
    result = verify_component(*args)
    assert result['status'] == 'matched'
    assert result['visual_or_scientific_approval'] is False
    ImageDraw.Draw(target).rectangle((30, 20, 40, 30), fill='white')
    target.save(tmp_path/'target.png')
    changed = verify_component(*args)
    assert changed['status'] == 'changed' and changed['changed_pixels'] == 121


def test_component_checks_declared_transform_and_bounds(tmp_path):
    source = Image.new('RGBA', (20, 20), (0, 0, 0, 0))
    ImageDraw.Draw(source).rectangle((5, 5, 10, 10), fill='red')
    source.save(tmp_path/'source.png')
    target = Image.new('RGB', (60, 60), 'white')
    normalized = Image.new('RGBA', source.size, 'white')
    normalized.alpha_composite(source)
    target.paste(normalized.convert('RGB').resize((40, 40), Image.Resampling.NEAREST), (10, 10))
    target.save(tmp_path/'target.png')
    result = verify_component(tmp_path/'source.png', tmp_path/'target.png',
                              [0, 0, 20, 20], [10, 10, 50, 50], 'nearest')
    assert result['status'] == 'matched'
    with pytest.raises(ValueError, match='box_outside'):
        verify_component(tmp_path/'source.png', tmp_path/'target.png',
                         [-1, 0, 20, 20], [10, 10, 50, 50])
