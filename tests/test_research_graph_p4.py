"""Affordable replanning after a negative result, without new authority or fake progress."""
import asyncio,json
import pytest
from test_p1_service import fixture
from test_innovation_loops import started,experiment,tool
from test_research_graph_strategy import select,node_ref,write,complete,review_content
from pathoreason.persistence import Conflict
from pathoreason.innovation_loop_budget import finalization_reserve_seconds


def test_negative_result_can_defer_big_candidate_and_propose_affordable_followup(fixture):
    async def case():
        s,r,v,cid,loop,tid,_=await started(fixture,seconds=200.,research_strategy='graph')
        plan,decision=select(s,cid,tid)
        raw=experiment(s,v.project_id,cid,'p4_negative',status='draft')
        first=s.loops.call(tool(s,tid,'propose',raw,hypothesis='Synthetic discriminating intervention',rationale='Test evidence-driven continuation',graph_plan=node_ref(plan),graph_decision=node_ref(decision)))
        complete(s,v.project_id,raw,.60)
        review=write(s,cid,tid,review_content(),sources=[{'kind':'experiment','id':raw['id']}],assessment='indeterminate',limitations=['Synthetic single recipe; mechanism remains unresolved'])
        s.loops.call(tool(s,tid,'review',raw,conclusion='Valid negative recipe; no mechanism claim',next_action='Choose a lower-cost discriminating control',graph_review=node_ref(review)))
        with s.store.connect(True) as db:
            doc=s.loops.ledger.get(db,loop.id);doc['charged_seconds']=130.;s.loops.ledger.save(db,doc,'synthetic_elapsed_time')
        bigger={**plan['content'],'expected_seconds':90.,'differences':'Larger matched control matrix','changed':['Four matched control units'],'controls':['Four configurations on the fixed split'],'readouts':['Full matched control matrix']}
        bigger.pop('parent_ref',None)
        big=write(s,cid,tid,bigger,title='Unaffordable full matrix',sources=[node_ref(review)],parent=node_ref(review))
        choice=dict(kind='decision',selected=node_ref(big),action='add_control',baseline_relevance='Discriminate uncertainty around selected baseline',expected_information='Matched control information',expected_seconds=90.,deferred=[])
        with pytest.raises(Conflict,match='cost_exceeds_remaining'):write(s,cid,tid,choice,sources=[node_ref(big)])
        smaller={**bigger,'expected_seconds':20.,'differences':'A distinct, explicitly limited matched control','changed':['One matched control unit'],'controls':['One configuration on the fixed split'],'readouts':['Limited descriptive control, not complete confirmation'], 'stop_conditions':['Do not claim complete confirmation from this subset']}
        small=write(s,cid,tid,smaller,title='Affordable limited control',sources=[node_ref(review)],parent=node_ref(review))
        choice.update(selected=node_ref(small),expected_seconds=20.,deferred=[{'node':node_ref(big),'reason':'Full matrix exceeds remaining window; retain for a future explicit budget'}])
        selected=write(s,cid,tid,choice,sources=[node_ref(small)])
        follow=experiment(s,v.project_id,cid,'p4_followup',status='draft')
        second=s.loops.call(tool(s,tid,'propose',follow,hypothesis='Resolve uncertainty left by negative evidence',rationale='Affordable follow-up with explicit missing-replication limits',parent_round_id=first['round_id'],graph_plan=node_ref(small),graph_decision=node_ref(selected)))
        current=s.loops.view(cid);graph=s.loops.graph.snapshot(cid)
        assert current.state=='active' and current.max_seconds==200. and 0<current.remaining_seconds<70.
        assert len(current.rounds)==2 and second['round_id']!=first['round_id']
        assert any(n.id==big['id'] for n in graph.nodes) and any(n.id==review['id'] for n in graph.nodes)
        assert current.best_result['mean']==.60 and current.baseline['metric']['mean']>.60
        assert graph.best_node_id==graph.baseline_node_id
        # Inspect the trusted context actually delivered to the model. Its
        # admission reserve is shared with the execute gate, not the big estimate.
        prompt=s.loops.prompt(tid);start=prompt.index('{',prompt.index('HOST AUTONOMOUS INNOVATION DELEGATION'))
        context,_=json.JSONDecoder().raw_decode(prompt[start:]);window=context['resources']
        assert window['finalization_reserve_seconds']==finalization_reserve_seconds({'max_seconds':200.})==10.
        assert window['new_run_admission_seconds']==pytest.approx(context['remaining_seconds']-10.)
        assert window['new_run_admission_seconds']>20.
        await s.close()
    asyncio.run(case())
