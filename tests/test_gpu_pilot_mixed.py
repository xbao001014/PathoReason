"""Fit/evaluate parents use train-only resource pilots without changing science."""
import copy
import json
from pathlib import Path

import pytest

from test_p1_service import fixture
from test_training_executor import environment,approve
from test_training_attempt_windows import no_dispatch
from test_gpu_pilot import pilot_fixture,report_for
from pathoreason.training_contracts import TrainingPlan,TrainingBudget
from pathoreason.training_gpu_pilot import prepare_pilot,freeze_pilot
from pathoreason.training_files import file_digest


def mixed_parent(fixture,environment):
    s,p,cid,parent,body=pilot_fixture(fixture,environment)
    sealed=Path(p.workspace)/'sealed-evaluation-only.pt';sealed.write_bytes(b'synthetic held-out feature')
    raw=parent.plan.model_dump();raw['evaluation']='independent_holdout'
    raw['inputs'].append(dict(id='sealed-evaluation',path=str(sealed),sha256=file_digest(sealed),role='sealed',subject_id='held-out-subject',prior_test_exposures=0))
    raw['units'].append(dict(id='evaluate-sealed',label='Held-out evaluation',phase='evaluate',entrypoint='runner.py',
        input_ids=['sealed-evaluation'],depends_on=['unit_0'],output_files=['result.json']))
    parent=s.training.prepare(p.project_id,cid,body.model_copy(update={'experiment_id':parent.id,'expected_revision':parent.revision,'plan':TrainingPlan.model_validate(raw)}),{'kind':'engineering_fixture'})
    return s,p,cid,parent,body


def test_mixed_parent_pilot_keeps_full_parent_and_excludes_held_out_features(fixture,environment):
    s,p,cid,parent,body=mixed_parent(fixture,environment)
    plan=parent.plan.model_dump()
    child=prepare_pilot(s.training,p.project_id,cid,body.model_copy(update={'experiment_id':parent.id,'expected_revision':parent.revision}),{})
    assert child.plan.evaluation=='development_only'
    assert [u.id for u in child.plan.units]==['unit_0']
    assert all(u.phase=='fit' and not u.depends_on for u in child.plan.units)
    assert 'sealed-evaluation' not in {x.id for x in child.plan.inputs}
    assert all(x.role=='development' for x in child.plan.inputs)
    assert child.plan.units[0].parameters==parent.plan.units[0].parameters
    assert s.training.view(parent.id).plan.model_dump()==plan
    assert not child.authorized and child.budget is None and not child.attempts
    assert not s.training.view(parent.id).authorized


def test_mixed_parent_freeze_matches_only_fit_subset_and_keeps_budget_gate(fixture,environment,monkeypatch):
    s,p,cid,parent,body=mixed_parent(fixture,environment);no_dispatch(s,monkeypatch)
    child=prepare_pilot(s.training,p.project_id,cid,body.model_copy(update={'experiment_id':parent.id,'expected_revision':parent.revision}),{})
    b=TrainingBudget(max_wall_seconds=60.,max_gpu_seconds=60.,max_unit_seconds=30.,max_attempts_per_unit=2)
    approve(s,cid,child,b)
    with s.training.account.db() as db:
        raw=s.training.account.get(db,child.id);raw.update(status='running',run_id='synthetic-mixed-pilot');s.training.account.save(db,raw)
    unit=child.plan.units[0].model_dump();out=s.data/'mixed-pilot-report';out.mkdir()
    (out/'gpu-pilot.json').write_text(json.dumps(report_for(child.plan.gpu_pilot.model_dump(),unit,child.plan.snapshot_id)))
    attempt=s.training.account.begin(child.id,'synthetic-mixed-pilot',unit,str(out))
    s.training.account.finish(child.id,attempt['id'],1.,'completed',files={'gpu-pilot.json':file_digest(out/'gpu-pilot.json')})
    s.training.account.state(child.id,'synthetic-mixed-pilot','completed')
    parent=s.training.view(parent.id)
    result=freeze_pilot(s.training,p.project_id,cid,body.model_copy(update={'experiment_id':parent.id,'expected_revision':parent.revision}),{})
    assert result.approval_ready and result.gpu_pilot_status['ready']
    assert result.plan.units==parent.plan.units and result.plan.inputs==parent.plan.inputs
    assert set(result.plan.execution_profiles)=={'unit_0'}
    assert not result.authorized and result.budget is None and not result.attempts


def test_invalid_legacy_evaluate_only_parent_cannot_create_a_resource_pilot(fixture,environment):
    s,p,cid,parent,body=mixed_parent(fixture,environment)
    with s.training.account.db() as db:
        legacy=s.training.account.get(db,parent.id)
        legacy['plan']['units']=[legacy['plan']['units'][-1]]
        legacy['plan']['units'][0]['depends_on']=[]
        s.training.account.save(db,legacy)
    with pytest.raises(ValueError,match='gpu_pilot_fit_required'):
        prepare_pilot(s.training,p.project_id,cid,body.model_copy(update={'experiment_id':parent.id,'expected_revision':parent.revision}),{})
