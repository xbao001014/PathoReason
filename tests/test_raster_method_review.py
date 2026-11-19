from hashlib import sha256
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import zlib

import pytest
from test_manuscript_semantics import packet
from pathoreason.manuscript_figures import check_figures
from pathoreason.manuscript_visual_review import (
    REVIEW_SCHEMA, REQUEST_SCHEMA, HOST, PROTOCOL_VERSION, attest, host_key,
)

KEY = b"test-host-key"


@pytest.fixture(autouse=True)
def _host_key(monkeypatch):
    monkeypatch.setattr("pathoreason.manuscript_visual_review.host_key", lambda *a, **k: KEY)


def png(width=300, height=200):
    def chunk(kind, payload):
        return len(payload).to_bytes(4, 'big') + kind + payload + zlib.crc32(kind + payload).to_bytes(4, 'big')
    rows = (b'\0' + b'\xff\xff\xff' * width) * height
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b'')


def _observed_label(name, label):
    # Emit a realistic blind-read label; the canonical label is used verbatim,
    # so dimension transitions match by construction for well-formed fixtures.
    return label.replace("\n", " ")


def _observations(graph):
    nodes = []
    for name, node in graph["nodes"].items():
        nodes.append({"id": "n_%s" % name, "label": _observed_label(name, node["label"]),
                      "center": [20, 30]})
    edges = []
    for e in graph["edges"]:
        edges.append({"id": "e_%s_%s" % (e["from"], e["to"]),
                      "from_label": "n_%s" % e["from"], "to_label": "n_%s" % e["to"],
                      "from_point": [20, 30], "to_point": [100, 120]})
    return {"nodes": nodes, "edges": edges, "uncertain": []}


def _comparison(graph):
    nodes = {name: {"status": "passed", "observation_id": "n_%s" % name,
                    "finding": "observed node %s" % name} for name in graph["nodes"]}
    edges = [{**{k: e[k] for k in ("from", "to")},
              "status": "passed", "observation_id": "e_%s_%s" % (e["from"], e["to"]),
              "finding": "observed arrow", "from_point": [20, 30], "to_point": [100, 120]}
             for e in graph["edges"]]
    return {"nodes": nodes, "edges": edges, "unresolved": []}


def _review(graph, image, graph_ref, prompt_sha):
    review = {'schema_version': REVIEW_SCHEMA, 'status': 'passed', 'review_method': 'multimodal',
              'reviewer': 'isolated vision fixture', 'vision_capability': 'multimodal',
              'protocol': PROTOCOL_VERSION, 'nonce': 'n0nce-0123456789abcdef',
              'review_session_id': 'vis_review_0001',
              'image_sha256': image['sha256'], 'graph_sha256': graph_ref['sha256'],
              'prompt_sha256': prompt_sha, 'image_dimensions': [300, 200],
              'observations': _observations(graph), 'comparison': _comparison(graph),
              'caption_status': 'passed'}
    review['host_attestation'] = attest(review, KEY)
    return review


def _request(image_sha256, graph_sha256, prompt_sha256):
    return {'schema_version': REQUEST_SCHEMA, 'host': HOST, 'protocol': PROTOCOL_VERSION,
            'nonce': 'n0nce-0123456789abcdef', 'review_session_id': 'vis_review_0001',
            'bound': {'image_sha256': image_sha256, 'graph_sha256': graph_sha256,
                      'prompt_sha256': prompt_sha256},
            'model': 'deepseek-direct/deepseek-flash', 'vision_capability': 'multimodal',
            'context_version': 'isolated-fresh-session/1',
            'drafting_conversation': 'conv_draft_0001', 'drafting_turn': 'turn_draft_0001'}


def raster_packet(packet):
    root, ref, spec, manifest, body, put, _ = packet
    graph = spec['graph']
    image = put('manuscript/method.png', png())
    prompt = '扁平矢量风格，白底。\n' + 'semantic brief'
    prompt_sha = sha256(prompt.encode()).hexdigest()
    receipt = put('manuscript/candidate.json', {'schema': 'method-figure-candidate/1.0',
                  'status': 'pending_review', 'sha256': image['sha256'], 'image': 'method.png', 'prompt': prompt})
    figure = manifest['figures'][0]
    figure.update(kind='illustration', file=image['path'], sha256=image['sha256'], generation=receipt)
    review = _review(graph, image, figure['diagram'], prompt_sha)
    figure['visual_review'] = put('manuscript/visual-review.json', review)
    figure['review_request'] = put('manuscript/review-request.json',
                                   _request(image['sha256'], figure['diagram']['sha256'], prompt_sha))
    body = body.replace('](figure.svg)', '](method.png)')
    return root, ref, manifest, body, review, put


def validate(candidate):
    root, ref, manifest, body, _, _ = candidate
    return check_figures(root, 'manuscript/draft.md', body.encode(), manifest, semantic_contract=ref)


