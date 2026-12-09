"""Trusted study context identifies the current review resource after refresh."""
import copy
import hashlib
from types import SimpleNamespace

from pathoreason import formal


def test_review_reference_version_changes_without_mutating_study(tmp_path, monkeypatch):
    reference=tmp_path/'skills/baseline-comparison-writing/references/source-to-display-review.md'
    reference.parent.mkdir(parents=True)
    reference.write_text('First isolated review-resource version.\n')
    scope=reference.with_name('research-to-paper-scope.md')
    scope.write_text('First isolated research-scope version.\n')
    monkeypatch.setattr(formal,'ROOT',tmp_path)
    record={'workspace':str(tmp_path/'study'),'budget':{'max_turns':7,'max_wall_seconds':900}}
    project={'id':'synthetic_study','title':'Synthetic comparison','objective':'Assess existing evidence','revision':2}
    before=copy.deepcopy((record,project))
    # Render already-supplied study context without constructing a database store.
    service=SimpleNamespace(s=SimpleNamespace(config={},data=tmp_path/'data'))
    first=formal.Formal.instructions(service,project['id'],record,project)
    first_hash=hashlib.sha256(reference.read_bytes()).hexdigest()
    assert str(reference) in first and first_hash in first
    scope_hash=hashlib.sha256(scope.read_bytes()).hexdigest()
    assert str(scope) in first and scope_hash in first

    reference.write_text('Second isolated review-resource version.\n')
    second_hash=hashlib.sha256(reference.read_bytes()).hexdigest()
    second=formal.Formal.instructions(service,project['id'],record,project)
    assert first_hash!=second_hash
    assert str(reference) in second and second_hash in second and first_hash not in second
    assert (record,project)==before
    scope.write_text('Updated research-scope version.\n')
    third=formal.Formal.instructions(service,project['id'],record,project)
    assert hashlib.sha256(scope.read_bytes()).hexdigest() in third
    assert scope_hash not in third
    assert (record,project)==before
