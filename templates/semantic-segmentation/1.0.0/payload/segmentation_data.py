"""Pixel-aligned semantic masks and evaluation for pathology region annotations.

Unannotated tissue remains ignored unless a reviewed exhaustive area and its
background class are explicitly supplied. No WSI or patient file is changed.
Heavy image/geometry dependencies are imported only when this adapter is used.
"""
from __future__ import annotations

import json
import math
from pathlib import Path


def validate_classes(classes: dict[str, int], ignore_index=255):
    if (ignore_index != 255 or type(ignore_index) is not int or
            not 2 <= len(classes) <= 128 or
            any(not isinstance(k,str) or not k.strip() or type(v) is not int for k,v in classes.items()) or
            len(set(classes.values())) != len(classes)):
        raise ValueError('segmentation_class_mapping_invalid')
    if set(classes.values()) != set(range(len(classes))) or ignore_index in classes.values():
        raise ValueError('segmentation_class_ids_must_be_contiguous')


def annotation_geometries(document: dict, classes: dict[str, int]):
    from shapely.geometry import shape
    validate_classes(classes)
    if document.get('type') == 'FeatureCollection':
        features = document['features']
    elif document.get('type') == 'Feature':
        features = [document]
    else:
        raise ValueError('geojson_features_required')
    result = []
    for feature in features:
        properties = feature.get('properties') or {}
        classification = properties.get('classification')
        label = classification.get('name') if isinstance(classification, dict) else classification
        if label not in classes:
            raise ValueError('annotation_class_not_mapped:' + str(label))
        geometry = shape(feature['geometry'])
        if geometry.geom_type not in ('Polygon', 'MultiPolygon') or not geometry.is_valid or geometry.is_empty:
            raise ValueError('annotation_polygon_invalid')
        if not all(math.isfinite(x) for x in geometry.bounds):
            raise ValueError('annotation_coordinates_invalid')
        result.append((label, geometry))
    return result


def rasterize_annotations(document: dict, classes: dict[str, int], *, x: float, y: float,
                          width: int, height: int, downsample: float,
                          ignore_index=255, overlap_priority: list[str] | None = None,
                          reviewed_region: dict | None = None, background_class: str | None = None):
    """Sample polygon membership at output pixel centers, in level-0 coordinates."""
    import numpy as np
    from shapely import intersects_xy
    from shapely.geometry import shape
    validate_classes(classes, ignore_index)
    if type(width) is not int or type(height) is not int or not 1 <= width <= 4096 or not 1 <= height <= 4096:
        raise ValueError('tile_dimensions_invalid')
    if not all(type(v) in (int, float) and math.isfinite(v) for v in (x, y, downsample)) or downsample <= 0 or x < 0 or y < 0:
        raise ValueError('tile_transform_invalid')
    if overlap_priority is not None and (set(overlap_priority) != set(classes) or len(overlap_priority) != len(classes)):
        raise ValueError('explicit_priority_for_all_classes_required')
    if (reviewed_region is None) != (background_class is None):
        raise ValueError('exhaustive_region_and_background_must_be_paired')
    if background_class is not None and background_class not in classes:
        raise ValueError('background_class_not_mapped')
    xx, yy = np.meshgrid(x + (np.arange(width) + .5) * downsample,
                         y + (np.arange(height) + .5) * downsample)
    mask = np.full((height, width), ignore_index, dtype=np.uint8)
    reviewed = None
    if reviewed_region is not None:
        geometry = shape(reviewed_region)
        if not geometry.is_valid or geometry.is_empty or geometry.geom_type not in ('Polygon', 'MultiPolygon'):
            raise ValueError('reviewed_region_invalid')
        reviewed = intersects_xy(geometry, xx, yy)
        mask[reviewed] = classes[background_class]
    geometries = annotation_geometries(document, classes)
    if overlap_priority is not None:
        geometries.sort(key=lambda item: overlap_priority.index(item[0]))
    annotation_owner = np.full(mask.shape, ignore_index, dtype=np.uint8)
    for label, geometry in geometries:
        hits = intersects_xy(geometry, xx, yy)
        if reviewed is not None:
            hits &= reviewed
        conflict = hits & (annotation_owner != ignore_index) & (annotation_owner != classes[label])
        if conflict.any() and overlap_priority is None:
            raise ValueError('overlapping_classes_require_explicit_priority')
        mask[hits] = classes[label]
        annotation_owner[hits] = classes[label]
    return mask