def test_generated_original_png_passes_semantic_gate_without_svg(packet):
    report = validate(raster_packet(packet))
    assert report['semantics']['mode'] == 'instance'
    assert report['figures'][0]['file'].endswith('.png')
    assert report['figures'][0]['diagram_edges'] == 24


@pytest.mark.parametrize('damage,error', [
    ('missing_edge', 'raster_visual_edge_coverage'),
    ('missing_node', 'raster_visual_node_coverage'),
    ('wrong_image', 'raster_visual_review_version_mismatch'),
    ('wrong_graph', 'raster_visual_review_version_mismatch'),
    ('outside_point', 'raster_visual_endpoint_outside_image'),
    ('unresolved_edge', 'raster_visual_edge_unresolved'),
])
def test_incomplete_or_stale_visual_reviews_are_blocked(packet, damage, error):
    candidate = raster_packet(packet)
    root, ref, manifest, body, review, put = candidate
    if damage == 'missing_edge':
        review['comparison']['edges'].pop()
    if damage == 'missing_node':
        review['comparison']['nodes'].pop('query')
    if damage == 'wrong_image':
        review['image_sha256'] = '0' * 64
    if damage == 'wrong_graph':
        review['graph_sha256'] = '0' * 64
    if damage == 'outside_point':
        review['comparison']['edges'][0]['to_point'] = [400, 100]
    if damage == 'unresolved_edge':
        review['comparison']['edges'][0]['status'] = 'blocked'
    review['host_attestation'] = attest(review, KEY)
    manifest['figures'][0]['visual_review'] = put('manuscript/changed-review.json', review)
    with pytest.raises(ValueError, match=error):
        validate(candidate)


def test_generation_receipt_must_bind_actual_original(packet):
    candidate = raster_packet(packet)
    root, _, manifest, _, _, put = candidate
    manifest['figures'][0]['generation'] = put('manuscript/stale-generation.json',
                                               {'status': 'pending_review', 'sha256': '0' * 64})
    with pytest.raises(ValueError, match='raster_generation_image_mismatch'):
        validate(candidate)


def test_self_authored_v1_review_is_blocked(packet):
    candidate = raster_packet(packet)
    root, ref, manifest, body, review, put = candidate
    forged = {'schema_version': 'pathoreason.raster-method-review/1', 'status': 'passed',
              'review_method': 'multimodal', 'reviewer': 'OpenCode deepseek-flash vision',
              'image_sha256': review['image_sha256'], 'graph_sha256': review['graph_sha256'],
              'image_dimensions': [300, 200],
              'nodes': {n: {'status': 'passed', 'finding': 'x'} for n in review['comparison']['nodes']},
              'edges': [{'from': e['from'], 'to': e['to'], 'status': 'passed',
                         'finding': 'x', 'from_point': [20, 30], 'to_point': [100, 120]}
                        for e in review['comparison']['edges']],
              'caption_status': 'passed'}
    manifest['figures'][0]['visual_review'] = put('manuscript/forged.json', forged)
    with pytest.raises(ValueError, match='raster_visual_review_required'):
        validate(candidate)


def test_tampered_status_or_coordinates_invalidates_signature(packet):
    candidate = raster_packet(packet)
    root, ref, manifest, body, review, put = candidate
    review['comparison']['edges'][0]['to_point'] = [130, 150]
    # signature not recomputed -> must be rejected
    manifest['figures'][0]['visual_review'] = put('manuscript/tampered.json', review)
    with pytest.raises(ValueError, match='visual_review_attestation_invalid'):
        validate(candidate)


def test_comparison_cannot_invent_unobserved_edge(packet):
    candidate = raster_packet(packet)
    root, ref, manifest, body, review, put = candidate
    # Blind read dropped the fill edge observation; comparison still claims it passed.
    dropped = review['comparison']['edges'][0]
    del review['observations']['edges'][0]
    review['host_attestation'] = attest(review, KEY)
    manifest['figures'][0]['visual_review'] = put('manuscript/invented.json', review)
    with pytest.raises(ValueError, match='raster_visual_edge_observation_unbound'):
        validate(candidate)


def test_comparison_cannot_flip_edge_direction(packet):
    candidate = raster_packet(packet)
    root, ref, manifest, body, review, put = candidate
    edge = review['comparison']['edges'][0]
    obs = next(o for o in review['observations']['edges'] if o['id'] == edge['observation_id'])
    obs['from_label'], obs['to_label'] = obs['to_label'], obs['from_label']
    review['host_attestation'] = attest(review, KEY)
    manifest['figures'][0]['visual_review'] = put('manuscript/flipped.json', review)
    with pytest.raises(ValueError, match='raster_visual_edge_direction_mismatch'):
        validate(candidate)


