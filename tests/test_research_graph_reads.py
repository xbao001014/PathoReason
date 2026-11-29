"""Viewer caching never substitutes for authoritative Agent evidence checks."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from test_p1_service import fixture
from test_innovation_loops import started,review_round
from pathoreason.persistence import Gone


def test_viewer_reads_coalesce_and_empty_delta_or_detail_do_not_load_all_nodes(fixture,monkeypatch):
    async def case():
        s,r,v,cid,loop,tid,_=await started(fixture,seconds=120.)
        graph=s.loops.graph;sync=graph.sync;calls=[]
        def traced(db,loop):calls.append(loop['id']);return sync(db,loop)
        monkeypatch.setattr(graph,'sync',traced)
        initial=graph.snapshot(cid,viewer=True)
        assert graph.snapshot(cid,viewer=True)==initial
        def forbidden(*args,**kwargs):raise AssertionError('full graph loaded for an empty delta or one node')
        with monkeypatch.context() as patch:
            patch.setattr(graph.store,'objects',forbidden)
            delta=graph.changes(cid,initial.graph_revision,viewer=True)
            assert not delta.changes
            assert delta.meta['schema_version']==initial.schema_version
            assert graph.detail(cid,initial.baseline_node_id,viewer=True)['node']['id']==initial.baseline_node_id
        assert calls==[loop.id]
        # A genuine graph change invalidates the short-lived sync token immediately.
        with s.store.connect(True) as db:
            node=graph.store.node(db,loop.id,initial.baseline_node_id)
            node['public_summary']='Synthetic external graph revision'
            graph.store.put(db,loop.id,'node',node)
        graph.snapshot(cid,viewer=True)
        assert len(calls)==2
        await s.close()
    asyncio.run(case())


def test_strict_reads_detect_changed_bytes_even_inside_viewer_window(fixture):
    async def case():
        s,r,v,cid,loop,tid,_=await started(fixture,seconds=120.)
        raw,_,_=review_round(s,tid,v,cid,'verified',.66)
        graph=s.loops.graph;initial=graph.snapshot(cid,viewer=True)
        (s.data/'synthetic-receipts/verified/metrics.json').write_text('{"best_val_macro_auc":0.99}')
        strict=graph.snapshot(cid)
        assert next(n for n in strict.nodes if n.type=='experiment').evidence_state=='changed'
        latest=graph.snapshot(cid,viewer=True)
        assert latest.graph_revision>=strict.graph_revision>initial.graph_revision
        assert next(n for n in latest.nodes if n.type=='experiment').evidence_state=='changed'
        await s.close()
    asyncio.run(case())


def test_viewer_window_expires_and_concurrent_reads_share_one_projection(fixture,monkeypatch):
    import pathoreason.research_graph as module
    async def case():
        s,r,v,cid,loop,tid,_=await started(fixture,seconds=120.)
        graph=s.loops.graph;sync=graph.sync;calls=[];clock=[10.]
        monkeypatch.setattr(module,'time',SimpleNamespace(monotonic=lambda:clock[0]))
        def traced(db,loop):calls.append(loop['id']);return sync(db,loop)
        monkeypatch.setattr(graph,'sync',traced)
        with ThreadPoolExecutor(max_workers=4) as pool:
            snapshots=list(pool.map(lambda _:graph.snapshot(cid,viewer=True),range(4)))
        assert all(x==snapshots[0] for x in snapshots) and len(calls)==1
        clock[0]+=2.1;graph.snapshot(cid,viewer=True)
        assert len(calls)==2
        # Every cached read still performs conversation/project lifecycle checks.
        with s.store.connect(True) as db:db.execute('INSERT INTO conversation_deletions VALUES(?,?,?)',(cid,'deleted','{}'))
        with pytest.raises(Gone):graph.snapshot(cid,viewer=True)
        await s.close()
    asyncio.run(case())
