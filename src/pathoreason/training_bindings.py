"""Resolve explicit unit inputs without importing or executing research code."""
import ast
import hashlib
from pathlib import Path


def resolve_split_input(manifest):
    """Shared by preparation and task-local entrypoints; never infer an ID."""
    identity = manifest.get('split_input_id')
    if not isinstance(identity, str) or not identity:
        raise ValueError('training_split_input_required')
    matches = [f for f in manifest.get('files', []) if f['id'] == identity]
    if len(matches) != 1:
        raise ValueError('training_split_input_not_bound:' + identity)
    record = matches[0]
    if Path(record['path']).suffix.lower() != '.csv':
        raise ValueError('training_split_input_must_be_csv:' + identity)
    if manifest.get('phase') == 'fit' and record['role'] != 'development':
        raise ValueError('training_split_input_sealed_in_fit')
    return record


def _id_prefix_selector(node):
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr in {'startswith', 'endswith'}):
        return False
    for child in ast.walk(node.func.value):
        if (isinstance(child, ast.Call) and isinstance(child.func, ast.Attribute)
                and child.func.attr == 'get' and child.args
                and isinstance(child.args[0], ast.Constant) and child.args[0].value == 'id'):
            return True
        if (isinstance(child, ast.Subscript) and isinstance(child.slice, ast.Constant)
                and child.slice.value == 'id'):
            return True
    return False


def preflight_bindings(plan, source):
    """Resolve declarations and reject brittle ID-prefix selection in entrypoints.

    This is static/input resolution, not execution or scientific approval.
    Arbitrary task behavior still requires independent task checks.
    """
    inputs = {f['id']: f for f in plan['inputs']}
    parsed = {}; units = []
    for unit in plan['units']:
        entry = unit['entrypoint']
        if entry not in parsed:
            content = (Path(source) / entry).read_bytes()
            tree = ast.parse(content, filename=entry)
            if any(_id_prefix_selector(node) for node in ast.walk(tree)):
                raise ValueError('training_input_id_prefix_selector:' + entry)
            requires = any(isinstance(node, ast.Call) and (
                isinstance(node.func, ast.Name) and node.func.id == 'resolve_split_input'
                or isinstance(node.func, ast.Attribute) and node.func.attr == 'resolve_split_input'
            ) for node in ast.walk(tree))
            parsed[entry] = (hashlib.sha256(content).hexdigest(), requires)
        sha, requires = parsed[entry]
        resolved = None
        if requires or unit.get('split_input_id') is not None:
            resolved = resolve_split_input({**unit, 'files': [inputs[i] for i in unit['input_ids']]})
        units.append({'unit_id': unit['id'], 'entrypoint': entry, 'entrypoint_sha256': sha,
                      'split_input_id': resolved['id'] if resolved else None,
                      'split_sha256': resolved['sha256'] if resolved else None})
    return {'schema': 'training-input-preflight/1', 'status': 'passed',
            'snapshot_id': plan['snapshot_id'], 'units': units}
