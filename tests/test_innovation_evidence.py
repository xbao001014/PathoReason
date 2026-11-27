"""Offline evidence contracts, not tests of an Agent's research ability."""
import copy,json,subprocess,sys
from pathlib import Path
import pytest
from pathoreason.innovation_evidence import FAIRNESS,check_evidence,InnovationEvidence
from pathoreason.research_workbench import InnovationProposal
from test_p1_service import fixture


def example():
    sources=[]
    for id,kind,access in [('paper','primary_paper','full_text'),('implementation','implementation','code'),('check','raw_result','raw'),('receipt','receipt','raw')]:
        sources.append(dict(id=id,location='urn:synthetic:'+id,kind=kind,access=access,locator='synthetic fixture',reading_receipt='synthetic receipt',applicable_conditions=['Synthetic only'],counterevidence=[],unverified=['No actual research verified']))
    coverage=[dict(cell=c,queries=[dict(text='Synthetic search',date='synthetic',receipt='synthetic tool receipt')],source_ids=['paper'],synthesis='Synthetic four-cell example, not a review',contradictions=[],unverified=['External applicability unknown'],status='covered') for c in ['domain_architecture','domain_training_evaluation','ml_architecture','ml_training_evaluation']]
    hypotheses=[dict(id=id,statement='Synthetic explanation '+id,observation_ids=['o1'],competing_ids=[other],missing_evidence=['Independent replication'],discriminator='Matched controlled comparison') for id,other in [('h1','h2'),('h2','h1')]]
    experiment=dict(change='One aggregation operator',fixed=['Same input and protocol'],expected_mechanism='Prediction to discriminate, not established biology',competing_ids=['h2'],controls=[dict(title='Matched reference',question='Does the change separate alternatives?',criterion='Predefined readout differences')],readouts=[dict(name='Synthetic concentration',definition='Predefined summary',source_ref='check',interpretation_limit='Associational, not causality')],success=['Specified within-setting predictive change'],negative=['Specified deterioration'],inconclusive=['Missing units or overlapping predictions'],cost_basis_refs=['receipt'],cost_estimate='Unknown; inspect previous receipts before requesting budget',stopping_conditions=['Budget or information exhausted'])
    priority={k:dict(rating='unknown',basis='Synthetic; evidence required') for k in ['evidence','substantive_difference','falsifiability','data_availability','information_value','cost']}
    candidate=dict(proposal_id='candidate_a',proposal_revision='1',hypothesis_id='h1',mechanism_family='aggregation',novelty='task_adaptation',closest_source_ids=['paper'],substantive_difference='Explicit task adaptation, no originality claim',priority=priority,experiment=experiment,fairness=[dict(dimension=d,baseline='unknown',candidate='unknown',status='unknown',source_ids=[],consequence_and_action='Recover frozen evidence; do not assume equality') for d in sorted(FAIRNESS)],parameterized_mechanism=True,method_checks=[dict(parameter='b',equation='log(mean(exp(b*x)))/b',domain_and_normalization='b>0; normalized by sample count',limit_and_direction='b->0 mean; b->infinity maximum',implementation_source_id='implementation',independent_check_ref='check',status='checked')])
    second=copy.deepcopy(candidate);second.update(proposal_id='candidate_b',mechanism_family='regularization')
    return dict(schema_version='pathoreason.innovation-evidence/1',task_id='task_synthetic',revision='1',mode='ideation',frozen_context_refs=['urn:synthetic:frozen-input-no-execution-authority'],preserved_selected_proposal_ids=[],sources=sources,coverage=coverage,observations=[dict(id='o1',statement='A descriptive single-setting observation',source_ids=['receipt'])],hypotheses=hypotheses,claims=[],candidates=[candidate,second],reviews=[])


def card():
    return dict(schema_version='pathoreason.innovation-proposal/1',proposal_id='candidate_a',task_id='task_synthetic',revision='1',title='Synthetic card',hypothesis='Explicit testable task adaptation',evidence_artifact_ids=['synthetic_companion'])


def test_complete_package_keeps_legacy_card_and_scientific_boundaries():
    raw=example();before=copy.deepcopy(raw);p=card()
    assert InnovationProposal.model_validate(p).decision=='proposed'
    result=check_evidence(raw,[p]);assert raw==before
    assert result['structural_checks_passed'] and result['warnings']
    assert not any(result[k] for k in ['sources_authenticated','scientific_validity_verified','execution_authorized'])
    for field in ['literature','fairness','hypotheses']:
        with pytest.raises(ValueError):InnovationProposal.model_validate({**p,field:[]})


@pytest.mark.parametrize('level,design',[('mechanism','single_split'),('global_optimum','finite_search'),('causal','retention_probe'),('mechanism','resource_pilot')])
def test_prediction_or_resource_evidence_cannot_establish_mechanisms(level,design):
    raw=example();raw['claims']=[dict(id='bad',text='Synthetic unsupported conclusion',level=level,status='supported',design=design,source_ids=['receipt'],limitations=['Limited observed scope'])]
    with pytest.raises(ValueError,match='unsupported_generalization'):check_evidence(raw)
    raw['claims'][0]['status']='hypothesis';assert check_evidence(raw)['structural_checks_passed']


def test_abstract_does_not_count_as_primary_text_or_full_verification():
    raw=example();raw['sources'][0].update(access='abstract',reading_receipt=None,locator=None)
    with pytest.raises(ValueError,match='coverage_requires_primary_reading'):check_evidence(raw)
    for c in raw['coverage']:c.update(status='unresolved',gap_reason='Only abstract retrieved')
    assert len([w for w in check_evidence(raw)['warnings'] if w.startswith('coverage_unresolved')])==4
    raw['claims']=[dict(id='bad',text='Claim of method fidelity',level='observation',status='observed',design='single_split',source_ids=['paper'],requires_full_text=True,limitations=['No original reading'])]
    with pytest.raises(ValueError,match='summary_is_not_full_text_verification'):check_evidence(raw)


