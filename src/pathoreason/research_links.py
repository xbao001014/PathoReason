"""Append-only association metadata on registered artifacts; source bytes stay intact."""
import json
from .contracts import canonical_digest
from .persistence import Conflict, Missing, encoded, now
from .research_link_contracts import ResearchContext, ResearchReference, ResearchLink


def verify_reference(service, db, pid, reference):
    ref = ResearchReference.model_validate(reference)
    if ref.kind == 'artifact':
        row = db.execute('SELECT document FROM artifacts WHERE id=? AND project_id=?', (ref.id, pid)).fetchone()
        if not row: raise Missing('research_artifact_not_found')
        value = json.loads(row[0]); service.artifact_bytes(value)
        digest = value['sha256']
    elif ref.kind == 'experiment':
        value = service.training.account.get(db, ref.id, pid)
        from .training_files import digest as plan_digest
        if plan_digest(value['plan']) != value['plan_digest']: raise Conflict('research_reference_changed')
        # Plan digest binds the actual registered design, not mutable telemetry.
        digest = value['plan_digest']
        if ref.revision is not None:
            row = db.execute('SELECT document FROM training_plan_revisions WHERE experiment_id=? AND revision=?', (ref.id, ref.revision)).fetchone()
            if not row and ref.revision != value['revision']: raise Conflict('research_experiment_revision_missing')
            if row:
                digest = plan_digest(json.loads(row[0])['plan'])
    else:
        row = db.execute('SELECT document FROM innovation_loops WHERE id=? AND project_id=?', (ref.loop_id, pid)).fetchone()
        from .research_planning import planning_graph_id
        if not row and ref.loop_id!=planning_graph_id(pid): raise Missing('research_loop_not_found')
        row = db.execute("SELECT document FROM research_graph_versions WHERE loop_id=? AND kind='node' AND id=? AND revision=?", (ref.loop_id, ref.id, ref.revision)).fetchone()
        if not row: raise Missing('research_node_version_not_found')
        value = json.loads(row[0])
        if value['project_id'] != pid: raise Conflict('research_reference_project_mismatch')
        digest = canonical_digest(value)
    if ref.sha256 is not None and ref.sha256 != digest: raise Conflict('research_reference_changed')
    return ref.model_copy(update={'sha256': digest}).model_dump(mode='json')


def append_artifact_link(service, db, pid, aid, context, actor):
    """Validate the complete declaration before appending one immutable annotation."""
    context = ResearchContext.model_validate(context)
    row = db.execute('SELECT document FROM artifacts WHERE id=? AND project_id=?', (aid, pid)).fetchone()
    if not row: raise Missing('research_artifact_not_found')
    artifact = json.loads(row[0]); service.artifact_bytes(artifact)
    if artifact.get('schema_version') != 'pathoreason/3': raise ValueError('research_links_require_formal_artifact')
    sources = [verify_reference(service, db, pid, r) for r in context.sources]
    if any(r['kind'] == 'artifact' and r['id'] == aid for r in sources): raise Conflict('research_self_reference')
    sources = sorted({encoded(r): r for r in sources}.values(), key=encoded)
    declaration = {'relation': context.relation, 'sources': sources, 'reason': context.reason,
                   'source_sha256': artifact['sha256'], 'actor': actor}
    identity = 'rlink_' + canonical_digest([pid, aid, declaration])[:32]
    links = artifact.setdefault('research_links', [])
    prior = next((link for link in links if link['id'] == identity), None)
    if prior: return prior
    link = ResearchLink(**declaration, id=identity, recorded_at=now()).model_dump(mode='json')
    links.append(link)
    db.execute('UPDATE artifacts SET document=? WHERE id=? AND project_id=?', (encoded(artifact), aid, pid))
    return link


def proposal_references(service, db, pid, loop_id, node_id, revision):
    """Only explicit, pinned annotations or node source references establish a join."""
    found = {}
    row = db.execute("SELECT document FROM research_graph_versions WHERE loop_id=? AND kind='node' AND id=? AND revision=?", (loop_id, node_id, revision)).fetchone()
    node = json.loads(row[0]) if row else {}
    explicit = {r['id'] for r in node.get('source_refs', []) if r['kind'] == 'artifact'}
    for row in db.execute('SELECT document FROM artifacts WHERE project_id=?', (pid,)):
        artifact = json.loads(row[0])
        linked = any(link.get('source_sha256') == artifact['sha256'] and link.get('relation') in ('describes','informs','adapted_from') and
                     any(r['kind'] == 'node' and r['loop_id'] == loop_id and r['id'] == node_id and r['revision'] == revision for r in link['sources'])
                     for link in artifact.get('research_links', []))
        if artifact['id'] not in explicit and not linked: continue
        try: document = json.loads(service.artifact_bytes(artifact))
        except (ValueError, OSError, Conflict): continue
        if not isinstance(document,dict) or document.get('schema_version') != 'pathoreason.innovation-proposal/1': continue
        from .research_workbench import InnovationProposal
        proposal = InnovationProposal.model_validate(document)
        found[artifact['id']] = {'artifact_id': artifact['id'], 'sha256': artifact['sha256'],
                                'task_id': proposal.task_id, 'proposal_id': proposal.proposal_id, 'revision': proposal.revision}
    return list(found.values())
