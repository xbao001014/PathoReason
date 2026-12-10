"""Read-only navigation across delivered stage evidence, without new authority."""
import json


def revision_handoff_context(workflow):
    """Recover the packet being revised, without treating old checks as current."""
    if workflow.get('status') != 'active':
        return None
    for event in reversed(workflow.get('history', [])):
        if event.get('kind') != 'revision_requested' or event.get('stage_id') != workflow.get('stage_id'):
            continue
        package = event.get('handoff')
        if not isinstance(package, dict) or not package.get('digest'):
            continue
        report = package.get('agent_report') or package.get('host_report') or {}
        return {
            'handoff_digest': package['digest'],
            'source_stage': package.get('source_stage', event['stage_id']),
            'source_turn_id': package.get('source_turn_id'),
            'summary': report.get('summary', ''),
            'decisions': report.get('decisions', []),
            'references': [{key: ref[key] for key in ('kind', 'id', 'path', 'sha256', 'scope') if key in ref}
                           for ref in package.get('verified_evidence', [])],
            'scope': 'historical_packet_revalidate_changed_dependencies',
        }
    return None


def evidence_index(workflow):
    entries=[]
    seen=set()
    for event in workflow.get('history',[]):
        package=event.get('handoff')
        if not isinstance(package,dict) or not package.get('digest'):
            continue
        digest=package['digest']
        if digest in seen:
            continue
        seen.add(digest)
        report=package.get('agent_report') or package.get('host_report') or {}
        refs=[]
        for ref in package.get('verified_evidence',[]):
            if ref.get('kind') not in ('file','artifact'):
                continue
            refs.append({k:ref[k] for k in ('kind','id','path','sha256','scope') if k in ref})
        entries.append({
            'stage_id':package.get('source_stage',event.get('stage_id')),
            'source_conversation':package.get('source_conversation'),
            'source_turn_id':package.get('source_turn_id'),
            'handoff_digest':digest,
            'summary':report.get('summary',''),
            'references':refs,
        })
    return entries


def graph_direction_index(db,project_id):
    """Stored public decisions survive leaving the innovation conversation.

    This deliberately does not sync a graph or certify its scientific claims.
    The source references still need checking for the manuscript's actual use.
    """
    result=[]
    for loop in db.execute('SELECT id,conversation_id FROM innovation_loops WHERE project_id=? ORDER BY rowid',(project_id,)):
        nodes=[]
        total=0
        for row in db.execute('SELECT document FROM research_graph_nodes WHERE loop_id=? ORDER BY rowid',(loop['id'],)):
            node=json.loads(row['document']);total+=1
            if node.get('type') not in ('hypothesis','decision','knowledge'):
                continue
            item={k:node[k] for k in ('id','revision','type','title','public_summary','parent_id',
                  'evidence_state','assessment','disposition','limitations','source_refs') if k in node}
            item['decision_context']={k:v for k,v in node.get('content',{}).items() if k in (
                'observation','discriminating_question','baseline_relevance','expected_information',
                'selected','deferred','statement','applicability','supersedes')}
            nodes.append(item)
        if total:
            result.append({'loop_id':loop['id'],'source_conversation':loop['conversation_id'],
                'full_graph_api':'/api/v2/conversations/'+loop['conversation_id']+'/innovation-loop/graph',
                'node_count':total,'nodes':nodes,'scope':'stored_public_direction_records_not_revalidated'})
    return result