@pytest.mark.parametrize('fault,error',[('reading','reading_locator_and_receipt_required'),('competition','unresolved_reference'),('diversity','diversity_or_no_candidate_reason_required'),('fairness','fairness_dimensions_required'),('formula','parameter_law_check_required'),('formula_proof','method_check_evidence_required'),('duplicate','duplicate_identity'),('review','receipt_review_required')])
def test_missing_or_self_certified_deliverables_are_detected(fault,error):
    raw=example()
    if fault=='reading':raw['sources'][0]['reading_receipt']=None
    if fault=='competition':raw['hypotheses']=raw['hypotheses'][:1]
    if fault=='diversity':raw['candidates']=raw['candidates'][:1]
    if fault=='fairness':raw['candidates'][0]['fairness']=[]
    if fault=='formula':raw['candidates'][0]['method_checks']=[]
    if fault=='formula_proof':raw['candidates'][0]['method_checks'][0]['independent_check_ref']=None
    if fault=='duplicate':raw['sources'].append(raw['sources'][0])
    if fault=='review':raw['mode']='receipt_review'
    with pytest.raises(ValueError,match=error):check_evidence(raw)


def test_selected_direction_and_no_new_mechanism_are_valid_outcomes():
    raw=example();raw.update(mode='selected_candidate_review',preserved_selected_proposal_ids=['candidate_a']);raw['candidates']=raw['candidates'][:1]
    assert check_evidence(raw,[card()])['structural_checks_passed']
    raw['preserved_selected_proposal_ids']=['unknown']
    with pytest.raises(ValueError,match='selected_candidate_must_be_preserved'):check_evidence(raw)
    raw=example();raw.update(candidates=[],diversity_or_no_candidate_reason='No reliable mechanism justified within current data')
    assert check_evidence(raw)['structural_checks_passed']


def test_review_must_update_hypotheses_and_bind_a_real_receipt_type():
    raw=example();raw.update(mode='receipt_review',preserved_selected_proposal_ids=['candidate_a'])
    raw['reviews']=[dict(receipt_source_id='receipt',original_question='Synthetic discriminator',observation_ids=['o1'],missing_units_and_failures=['Unfinished units are not negative science'],hypothesis_updates=[dict(hypothesis_id='h1',previous_status='hypothesis',revised_status='inconclusive',evidence_and_remaining_uncertainty='Alternatives still predict the same result')],action='park',next_question='Which control separates alternatives?',next_discriminator='A matched control, pending scope review',scope_status='requires_review',budget_reference='Existing unchanged budget; no new authority',stopping_reason='No information gain from another parameter point')]
    assert check_evidence(raw)['structural_checks_passed']
    raw['reviews'][0]['receipt_source_id']='paper'
    with pytest.raises(ValueError,match='review_requires_actual_receipt_reference'):check_evidence(raw)


def test_stale_card_and_cli_are_checked_without_mutating_inputs(tmp_path):
    raw=example();p=card();p['revision']='2'
    with pytest.raises(ValueError,match='proposal_evidence_binding_mismatch'):check_evidence(raw,[p])
    evidence=tmp_path/'evidence.json';evidence.write_text(json.dumps(raw));before=evidence.read_bytes()
    command=[sys.executable,str(Path(__file__).resolve().parents[1]/'scripts/check_innovation_evidence.py'),'--evidence',str(evidence)]
    result=subprocess.run(command,capture_output=True,text=True,check=True)
    assert json.loads(result.stdout)['structural_checks_passed'] and evidence.read_bytes()==before
    raw['coverage']=[];evidence.write_text(json.dumps(raw))
    assert subprocess.run(command,capture_output=True).returncode==2


def test_runtime_routing_preserves_selection_and_budget_boundaries(fixture):
    from test_p5_entry import study,formal_runtime
    s,_,_,runtime=fixture;formal_runtime(runtime);project=study(s)
    text=s.formal.instructions(project.project_id,s.formal.record(project.project_id))
    for requirement in ['evidence-contract.md','innovation-evidence/1','selected_candidate_review','search','scientific validity','same-scope technical repairs','neither expands scope/budgets']:
        assert requirement in text
    assert 'without reopening selection' in text


def test_existing_publication_preserves_card_and_companion_without_training(fixture):
    from test_p5_entry import study,formal_runtime
    from pathoreason.study_io import publish_artifact
    s,_,_,runtime=fixture;formal_runtime(runtime);project=study(s);root=Path(project.workspace)
    before=s.training.list(project.project_id)
    raw=example();path=root/'outputs/evidence-v1.json';path.write_text(json.dumps(raw))
    attachment=publish_artifact(s,project.project_id,'outputs/evidence-v1.json','Synthetic evidence')
    p=card();p['evidence_artifact_ids']=[attachment.id]
    check_evidence(raw,[p]);path=root/'outputs/card-v1.json';path.write_text(json.dumps(p))
    published=publish_artifact(s,project.project_id,'outputs/card-v1.json','Synthetic original card')
    original=s.artifact_bytes(published.model_dump())
    p['revision']='2';(root/'outputs/card-v2.json').write_text(json.dumps(p))
    newer=publish_artifact(s,project.project_id,'outputs/card-v2.json','Synthetic revision')
    assert newer.id!=published.id and s.artifact_bytes(published.model_dump())==original
    assert attachment.verification_scope=='bytes_verified' and attachment.evidence_role=='not_assessed'
    assert s.training.list(project.project_id)==before and not runtime.calls
