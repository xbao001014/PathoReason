import pytest

from pathoreason.manuscript_figures import check_figures
from pathoreason.manuscript_table_arithmetic import difference_findings


def table(gap='−0.140', heading='Validation−test gap', test_heading='Locked-test AUC'):
    return (f'| Model | Validation AUC | {test_heading} | {heading} |\n'
            '|---|---|---|---|\n'
            f'| Example | 0.780 ± 0.010 | 0.640 ± 0.020 | {gap} |\n')


def test_explicit_difference_contradiction_is_caught_by_public_preflight(tmp_path):
    findings = difference_findings(table())
    assert len(findings) == 1
    assert findings[0]['line'] == 3
    assert findings[0]['expected'] == '0.140'
    manifest = {'artifact_ids': [], 'no_figures_reason': 'Text-only fixture.'}
    with pytest.raises(ValueError, match='manuscript_table_arithmetic_mismatch'):
        check_figures(tmp_path, 'manuscript/draft.md', table().encode(), manifest)


@pytest.mark.parametrize('body', [
    table('+0.140'),
    table('−0.140', 'test−Validation difference'),
    table('+0.141'),  # individually rounded source means
    table('−0.140', 'ΔAUC'),  # no declared formula: do not invent an estimator
    table('−14%', 'Validation−test gap'),  # unlike units: do not infer scale
    '```md\n' + table() + '```\n',
    '<!--\n' + table() + '-->\n',
    table('−0.140', test_heading='Validation and test AUC'),  # ambiguous source
])
def test_does_not_overrule_rounded_ambiguous_or_undeclared_results(body):
    assert difference_findings(body) == []


def test_unrelated_hyphens_and_missing_cells_are_not_formulas():
    assert difference_findings('| AUC | Cross-seed SD |\n|---|---|\n| .7 | .02 |') == []
    assert difference_findings(table('NA')) == []


def test_legacy_receipt_verification_does_not_reaudit_unchanged_content(tmp_path):
    # This opt-out is for receipt verification, not for new draft admission.
    manifest = {'artifact_ids': [], 'no_figures_reason': 'Text-only fixture.'}
    report = check_figures(tmp_path, 'manuscript/draft.md', table().encode(), manifest,
                           check_arithmetic=False)
    assert report['status'] == 'passed'
    with pytest.raises(ValueError, match='manuscript_table_arithmetic_mismatch'):
        check_figures(tmp_path, 'manuscript/new.md', table().encode(), manifest)
