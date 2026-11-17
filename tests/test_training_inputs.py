import hashlib,json,os
from pathlib import Path
import pytest
from pathoreason.training_files import InputVerifier,validate_input_references,file_digest
from pathoreason.training_inputs import bind_references
from pathoreason.training_contracts import TrainingPlan
from test_p1_service import fixture
from test_training_executor import environment,setup_plan,approve,wait,budget


def entry(path,id='feature',role='development',subject='subject1'):
    return dict(id=id,path=str(path),role=role,subject_id=subject,prior_test_exposures=0)


def with_csv(fixture,environment,script=None,units=1):
    s,r,v,cid,request,task,p,body,op=setup_plan(fixture,environment,script,units)
    root=Path(v.workspace);feature=root/'feature.bin';feature.write_bytes(b'synthetic-feature')
    csv=root/'split.csv';csv.write_text('train_slide_path,train_label\n'+str(feature)+',0\n')
    plan=body.plan.model_dump();plan['inputs']=[{**entry(csv,'csv',subject='cohort'),'sha256':file_digest(csv)}]
    for u in plan['units']:u['input_ids']=['csv']
    return s,v,cid,p,body,plan,feature


def test_prepare_rejects_csv_only_before_registration_and_without_budget_changes(fixture,environment):
    s,v,cid,p,body,plan,_=with_csv(fixture,environment)
    before=s.training.view(p.id).model_dump()
    with pytest.raises(ValueError,match='training_input_reference_not_declared:unit_0:csv:train_slide_path:2'):
        s.training.prepare(v.project_id,cid,body.model_copy(update={'experiment_id':p.id,'expected_revision':p.revision,'plan':TrainingPlan.model_validate(plan)}),{'kind':'fixture'})
    assert s.training.view(p.id).model_dump()==before


def test_expansion_binds_each_unit_to_explicit_records_without_changing_source(fixture,environment):
    s,v,cid,p,body,plan,feature=with_csv(fixture,environment,units=2);before=json.dumps(plan)
    expanded=bind_references(plan,{'csv':[entry(feature)]},[Path(v.workspace)],InputVerifier())
    assert json.dumps(plan)==before
    assert expanded['inputs'][1]['sha256']==file_digest(feature)
    assert all(u['input_ids']==['csv','feature'] for u in expanded['units'])
    updated=s.training.prepare(v.project_id,cid,body.model_copy(update={'experiment_id':p.id,'expected_revision':p.revision,'plan':TrainingPlan.model_validate(expanded)}),{'kind':'fixture'})
    assert not updated.authorized and not updated.attempts and updated.budget==p.budget


def test_expansion_cannot_import_unapproved_roots_or_sealed_files_into_fit(fixture,environment,tmp_path):
    s,v,cid,p,body,plan,feature=with_csv(fixture,environment)
    outside=tmp_path/'elsewhere';outside.write_bytes(b'sealed')
    with pytest.raises(ValueError,match='outside_project'):bind_references(plan,{'csv':[entry(outside)]},[Path(v.workspace)],InputVerifier())
    with pytest.raises(ValueError,match='sealed_input_in_fit'):bind_references(plan,{'csv':[entry(feature,role='sealed')]},[Path(v.workspace)],InputVerifier())
    with pytest.raises(ValueError,match='parent_not_registered'):bind_references(plan,{'missing':[entry(feature)]},[Path(v.workspace)],InputVerifier())
    with pytest.raises(ValueError,match='reference_not_declared'):validate_input_references(plan)


def test_reference_registered_elsewhere_does_not_grant_it_to_this_unit(fixture,environment):
    s,v,cid,p,body,plan,feature=with_csv(fixture,environment)
    plan['inputs'].append({**entry(feature),'sha256':file_digest(feature)})
    with pytest.raises(ValueError,match='reference_not_declared'):validate_input_references(plan)


def test_digest_reuse_checks_inode_ctime_size_and_content(tmp_path):
    p=tmp_path/'bytes';p.write_bytes(b'first');v=InputVerifier(tmp_path/'cache.json');sha=v.verify(p)
    assert v.verify(p,sha)==sha and v.hash_reads==1 and v.cache_hits==1
    v.save();assert (tmp_path/'cache.json').stat().st_mode&0o077==0
    reused=InputVerifier(tmp_path/'cache.json');assert reused.verify(p,sha)==sha and reused.hash_reads==0
    old=p.stat();p.write_bytes(b'other');os.utime(p,ns=(old.st_atime_ns,old.st_mtime_ns))
    with pytest.raises(ValueError,match='training_input_changed'):reused.verify(p,sha)
    p.unlink();p.write_bytes(b'first');assert reused.verify(p,sha)==sha and reused.hash_reads==2


def test_verifier_rejects_links_and_mutation_during_hash(tmp_path,monkeypatch):
    import pathoreason.training_files as module
    p=tmp_path/'bytes';p.write_bytes(b'a');link=tmp_path/'link';link.symlink_to(p)
    with pytest.raises(ValueError,match='links'):InputVerifier().verify(link)
    hard=tmp_path/'hard';os.link(p,hard)
    with pytest.raises(ValueError,match='regular_unlinked'):InputVerifier().verify(p)
    hard.unlink();original=module.file_digest
    def mutate(path,check=None):
        sha=original(path,check);Path(path).write_bytes(b'b');return sha
    monkeypatch.setattr(module,'file_digest',mutate)
    with pytest.raises(ValueError,match='changed_during_read'):InputVerifier().verify(p)