def test_misread_up_projection_dimension_is_blocked(packet):
    candidate = raster_packet(packet)
    root, ref, manifest, body, review, put = candidate
    # The known counter-example: up projection observed with the wrong output
    # dimension (16->512 read as 16->513) must not pass the comparison.
    for obs in review['observations']['nodes']:
        if obs['id'] == 'n_project':
            obs['label'] = re.sub(r"16 -> \d+", "16 -> 513", obs['label'])
    review['host_attestation'] = attest(review, KEY)
    manifest['figures'][0]['visual_review'] = put('manuscript/1556.json', review)
    with pytest.raises(ValueError, match='raster_visual_node_dimension_mismatch'):
        validate(candidate)


def test_dimension_mismatch_reports_actual_and_expected(packet):
    candidate = raster_packet(packet)
    root, ref, manifest, body, review, put = candidate
    for obs in review['observations']['nodes']:
        if obs['id'] == 'n_project':
            obs['label'] = re.sub(r"16 -> \d+", "16 -> 1556", obs['label'])
    review['host_attestation'] = attest(review, KEY)
    manifest['figures'][0]['visual_review'] = put('manuscript/diagnostic.json', review)
    with pytest.raises(ValueError) as excinfo:
        validate(candidate)
    message = str(excinfo.value)
    assert 'observed dimensions 16->1556' in message
    assert 'expected one of 16->512' in message


@pytest.mark.parametrize('separator,unit', [
    (' ', '维'), (' ', '维度'), ('', '维'), ('', '维度'),
])
def test_chinese_dimension_unit_is_equivalent(packet, separator, unit):
    candidate = raster_packet(packet)
    root, ref, manifest, body, review, put = candidate
    for obs in review['observations']['nodes']:
        if obs['id'] == 'n_features':
            obs['label'] = 'Input bag X\n512%s%s' % (separator, unit)
    review['host_attestation'] = attest(review, KEY)
    manifest['figures'][0]['visual_review'] = put('manuscript/chinese-units.json', review)
    report = validate(candidate)
    assert report['figures'][0]['diagram_edges'] == 24


@pytest.mark.parametrize('width', ['1536', '156'])
def test_chinese_dimension_wrong_value_still_blocks(packet, width):
    candidate = raster_packet(packet)
    root, ref, manifest, body, review, put = candidate
    for obs in review['observations']['nodes']:
        if obs['id'] == 'n_features':
            obs['label'] = 'Input bag X\n%s 维' % width
    review['host_attestation'] = attest(review, KEY)
    manifest['figures'][0]['visual_review'] = put('manuscript/chinese-misread.json', review)
    with pytest.raises(ValueError) as excinfo:
        validate(candidate)
    message = str(excinfo.value)
    assert 'raster_visual_node_dimension_mismatch: features' in message
    assert 'observed dimensions %s' % width in message


def test_unaccounted_extra_edge_is_blocked(packet):
    candidate = raster_packet(packet)
    root, ref, manifest, body, review, put = candidate
    # A spurious Add->output arrow the blind read saw but comparison ignored.
    review['observations']['edges'].append({
        "id": "e_add_output", "from_label": "n_add", "to_label": "n_output",
        "from_point": [20, 30], "to_point": [100, 120]})
    review['host_attestation'] = attest(review, KEY)
    manifest['figures'][0]['visual_review'] = put('manuscript/extra-edge.json', review)
    with pytest.raises(ValueError, match='raster_visual_edge_unaccounted'):
        validate(candidate)


def test_endpoint_not_observed_is_blocked(packet):
    candidate = raster_packet(packet)
    root, ref, manifest, body, review, put = candidate
    # Comparison claims an endpoint that the observation did not record (blank space).
    edge = review['comparison']['edges'][0]
    edge['to_point'] = [250, 180]
    review['host_attestation'] = attest(review, KEY)
    manifest['figures'][0]['visual_review'] = put('manuscript/blank-endpoint.json', review)
    with pytest.raises(ValueError, match='raster_visual_endpoint_not_observed'):
        validate(candidate)


def test_unresolved_issues_block(packet):
    candidate = raster_packet(packet)
    root, ref, manifest, body, review, put = candidate
    review['comparison']['unresolved'] = ['a missing arrow the model could not confirm']
    review['host_attestation'] = attest(review, KEY)
    manifest['figures'][0]['visual_review'] = put('manuscript/unresolved.json', review)
    with pytest.raises(ValueError, match='raster_visual_unresolved_issues'):
        validate(candidate)


def test_svg_cli_requires_explicit_enablement(tmp_path):
    repo = Path(__file__).resolve().parents[1]
    cli = repo / 'scripts/manuscript_figures.py'
    command = [sys.executable, str(cli), 'diagram', '--graph', str(tmp_path / 'missing.json'),
               '--svg', str(tmp_path / 'diagram.svg')]
    process = subprocess.run(command, text=True, capture_output=True)
    assert process.returncode == 1
    assert 'svg_generation_requires_explicit_opt_in' in process.stdout
    assert not (tmp_path / 'diagram.svg').exists()
