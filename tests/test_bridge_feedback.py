import io,json,urllib.error
import pytest
from pathoreason.bridge_feedback import http_failure,validation_failure
from pathoreason.training_contracts import TrainingToolInput
from pydantic import ValidationError


def error(body):return urllib.error.HTTPError('http://local/bridge',422,'invalid',{},io.BytesIO(json.dumps(body).encode()))


def test_publish_area_error_explains_actual_next_step():
    result=http_failure(error({'detail':'publish_result_area_required'}))
    assert result['error']=='publish_result_area_required' and 'outputs/' in result['next']
    assert result['http_status']==422


@pytest.mark.parametrize('code', ['innovation_loop_budget_remaining_continue','innovation_loop_target_not_met_continue'])
def test_rejected_loop_completion_explains_how_to_continue(code):
    result=http_failure(error({'detail':code}))
    assert result['error']==code and 'continue checkpoint' in result['next']
    assert 'summary' in result['next'] or 'report' in result['next']


def test_finalization_reserve_is_a_resource_stop_not_success():
    result=http_failure(error({'detail':'innovation_loop_finalize_with_remaining_time'}))
    assert 'resource blocker' in result['next'] and 'host will close' in result['next']


def test_error_details_do_not_echo_body_or_tokens():
    result=http_failure(error({'detail':[{'loc':['body','turn_id'],'type':'missing','msg':'bad PRIVATE_GRANT','input':{'grant':'PRIVATE_GRANT'}}]}))
    assert result['issues']==[{'loc':['body','turn_id'],'type':'missing'}]
    assert 'PRIVATE' not in json.dumps(result)
    assert http_failure(error({'detail':'request contained PRIVATE_GRANT value'}))['error']=='bridge_request_failed'
    with pytest.raises(ValidationError) as invalid:TrainingToolInput(turn_id='turn_fixture',grant={'secret':'PRIVATE_GRANT'},operation='list')
    assert 'PRIVATE_GRANT' not in json.dumps(validation_failure(invalid.value))


def test_turn_authority_feedback_corrects_credentials_without_replacing_research():
    result=http_failure(error({'detail':'training_turn_authority_required'}))
    assert result['error']=='training_turn_authority_required'
    assert 'CURRENT turn' in result['next'] and 'stopped turn must remain stopped' in result['next']
    assert 'without creating replacement experiments' in result['next']


@pytest.mark.parametrize('code', ['figure_registered_file_mismatch',
                                  'manuscript_table_arithmetic_mismatch'])
def test_located_manuscript_failure_keeps_code_without_sensitive_suffix(code):
    result=http_failure(error({'detail':code+': 1 /private/PRIVATE_GRANT/figure.png'}),
                        'guidance_failed')
    assert result['error']==code and result['http_status']==422
    assert result['next']
    assert 'PRIVATE_GRANT' not in json.dumps(result)


def test_free_text_before_colon_is_not_an_error_code():
    result=http_failure(error({'detail':'private grant: PRIVATE_GRANT'}),'guidance_failed')
    assert result['error']=='guidance_failed'
    assert 'PRIVATE' not in json.dumps(result)


def test_delivery_binding_feedback_distinguishes_packet_from_manuscript_bytes():
    result=http_failure(error({'detail':'manuscript_scientific_basis_changed'}))
    assert result['error']=='manuscript_scientific_basis_changed'
    assert 'approved[3].digest' in result['next']
    assert 'not the manuscript file SHA' in result['next']
    assert 'do not alter or recreate approvals' in result['next']


@pytest.mark.parametrize('code,phrase',[
    ('training_revision_conflict','SAME experiment'),
    ('graph_control_candidate_overlap','disjoint'),
    ('graph_review_one_candidate_experiment_required','explicitly'),
    ('graph_evidence_changed','does not prove'),
    ('goal_completion_evidence_required','evidence object'),
    ('innovation_loop_select_one_candidate_comparison','comparison_unit_ids')])
def test_recovery_feedback_preserves_error_and_compute_authority(code,phrase):
    result=http_failure(error({'detail':code}))
    assert result['error']==code and result['http_status']==422 and phrase in result['next']