def semantic_metrics(target, prediction, num_classes: int, ignore_index=255) -> dict:
    import numpy as np
    target, prediction = np.asarray(target), np.asarray(prediction)
    if target.shape != prediction.shape or target.ndim != 2 or not 2 <= num_classes <= 128:
        raise ValueError('segmentation_metric_shape_invalid')
    if not np.issubdtype(target.dtype, np.integer) or not np.issubdtype(prediction.dtype, np.integer):
        raise ValueError('segmentation_metric_integer_labels_required')
    valid = target != ignore_index
    actual, predicted = target[valid], prediction[valid]
    if np.any((actual < 0) | (actual >= num_classes)) or np.any((predicted < 0) | (predicted >= num_classes)):
        raise ValueError('segmentation_metric_label_out_of_range')
    confusion = np.bincount(actual * num_classes + predicted, minlength=num_classes**2).reshape(num_classes, num_classes)
    per_class = []
    for k in range(num_classes):
        tp = int(confusion[k, k]); actual_count = int(confusion[k, :].sum()); predicted_count = int(confusion[:, k].sum())
        denominator = actual_count + predicted_count
        union = denominator - tp
        per_class.append({'class_id': k, 'dice': 2 * tp / denominator if denominator else None,
                          'iou': tp / union if union else None, 'target_pixels': actual_count,
                          'predicted_pixels': predicted_count})
    dice = [v['dice'] for v in per_class if v['dice'] is not None]
    return {'schema_version': 'pathoreason.semantic-metrics/1', 'per_class': per_class,
            'macro_dice': sum(dice) / len(dice) if dice else None,
            'annotated_pixels': int(valid.sum()), 'total_pixels': int(target.size),
            'annotated_pixel_coverage': float(valid.mean()), 'confusion_matrix': confusion.tolist()}


def read_rgb_tile(path, *, x, y, width, height, downsample):
    """Read at a declared scale, preserving the exact level-0 tile transform."""
    from PIL import Image
    path = Path(path)
    if path.suffix.lower() in ('.svs', '.ndpi', '.mrxs', '.scn'):
        import openslide
        with openslide.OpenSlide(str(path)) as slide:
            level = slide.get_best_level_for_downsample(downsample)
            scale = slide.level_downsamples[level]
            size = (math.ceil(width * downsample / scale), math.ceil(height * downsample / scale))
            image = slide.read_region((int(x), int(y)), level, size).convert('RGB')
            return image.resize((width, height), Image.Resampling.BILINEAR)
    with Image.open(path) as image:
        region = image.convert('RGB').crop((x, y, x + width * downsample, y + height * downsample))
        return region.resize((width, height), Image.Resampling.BILINEAR)


def validate_segmentation_manifest(document: dict):
    if document.get('schema_version') != 'pathoreason.segmentation-dataset/1':
        raise ValueError('segmentation_dataset_schema_required')
    validate_classes(document['classes'], document.get('ignore_index', 255))
    records = document.get('tiles')
    if not isinstance(records, list) or not records:
        raise ValueError('segmentation_tiles_required')
    subjects, slides, ids = {}, {}, set()
    for row in records:
        if not row.get('subject_id') or not row.get('slide_id') or not row.get('id') or row['id'] in ids:
            raise ValueError('segmentation_tile_identity_invalid')
        ids.add(row['id'])
        split = row.get('split')
        if split not in ('train', 'val', 'test'):
            raise ValueError('segmentation_split_invalid')
        if row['subject_id'] in subjects and subjects[row['subject_id']] != split:
            raise ValueError('segmentation_patient_split_leakage')
        subjects[row['subject_id']] = split
        if row['slide_id'] in slides and slides[row['slide_id']] != row['subject_id']:
            raise ValueError('segmentation_slide_subject_mapping_changed')
        slides[row['slide_id']] = row['subject_id']
        if not Path(row.get('image_path', '')).is_absolute():
            raise ValueError('segmentation_image_absolute_path_required')
        if bool(row.get('mask_path')) == bool(row.get('annotation_path')):
            raise ValueError('one_segmentation_label_source_required')
        if not Path(row.get('mask_path') or row.get('annotation_path')).is_absolute():
            raise ValueError('segmentation_label_absolute_path_required')
        if row.get('annotation_path') and not all(k in row for k in ('x', 'y', 'width', 'height', 'downsample')):
            raise ValueError('segmentation_tile_transform_required')
    return document


def load_tile(row: dict, manifest: dict):
    import numpy as np
    from PIL import Image
    if row.get('annotation_path'):
        transform = {k: row[k] for k in ('x', 'y', 'width', 'height', 'downsample')}
        with open(row['annotation_path'], encoding='utf-8') as f:
            document = json.load(f)
        mask = rasterize_annotations(document, manifest['classes'], **transform,
                                     ignore_index=manifest.get('ignore_index', 255),
                                     overlap_priority=manifest.get('overlap_priority'),
                                     reviewed_region=row.get('reviewed_region'),
                                     background_class=row.get('background_class'))
        image = read_rgb_tile(row['image_path'], **transform)
    else:
        with Image.open(row['image_path']) as f:
            image = f.convert('RGB')
        with Image.open(row['mask_path']) as f:
            mask = np.asarray(f).copy()
    if mask.ndim != 2 or image.size != (mask.shape[1], mask.shape[0]):
        raise ValueError('segmentation_image_mask_misaligned')
    if not np.issubdtype(mask.dtype,np.integer) or np.any(
            (mask != manifest.get('ignore_index',255)) & ((mask < 0) | (mask >= len(manifest['classes'])))):
        raise ValueError('segmentation_mask_class_invalid')
    return image, mask
