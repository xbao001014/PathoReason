from copy import deepcopy
import json
import sqlite3

from pathoreason.handoff_context import evidence_index,graph_direction_index,revision_handoff_context
from pathoreason.stages import StageHandoff


def test_index_preserves_distinct_same_stage_versions_and_errata_without_mutation():
    first={'digest':'old','source_stage':'analysis','source_conversation':'conv_first',
           'source_turn_id':'turn_first','agent_report':{'summary':'An earlier interpretation'},
           'verified_evidence':[{'kind':'file','path':'outputs/analysis-v1.md','sha256':'a'},
                                {'kind':'task_check','id':'check_a'}]}
    second={'digest':'new','source_stage':'analysis','source_conversation':'conv_second',
            'agent_report':{'summary':'Corrected interpretation'},
            'verified_evidence':[{'kind':'file','path':'outputs/erratum.md','sha256':'b'},
                                 {'kind':'artifact','id':'art_new','sha256':'b'}]}
    workflow={'history':[{'kind':'stage_switched','handoff':first},
                         {'kind':'revision_requested','handoff':first},
                         {'kind':'stage_switched','handoff':second},
                         {'kind':'conversation_relocated','handoff':None}]}
    before=deepcopy(workflow)
    index=evidence_index(workflow)
    assert [x['handoff_digest'] for x in index]==['old','new']
    assert [x['summary'] for x in index]==['An earlier interpretation','Corrected interpretation']
    assert index[0]['source_turn_id']=='turn_first'
    assert index[1]['references'][0]['path']=='outputs/erratum.md'
    assert len(index[0]['references'])==1
    assert workflow==before


def test_host_closeout_and_empty_concrete_limitations_remain_valid():
    workflow={'history':[{'stage_id':'innovation','handoff':{
        'digest':'host','host_report':{'summary':'Completed experiments available'},
        'verified_evidence':[]}}]}
    assert evidence_index(workflow)[0]['summary']=='Completed experiments available'
    assert evidence_index(workflow)[0]['stage_id']=='innovation'
    handoff=StageHandoff(stage_id='data',workflow_revision=1,summary='Data delivered',
                         next_action='Use the verified data definition',limitations=[])
    assert handoff.limitations==[]


def test_revision_source_keeps_prior_decisions_and_check_provenance_without_mutation():
    old={'digest':'old','source_stage':'data','source_turn_id':'turn_old',
         'agent_report':{'summary':'Earlier prepared inputs','decisions':['Use the existing patient split']},
         'verified_evidence':[{'kind':'artifact','id':'art_inputs','sha256':'a'},
                              {'kind':'task_check','id':'check_old','sha256':'b'}]}
    new={**old,'digest':'new','source_turn_id':'turn_new'}
    workflow={'stage_id':'data','status':'active','history':[
        {'kind':'revision_requested','stage_id':'data','handoff':old},
        {'kind':'revision_requested','stage_id':'data','handoff':new},
        {'kind':'revision_requested','stage_id':'analysis','handoff':old}]}
    before=deepcopy(workflow)
    context=revision_handoff_context(workflow)
    assert context['handoff_digest']=='new' and context['source_turn_id']=='turn_new'
    assert context['decisions']==['Use the existing patient split']
    assert context['references']==new['verified_evidence']
    assert context['scope']=='historical_packet_revalidate_changed_dependencies'
    assert revision_handoff_context({**workflow,'status':'ready'}) is None
    assert revision_handoff_context({**workflow,'stage_id':'baseline'}) is None
    assert workflow==before


def test_graph_directions_are_read_only_project_scoped_and_keep_source_versions():
    db=sqlite3.connect(':memory:');db.row_factory=sqlite3.Row
    db.executescript('CREATE TABLE innovation_loops(id TEXT,project_id TEXT,conversation_id TEXT);'
                     'CREATE TABLE research_graph_nodes(loop_id TEXT,id TEXT,document TEXT);')
    for project,loop in [('study_a','loop_a'),('study_b','loop_b')]:
        db.execute('INSERT INTO innovation_loops VALUES(?,?,?)',(loop,project,'conv_'+project))
        for kind in ['decision','knowledge','experiment']:
            node={'id':project+'_'+kind,'revision':3,'type':kind,'public_summary':project,
                  'source_refs':[{'kind':'experiment','id':'exp_'+project,'revision':2}],
                  'content':{'expected_information':'Distinguish two designs','private_extra':'excluded'}}
            db.execute('INSERT INTO research_graph_nodes VALUES(?,?,?)',(loop,node['id'],json.dumps(node)))
    before=db.total_changes
    result=graph_direction_index(db,'study_a')
    assert len(result)==1 and result[0]['node_count']==3
    assert [n['type'] for n in result[0]['nodes']]==['decision','knowledge']
    assert result[0]['nodes'][0]['source_refs'][0]['revision']==2
    assert 'study_b' not in json.dumps(result) and 'private_extra' not in json.dumps(result)
    assert db.total_changes==before
    db.close()
