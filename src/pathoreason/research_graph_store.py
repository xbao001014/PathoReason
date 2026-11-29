"""Independent, replayable graph versions. Never changes research or training ledgers."""
import json
from .contracts import canonical_digest
from .persistence import encoded,now,Missing
from .research_graph_contracts import GraphNode,GraphEdge


def stable_id(kind, identity):
    return 'rg_'+kind+'_'+canonical_digest(identity)[:32]


class GraphStore:
    def __init__(self,store):
        self.store=store
        with store.connect() as db:
            db.executescript('''
CREATE TABLE IF NOT EXISTS research_graphs(loop_id TEXT PRIMARY KEY,revision INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS research_graph_nodes(loop_id TEXT NOT NULL,id TEXT NOT NULL,document TEXT NOT NULL,PRIMARY KEY(loop_id,id));
CREATE TABLE IF NOT EXISTS research_graph_edges(loop_id TEXT NOT NULL,id TEXT NOT NULL,document TEXT NOT NULL,PRIMARY KEY(loop_id,id));
CREATE TABLE IF NOT EXISTS research_graph_versions(loop_id TEXT NOT NULL,kind TEXT NOT NULL,id TEXT NOT NULL,revision INTEGER NOT NULL,document TEXT NOT NULL,PRIMARY KEY(loop_id,kind,id,revision));
CREATE TABLE IF NOT EXISTS research_graph_changes(loop_id TEXT NOT NULL,revision INTEGER NOT NULL,document TEXT NOT NULL,PRIMARY KEY(loop_id,revision));
CREATE TABLE IF NOT EXISTS research_graph_requests(loop_id TEXT NOT NULL,key TEXT NOT NULL,digest TEXT NOT NULL,document TEXT NOT NULL,PRIMARY KEY(loop_id,key));
''')

    def revision(self,db,lid):
        row=db.execute('SELECT revision FROM research_graphs WHERE loop_id=?',(lid,)).fetchone()
        return row[0] if row else 0

    def node(self,db,lid,nid):
        row=db.execute('SELECT document FROM research_graph_nodes WHERE loop_id=? AND id=?',(lid,nid)).fetchone()
        if not row:raise Missing('graph_node_not_found')
        return json.loads(row[0])

    def objects(self,db,lid,kind='node'):
        table='research_graph_nodes' if kind=='node' else 'research_graph_edges'
        return [json.loads(r[0]) for r in db.execute('SELECT document FROM '+table+' WHERE loop_id=? ORDER BY rowid',(lid,))]

    def put(self,db,lid,kind,value):
        table,model=('research_graph_nodes',GraphNode) if kind=='node' else ('research_graph_edges',GraphEdge)
        row=db.execute('SELECT document FROM '+table+' WHERE loop_id=? AND id=?',(lid,value['id'])).fetchone()
        old=json.loads(row[0]) if row else None
        value=dict(value)
        if kind=='node':
            value['created_at']=old['created_at'] if old else value.get('created_at',now())
            value['updated_at']=old['updated_at'] if old else value.get('updated_at',now())
        else:
            value['created_at']=old.get('created_at',now()) if old else value.get('created_at',now())
            if old:value['created_by']=old.get('created_by',{})
        value['revision']=old['revision'] if old else 1
        value=model.model_validate(value).model_dump(mode='json')
        if old==value:return old
        value['revision']=old['revision']+1 if old else 1
        if kind=='node':value['updated_at']=now()
        db.execute('INSERT OR IGNORE INTO research_graphs VALUES(?,0)',(lid,))
        revision=self.revision(db,lid)+1
        db.execute('UPDATE research_graphs SET revision=? WHERE loop_id=?',(revision,lid))
        db.execute('INSERT OR REPLACE INTO '+table+' VALUES(?,?,?)',(lid,value['id'],encoded(value)))
        db.execute('INSERT INTO research_graph_versions VALUES(?,?,?,?,?)',(lid,kind,value['id'],value['revision'],encoded(value)))
        db.execute('INSERT INTO research_graph_changes VALUES(?,?,?)',(lid,revision,encoded({'revision':revision,'kind':kind,'id':value['id'],'value':value})))
        return value

    def purge(self,db,lid):
        for table in ('research_graph_nodes','research_graph_edges','research_graph_versions','research_graph_changes','research_graph_requests','research_graphs'):
            db.execute('DELETE FROM '+table+' WHERE loop_id=?',(lid,))
