"""Typed read-only manuscript preflight: grant, stage, scope and path boundaries."""
import asyncio
import json
from pathlib import Path

import pytest

from test_p1_service import fixture  # noqa: F401
from test_manuscript_review import setup
from pathoreason.manuscript_preflight import ManuscriptPreflightInput


def _input(s, tid, **changes):
    return ManuscriptPreflightInput(turn_id=tid, grant=s.guidance.grant(tid), **changes)


def test_preflight_requires_current_grant_and_manuscript_stage(fixture):
    async def case():
        s, _r, v, cid, tid, _body = await setup(fixture)
        try:
            with pytest.raises(Exception, match='turn_authority_required'):
                s.manuscript_preflight.call(ManuscriptPreflightInput(
                    turn_id=tid, grant='0' * 64, operation='check',
                    manuscript='manuscript/draft.md', manifest='manuscript/manifest.json'))
            # The typed input has no project selector; only the turn's own study
            # boundary is used.
            assert 'project_id' not in ManuscriptPreflightInput.model_fields
        finally:
            await s.close()
    asyncio.run(case())


def test_preflight_check_and_path_boundaries(fixture):
    async def case():
        s, _r, v, cid, tid, _body = await setup(fixture)
        root = Path(v.workspace)
        (root / 'manuscript').mkdir(exist_ok=True)
        (root / 'manuscript/draft.md').write_text('# Draft\n\nText only.\n', encoding='utf-8')
        (root / 'manuscript/manifest.json').write_text(json.dumps({
            'schema_version': 'pathoreason.figure-manifest/2',
            'artifact_ids': [], 'no_figures_reason': 'No figures in this fixture.'}))
        report = s.manuscript_preflight.call(_input(
            s, tid, operation='check', manuscript='manuscript/draft.md',
            manifest='manuscript/manifest.json'))
        assert report['status'] == 'passed'
        assert report['operation'] == 'check'

        for path in ('manuscript/../.env', '/etc/passwd', 'inputs/draft.md',
                     'manuscript/../inputs/results.csv'):
            with pytest.raises(ValueError, match='manuscript_preflight'):
                s.manuscript_preflight.call(_input(
                    s, tid, operation='check', manuscript=path,
                    manifest='manuscript/manifest.json'))
        with pytest.raises(ValueError, match='manuscript_preflight'):
            s.manuscript_preflight.call(_input(
                s, tid, operation='status', output='figures/method-panels-v1'))
        # No project_id is accepted anywhere in the typed input.
        with pytest.raises(Exception):
            ManuscriptPreflightInput(turn_id=tid, grant=s.guidance.grant(tid),
                                     operation='check', project_id=v.project_id)
        await s.close()
    asyncio.run(case())


def test_numeric_uses_manifest_captions_without_reading_incidental_files(
        fixture, monkeypatch):
    import pathoreason.manuscript_preflight as preflight
    from test_manuscript_guard_hardening import _claims, _round_values

    claims = _claims()
    round_values = _round_values()

    async def case():
        s, _r, v, cid, tid, _body = await setup(fixture)
        root = Path(v.workspace)
        (root / 'manuscript').mkdir(exist_ok=True)
        (root / 'manuscript/draft.md').write_text(
            '# T\n\n## 摘要\n\n**结果** 相对 raw 的 rmse 降低为 A 轮 1.83%。\n',
            encoding='utf-8')
        (root / 'manuscript/manifest.json').write_text(json.dumps({
            'schema_version': 'pathoreason.figure-manifest/2', 'artifact_ids': [],
            'figures': [{'caption': '图 1. 补充说明，降低 9.99%。'}]}))
        (root / 'inputs').mkdir(exist_ok=True)
        (root / 'inputs/evidence.json').write_text('{}')
        monkeypatch.setattr(preflight, 'contract_ref', lambda svc, pid: {'path': 'inputs/evidence.json', 'sha256': 'a' * 64})
        monkeypatch.setattr(preflight, 'expected', lambda root_, ref: {'derived': claims, 'caption': '图 1. 方法。'})
        monkeypatch.setattr(preflight, '_raw_round_values', lambda root_, contract, report: round_values)
        result = s.manuscript_preflight.call(_input(
            s, tid, operation='numeric', manuscript='manuscript/draft.md',
            manifest='manuscript/manifest.json'))
        assert result['status'] == 'blocked'
        places = {finding['place'] for finding in result['result']['findings']}
        assert 'abstract' in places and 'caption' in places
        await s.close()
    asyncio.run(case())


def test_preflight_checks_published_figure_path_binding(fixture, monkeypatch):
    from test_manuscript_figures import candidate

    async def case():
        s, _r, v, cid, tid, _body = await setup(fixture)
        root = Path(v.workspace)
        _, manifest, body = candidate(root)
        (root / 'manuscript').mkdir(exist_ok=True)
        (root / 'manuscript/draft.md').write_bytes(body)
        (root / 'manuscript/manifest.json').write_text(json.dumps(manifest))
        monkeypatch.setattr(s.store, 'artifact', lambda aid, pid: {
            'sha256': manifest['figures'][0]['sha256'],
            'source_ref': {'resource_id': 'previous-version/figure.svg'}})
        result = s.manuscript_preflight.call(_input(
            s, tid, operation='check', manuscript='manuscript/draft.md',
            manifest='manuscript/manifest.json'))
        assert result['status'] == 'blocked'
        assert 'figure_registered_file_mismatch' in result['error']
        await s.close()
    asyncio.run(case())
