"""MCP argument errors must support correction without exposing grants."""
import io
import json

import pytest
import pathoreason.guidance_mcp as bridge


def checkpoint(**changes):
    return {'grant': 'PRIVATE_GRANT_VALUE', 'expected_revision': 2,
            'outcome': 'completed', 'summary': 'Read-only verification',
            'answer_only': True, **changes}


def run_bridge(monkeypatch, tmp_path, requests, responder=None):
    token = tmp_path / 'runtime/control/guidance-token'
    token.parent.mkdir(parents=True)
    token.write_text('PRIVATE_BRIDGE_TOKEN'); token.chmod(0o600)
    monkeypatch.setattr(bridge, 'settings', lambda: {'data_root': str(tmp_path), 'api_port': 1})
    calls = []
    def urlopen(req, **kwargs):
        calls.append(req)
        assert responder is not None, 'Invalid arguments must not reach the business API'
        return io.BytesIO(json.dumps(responder).encode())
    monkeypatch.setattr(bridge.urllib.request, 'urlopen', urlopen)
    monkeypatch.setattr(bridge.sys, 'stdin', io.StringIO('\n'.join(json.dumps(r) for r in requests)))
    output = io.StringIO(); monkeypatch.setattr(bridge.sys, 'stdout', output)
    bridge.main()
    text = output.getvalue()
    assert 'PRIVATE_GRANT_VALUE' not in text and 'PRIVATE_BRIDGE_TOKEN' not in text
    return [json.loads(line) for line in text.splitlines()], calls


def request(args, ident=1, name='checkpoint'):
    return {'jsonrpc': '2.0', 'id': ident, 'method': 'tools/call',
            'params': {'name': name, 'arguments': args}}


def test_supplement_findings_are_advertised_and_forwarded_without_grant_exposure(monkeypatch,tmp_path):
    requests=[{'jsonrpc':'2.0','id':1,'method':'tools/list'},request(checkpoint(
        turn_id='turn_synthetic',answer_only=False,evidence={'files':['outputs/supplement.md']},
        stage_handoff={'stage_id':'innovation','workflow_revision':3,'summary':'Synthetic supplement',
            'limitations':['Not scientific approval'],'next_action':'Return to analysis','training_run_ids':[],
            'supplement_findings':[{'question_id':'q_synthetic','status':'not_tested','summary':'No execution in this synthetic case'}]}),ident=2)]
    results,calls=run_bridge(monkeypatch,tmp_path,requests,{'status':'recorded'})
    schema=next(t['inputSchema'] for t in results[0]['result']['tools'] if t['name']=='checkpoint')
    assert 'supplement_findings' in schema['$defs']['StageHandoff']['properties']
    assert 'reviewed_existing' in schema['$defs']['SupplementFinding']['properties']['status']['enum']
    assert len(calls)==1
    sent=json.loads(calls[0].data)
    assert sent['stage_handoff']['supplement_findings'][0]['question_id']=='q_synthetic'


def test_missing_turn_id_reports_field_and_valid_retry_reaches_api_once(monkeypatch, tmp_path):
    result, calls = run_bridge(monkeypatch, tmp_path,
        [request(checkpoint()), request(checkpoint(turn_id='turn_example'), 2)],
        responder={'status': 'recorded', 'outcome': 'completed'})
    first = result[0]['result']
    assert first['isError'] is True and 'error' not in result[0]
    error = json.loads(first['content'][0]['text'])
    assert error['error'] == 'invalid_tool_arguments'
    assert error['issues'] == [{'type': 'missing', 'loc': ['turn_id'], 'msg': 'Field required'}]
    assert result[1]['result']['isError'] is False and len(calls) == 1
    assert json.loads(calls[0].data)['turn_id'] == 'turn_example'


@pytest.mark.parametrize('args,kind,location', [
    (checkpoint(turn_id='turn_example', outcome='PRIVATE_GRANT_VALUE'), 'literal_error', ['outcome']),
    (checkpoint(turn_id='turn_example', outcome='continue', answer_only=False), 'value_error', []),
])
def test_validation_errors_never_echo_input_or_context(monkeypatch, tmp_path, args, kind, location):
    results, calls = run_bridge(monkeypatch, tmp_path, [request(args)])
    body = json.loads(results[0]['result']['content'][0]['text'])
    assert body['issues'][0]['type'] == kind and body['issues'][0]['loc'] == location
    assert all(not {'input', 'ctx', 'url'} & set(e) for e in body['issues'])
    assert not calls


def test_offer_uses_same_field_feedback_without_side_effects(monkeypatch, tmp_path):
    results, calls = run_bridge(monkeypatch, tmp_path, [request({'grant': 'PRIVATE_GRANT_VALUE'}, name='offer')])
    assert results[0]['result']['isError'] is True
    body = json.loads(results[0]['result']['content'][0]['text'])
    assert ['turn_id'] in [e['loc'] for e in body['issues']]
    assert not calls


def test_graph_node_identity_error_distinguishes_creation_from_update():
    from pathoreason.research_graph_contracts import NodeWrite
    with pytest.raises(bridge.ValidationError) as invalid:
        NodeWrite.model_validate({'expected_revision':1,'title':'Synthetic review','public_summary':'PRIVATE_GRANT_VALUE',
            'source_refs':[{'kind':'experiment','id':'exp_fixture'}],
            'content':{'kind':'review','observations':['Synthetic negative result'],'evidence_validity':'valid',
                'hypothesis_change':'Unresolved','next_questions':['Use existing receipts']}})
    result=bridge.validation_result(invalid.value);body=json.loads(result['content'][0]['text'])
    assert 'omit id' in body['next'] and 'node.expected_revision=0' in body['next']
    assert 'graph.expected_graph_revision is separate' in body['next']
    assert 'PRIVATE_GRANT_VALUE' not in json.dumps(result)


@pytest.mark.parametrize('evidence',[[],['PRIVATE_GRANT_VALUE'],'PRIVATE_GRANT_VALUE'])
def test_checkpoint_evidence_shape_error_gives_safe_object_contract(monkeypatch,tmp_path,evidence):
    results,calls=run_bridge(monkeypatch,tmp_path,[request(checkpoint(turn_id='turn_example',evidence=evidence))])
    body=json.loads(results[0]['result']['content'][0]['text'])
    assert body['error']=='invalid_tool_arguments' and 'must be an object' in body['next']
    assert 'wait_for is a separate object' in body['next'] and not calls


def test_every_registered_host_tool_is_visible_to_formal_sessions(monkeypatch, tmp_path):
    from pathoreason.permission_settings import formal_rules, PermissionSettings
    from test_permission_settings import action
    result, calls = run_bridge(monkeypatch, tmp_path,
        [{'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'}])
    assert not calls
    names = [item['name'] for item in result[0]['result']['tools']]
    assert 'innovation' in names
    for mode in ('ask', 'auto', 'custom'):
        rules = formal_rules('/workspace', PermissionSettings(mode=mode, bash='deny'))
        for name in names:
            assert action(rules, 'pathoreason_dialogue_' + name) == 'allow', name
        assert action(rules, 'unregistered_host_tool') == 'deny'
        assert action(rules, 'task') == 'deny'