@pytest.mark.parametrize('corruption',['not-json','[]','{"schema":"training-input-digests/1","files":{}}'])
def test_corrupt_cache_is_recomputed_and_wrong_expected_hash_rejected(tmp_path,corruption):
    p=tmp_path/'bytes';p.write_bytes(b'a');cache=tmp_path/'cache';cache.write_text(corruption)
    v=InputVerifier(cache);sha=v.verify(p);assert v.hash_reads==1
    with pytest.raises(ValueError,match='training_input_changed'):v.verify(p,'0'*64)


def test_actual_sandbox_large_manifest_reads_exact_files_without_argv_overflow(fixture,environment):
    script='''import csv,json,os,pathlib
out=pathlib.Path(os.environ['PATHOREASON_OUTPUT_DIR']);spec=json.load(open(os.environ['PATHOREASON_INPUT_MANIFEST']))
parent=next(f for f in spec['files'] if f['id']=='csv');count=0
for row in csv.DictReader(open(parent['path'])):
 p=pathlib.Path(row['train_slide_path']);assert p.read_bytes()==b'synthetic-feature';count+=1
 try:p.write_bytes(b'forbidden');raise AssertionError('input writable')
 except PermissionError:pass
neighbor=pathlib.Path(parent['path']).parent/'not-declared.bin'
try:neighbor.read_bytes();raise AssertionError('undeclared file readable')
except PermissionError:pass
(out/'checkpoint.json').write_text(json.dumps({'files_read':count}))
(out/'result.json').write_text('synthetic')
'''
    s,v,cid,p,body,plan,feature=with_csv(fixture,environment,script,units=2)
    parent=Path(v.workspace);(parent/'not-declared.bin').write_bytes(b'forbidden')
    folder=parent/('long-path-'+'x'*120);folder.mkdir();records=[]
    for i in range(700):
        f=folder/(str(i)+'.bin');f.write_bytes(b'synthetic-feature');records.append(entry(f,'f'+str(i),subject='synthetic_common_subject'))
    csv=parent/'split.csv';csv.write_text('train_slide_path,train_label\n'+''.join(f['path']+',0\n' for f in records));plan['inputs'][0]['sha256']=file_digest(csv)
    plan['input_verification']='sha256_per_run'
    assert len(repr([f['path'] for f in records]))>131072
    expanded=bind_references(plan,{'csv':records},[parent],InputVerifier())
    prepared=s.training.prepare(v.project_id,cid,body.model_copy(update={'experiment_id':p.id,'expected_revision':p.revision,'plan':TrainingPlan.model_validate(expanded)}),{'kind':'fixture'})
    approve(s,cid,prepared,budget(wall=90,unit=30));done=wait(s,p.id,v.project_id,seconds=70)
    assert done.status=='completed',done.model_dump()
    run=s.data/'training/runs'/done.run_id;receipt=json.loads((run/'input-verification.json').read_text())
    assert receipt['full_hash_reads']==701 and receipt['identity_cache_hits']==2103
    for a in done.attempts:
        assert json.loads((Path(a['output'])/'checkpoint.json').read_text())['files_read']==700
        assert a['launch_spec']['read_access_manifest']['file_count']==701
        assert json.loads((Path(a['output'])/'isolation.json').read_text())['shared_read_file_count']==701
    assert not fixture[3].calls


def test_actual_sandbox_permission_failure_has_actionable_code(fixture,environment):
    secret=fixture[0].data/'unregistered';secret.write_text('synthetic')
    s,v,cid,p,body,plan,feature=with_csv(fixture,environment,'open('+repr(str(secret))+').read()\n')
    # The initially prepared fixture has no data inputs; task tries to read outside its scope.
    approve(s,cid,p);done=wait(s,p.id,v.project_id)
    assert done.status=='failed' and done.error=='training_file_access_denied'
    assert 'PermissionError' in (Path(done.attempts[0]['output'])/'worker.log').read_text()


def test_strict_mode_never_reuses_digest_and_fast_mode_changes_reviewed_scope(fixture,environment,tmp_path):
    file=tmp_path/'input';file.write_bytes(b'unchanged');verifier=InputVerifier(reuse=False)
    for _ in range(3):verifier.verify(file)
    assert verifier.hash_reads==3 and verifier.cache_hits==0
    s,r,v,cid,request,task,p,body,_=setup_plan(fixture,environment,units=1)
    assert p.plan.input_verification=='sha256_each_use'
    plan=body.plan.model_dump();plan['input_verification']='sha256_per_run'
    changed=s.training.prepare(v.project_id,cid,body.model_copy(update={'experiment_id':p.id,'expected_revision':p.revision,'plan':TrainingPlan.model_validate(plan)}),{'kind':'fixture'})
    assert changed.scope_digest!=p.scope_digest and not changed.authorized
