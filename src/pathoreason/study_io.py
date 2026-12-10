"""Project-bound dataset fetch, configured Seedream invocation and immutable publication."""
from __future__ import annotations
import base64,hashlib,json,os,re,subprocess,urllib.request,urllib.error
from pathlib import Path
from .settings import ROOT,settings
from .persistence import Store,Conflict,encoded
from .legacy import _checked_path,read_verified_file
from .formal import private_image_config

def workspace(project_id,cfg,store=None):
    if not re.fullmatch(r'prj_[A-Za-z0-9_-]+',project_id):raise ValueError('invalid_project_id')
    store=store or Store(Path(cfg['data_root'])/'state/pathoreason.sqlite3')
    with store.connect() as db:row=db.execute('SELECT document FROM formal_studies WHERE project_id=?',(project_id,)).fetchone()
    if not row:raise ValueError('formal_study_required')
    record=json.loads(row[0]);root=Path(record['workspace'])
    if root!=Path(cfg['data_root'])/'projects'/project_id or any(p.is_symlink() for p in [root,*root.parents]):raise ValueError('invalid_study_workspace')
    return root

def output_dir(root,name):
    parts=Path(name).parts
    if not parts or Path(name).is_absolute() or any(x in {'.','..'} for x in name.split('/')) or '\\' in name:raise ValueError('invalid_output_path')
    path=root
    for part in parts:
        path=path/part
        if path.is_symlink():raise ValueError('symlink_output_path')
    path.mkdir(parents=True,exist_ok=False)
    return path

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def fetch_data(project_id,disease,limit,relative,cfg=None,opener=None,store=None):
    from urllib.parse import urlencode,urlsplit
    cfg=cfg or settings();root=workspace(project_id,cfg,store)
    if not disease.strip() or len(disease)>200 or not 1<=limit<=10000:raise ValueError('invalid_data_query')
    source=json.loads((ROOT/'config/p5/data-source.json').read_text());endpoint=source['endpoint'];parts=urlsplit(endpoint)
    if parts.hostname!='ai.gzfxyl.cn' or parts.path!='/api/v1/pathology/diseases/slides':raise ValueError('unconfigured_data_endpoint')
    url=endpoint+'?'+urlencode({'DiseaseName':disease,'Limit':limit});out=output_dir(root,relative)
    receipt={'schema_version':'pathoreason.data-fetch/1','project_id':project_id,'endpoint':endpoint,'query':{'DiseaseName':disease,'Limit':limit},'status':'requested','scope':'source_metadata_not_verified_training_dataset'}
    try:
        with (opener or urllib.request.build_opener(NoRedirect)).open(urllib.request.Request(url,headers={'Accept':'application/json'}),timeout=source['timeout_seconds']) as response:
            raw=response.read(source['max_response_bytes']+1)
        if len(raw)>source['max_response_bytes']:raise ValueError('data_response_limit')
        parsed=json.loads(raw)
        if not isinstance(parsed,(dict,list)):raise ValueError('data_response_structure')
        (out/'response.json').write_bytes(raw)
        receipt.update(status='downloaded',sha256=hashlib.sha256(raw).hexdigest(),size_bytes=len(raw),data_file='response.json')
    except Exception as exc:
        receipt.update(status='failed',error_type=type(exc).__name__)
        (out/'receipt.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+'\n')
        raise RuntimeError('data_fetch_failed; inspect receipt; no automatic retry') from None
    (out/'receipt.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+'\n');return out/'receipt.json'

def generate_image(project_id,request,relative,cfg=None):
    cfg=cfg or settings();root=workspace(project_id,cfg);request_path=_checked_path(root,request)
    body=json.loads(request_path.read_text());private=private_image_config(cfg)
    if not private.get('model') or not private.get('api_key'):raise ValueError('seedream_configuration_missing')
    if not body.get('sources'):raise ValueError('method_sources_required')
    # Do not permit a request to override the configured provider or inject credentials.
    if set(body)-{'prompt','style','focus','sources','reference_images','blueprint','semantics','panel','reference_receipt','tissue_condition_sha256'}:raise ValueError('image_request_fields_invalid')
    # Reject a brief that drifts from its verified, canonical blueprint before any paid call.
    # Enrolled semantic projects bind a canonical blueprint; generic (non-enrolled)
    # conceptual figures are not forced into the enrolled method-figure contract.
    reference=None
    try:
        from .service import Service
        from .manuscript_semantics import contract_ref
        service=Service(config=cfg) if "tissue_condition_sha256" in body else Service()
        reference=contract_ref(service,project_id)
    except (ValueError,OSError):
        if "tissue_condition_sha256" in body:
            raise
        reference=None
    for key in ['sources','reference_images']:
        body[key]=[str(_checked_path(root,p)) for p in body.get(key,[])]
    if 'tissue_condition_sha256' in body:
        expected=body['tissue_condition_sha256']
        if not isinstance(expected,str) or not re.fullmatch(r'[0-9a-f]{64}',expected):
            raise ValueError('invalid_tissue_condition_sha256')
        if reference is not None:
            raise ValueError('tissue_condition_not_supported_by_frozen_graph')
        if not body['reference_images']:
            raise ValueError('tissue_condition_requires_first_image')
        first=Path(body['reference_images'][0])
        if first.stat().st_size>30*1024*1024 or hashlib.sha256(first.read_bytes()).hexdigest()!=expected:
            raise ValueError('tissue_condition_first_image_mismatch')
    body['config']={k:private[k] for k in ['provider','model','api_key_env','size']}
    panel_binding=_panel_binding(body.get('panel'))
    # Validate everything that can fail BEFORE allocating the output directory, so a
    # rejected request leaves no partial directory or files behind.
    if reference is not None:
        from .manuscript_generation import check_generation_request
        check_generation_request(root, body, reference=reference)
        # A sub-graph carrying a panel identity must equal the canonical panel for
        # its number, including each edge's source/locator (not just endpoints).
        if panel_binding is not None:
            _check_panel_blueprint(root, body, reference, panel_binding)
        # The host owns the sole composition reference; a caller must not inject its
        # own reference images on the canonical path (they could replace the verified
        # layout or smuggle unbound images into the paid call).
        if body.get('reference_images'):
            raise ValueError('raster_reference_images_host_managed: caller-supplied reference_images are rejected on the canonical method-figure path')
        reference_bundle=_prepare_composition_reference(root, body, cfg)
    out=output_dir(root,relative)
    if reference is not None:
        _write_composition_reference(root, out, body, reference_bundle)
        # Save the exact reference PNG bytes to the host archive BEFORE payment so
        # the gate can match the provider's reference_image SHA to this archive
        # even if the project-side copy later moves.
        from .manuscript_generation_archive import archive_reference_image
        ref_png_sha=archive_reference_image(cfg['data_root'],project_id,reference_bundle['png'])
        body['reference_receipt']={'png_sha256':ref_png_sha,'path':body['reference_images'][0]}
    bound=out/'request.json'
    request_bytes=json.dumps(body,ensure_ascii=False,indent=2).encode('utf-8')+b'\n'
    bound.write_bytes(request_bytes)
    # Persist the EXACT paid request bytes to the deployment-root archive BEFORE any
    # payment so a later project-side move/overwrite cannot erase what was sent. The
    # provider records sha256(these bytes) as candidate.request_sha256, so the gate
    # finds the archive directly by that digest. Retrying the same output number is
    # refused only when an archived paid request already exists for this project.
    archive=None
    if reference is not None:
        from .manuscript_generation_archive import archive_request_bytes
        from hashlib import sha256 as _sha256
        digest=_sha256(request_bytes).hexdigest()
        archive=archive_request_bytes(cfg['data_root'],project_id,request_bytes)
        if not archive['created']:
            events=_read_events(cfg['data_root'],project_id,digest)
            if any(event.get('event') in ('dispatched','succeeded') for event in events):
                raise ValueError('generation_request_already_dispatched: this exact paid request is already archived; reuse its receipt instead of paying twice')
    script=ROOT/'.agents/skills/manuscript-to-latex/scripts/generate_method_figure.py'
    python=Path(cfg.get('legacy_root','/home/bxn/projects/auto-research'))/'.venv/bin/python'
    env={k:v for k,v in os.environ.items() if k in ['PATH','LANG','LC_ALL','SSL_CERT_FILE','SSL_CERT_DIR']}
    env.update(PYTHONDONTWRITEBYTECODE='1',ARK_API_KEY=private['api_key'])
    if private['api_key_env']!='ARK_API_KEY':raise ValueError('unsupported_image_credential_ref')
    if archive is not None:
        from .manuscript_generation_archive import append_event
        append_event(cfg['data_root'],project_id,archive['request_sha256'],'dispatched')
    # For enrolled studies the provider consumes the immutable archive bytes, not
    # the editable project-side request.json. Sources and reference images are
    # already absolute in the archived request, so the helper's relative path
    # resolution is unchanged while the exact bytes verified at the gate are the
    # bytes actually sent.
    provider_request = Path(archive['path']) if archive is not None else bound
    try:
        result=subprocess.run([str(python),str(script),'--request',str(provider_request),'--output-dir',str(out/'candidate')],env=env,capture_output=True,timeout=210)
    except Exception as exc:
        if archive is not None:
            from .manuscript_generation_archive import append_event
            append_event(cfg['data_root'],project_id,archive['request_sha256'],'failed',{'error_type':type(exc).__name__})
        raise
    if result.returncode:
        if archive is not None:
            from .manuscript_generation_archive import append_event
            append_event(cfg['data_root'],project_id,archive['request_sha256'],'failed',{'error_type':'SeedreamRequestFailed','returncode':result.returncode})
        raise RuntimeError('seedream_request_failed; inspect candidate/candidate.json; no automatic retry')
    candidate=out/'candidate'/'candidate.json'
    # Bind the real provider receipt only for an enrolled, archived request. The
    # matching is a hard failure (not swallowed): unverifiable provenance must not
    # look paid-clean. Non-enrolled projects keep their original flow untouched.
    if archive is not None:
        from .manuscript_generation_archive import append_event, bind_candidate_receipt
        receipt=json.loads(candidate.read_text())
        bind_candidate_receipt(cfg['data_root'],project_id,archive['request_sha256'],str(candidate),receipt)
        append_event(cfg['data_root'],project_id,archive['request_sha256'],'succeeded',{'image_sha256':receipt.get('sha256')})
    return candidate


def _read_events(data_root,project_id,digest):
    from pathlib import Path as _Path
    path=_Path(data_root)/'generation-requests'/project_id/'events'/(digest+'.jsonl')
    if not path.is_file():
        return []
    events=[]
    for line in path.read_text(encoding='utf-8').splitlines():
        if line.strip():
            try:
                events.append(json.loads(line))
            except ValueError:
                continue
    return events


def _panel_binding(panel):
    from .manuscript_generation import _panel_identity
    if panel is None:
        return None
    if not isinstance(panel, dict):
        raise ValueError('generation_panel_binding_invalid')
    identity = _panel_identity(panel)
    return identity


def _check_panel_blueprint(root, body, reference, panel_binding):
    """Verify the bound sub-graph equals the derived canonical panel exactly."""
    from .legacy import read_verified_file
    from .manuscript_panels import canonical_panels, verify_panel_graph
    blueprint=body['blueprint']
    graph=json.loads(read_verified_file(root,blueprint['path'],blueprint['sha256']))
    declared=(graph.get('semantics') or {})
    if declared.get('panel') != panel_binding['panel'] or declared.get('tag') != panel_binding['tag'] or declared.get('parent_graph_sha256') != panel_binding['parent_graph_sha256']:
        raise ValueError('generation_panel_binding_mismatch')
    from .manuscript_panels import method_figure_layout, load_contract
    if method_figure_layout(load_contract(root,reference)) != 'panels':
        raise ValueError("panel_requires_panel_contract: set method_figure_layout='panels' in the frozen evidence contract")
    group=canonical_panels(root,reference)['group']
    try:
        verify_panel_graph(group,graph,panel_binding['panel'])
    except ValueError as exc:
        raise ValueError(str(exc)) from None

def _prepare_composition_reference(root,body,cfg):
    """Render the deterministic reference in memory, before any directory exists.

    Only the enrolled canonical-graph path (``reference`` bound) reaches here. The
    reference is host-generated, sent to Seedream as the sole bound
    ``reference_image`` and never used as the deliverable; the request prompt keeps
    the existing ``render_prompt`` brief verbatim and only appends the fixed
    reference-retention constraint. Nothing is written until the caller succeeds.
    """
    from .legacy import read_verified_file
    from .manuscript_raster_reference import build_reference
    from .manuscript_generation import render_prompt as render_brief_prompt, normalize_style, resolve_focus
    blueprint=body['blueprint']
    graph=json.loads(read_verified_file(root,blueprint['path'],blueprint['sha256']))
    style=normalize_style(body.get('style'))
    focus=resolve_focus(body.get('focus'),graph)
    # Keep the exact host-rendered brief (style preamble + main-variant title + all
    # node labels and directed edges); append the fixed reference-retention line.
    base_prompt=render_brief_prompt(graph,style,focus)
    python=Path(cfg.get('legacy_root','/home/bxn/projects/auto-research'))/'.venv/bin/python'
    png,prompt,receipt=build_reference(graph,base_prompt,python=python)
    return {'png':png,'prompt':prompt,'receipt':receipt}


def _write_composition_reference(root,out,body,bundle):
    """Persist the pre-rendered reference PNG and receipt, then bind them."""
    directory=out/'reference'
    directory.mkdir(parents=True,exist_ok=False)
    image_path=directory/'composition-reference.png'
    image_path.write_bytes(bundle['png'])
    receipt=dict(bundle['receipt'])
    receipt['path']=image_path.relative_to(root).as_posix()
    (directory/'receipt.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+'\n')
    body['prompt']=bundle['prompt']
    body['reference_images']=[str(image_path)]


def publish_artifact(service,project_id,relative,title,research_context=None,turn_id=None):
    from .formal_contracts import FormalArtifact,FormalRef
    from .contracts import canonical_digest
    service.store.project(project_id,writable=True)
    cfg=service.config;root=workspace(project_id,cfg,service.store)
    # Only explicit result areas may be published. Dataset records and credentials are not public artifacts.
    if relative.split('/')[0] not in {'outputs','figures','manuscript'}:raise ValueError('publish_result_area_required')
    path=_checked_path(root,relative);size=path.stat().st_size
    if size>32*1024*1024:raise ValueError('publish_size_limit')
    sha=hashlib.sha256(path.read_bytes()).hexdigest();blob=read_verified_file(root,relative,sha)
    aid='art_'+canonical_digest([project_id,relative,sha])[:32]
    from .research_link_contracts import ResearchContext
    from .research_links import verify_reference,append_artifact_link
    context=ResearchContext.model_validate(research_context) if research_context is not None else None
    candidate=False
    if path.suffix=='.json' and len(blob)<=2*1024*1024:
        try:candidate=json.loads(blob).get('schema_version')=='pathoreason.innovation-proposal/1'
        except (ValueError,AttributeError):pass
    with service.store.connect() as db:
        actor={'kind':'publication'}
        if turn_id:
            turn=db.execute('SELECT project_id,status FROM turns WHERE id=?',(turn_id,)).fetchone()
            if not turn or turn['project_id']!=project_id or turn['status']!='running':raise Conflict('research_publication_turn_mismatch')
            actor={'kind':'agent','turn_id':turn_id}
        graph_exists=db.execute('SELECT 1 FROM innovation_loops WHERE project_id=? LIMIT 1',(project_id,)).fetchone()
        from .workbench_outcomes import navigation_stage
        analysis=navigation_stage({'source_ref':{'resource_id':relative}})=='analysis'
        existing=db.execute('SELECT 1 FROM artifacts WHERE id=? AND project_id=?',(aid,project_id)).fetchone()
        if context is None and not existing and graph_exists and (candidate or analysis):
            raise ValueError('research_context_required: publish with pinned sources, or relation=independent and a concrete reason')
        if context:
            for ref in context.sources:verify_reference(service,db,project_id,ref)
    import mimetypes
    media=mimetypes.guess_type(path.name)[0] or 'application/octet-stream'
    if path.suffix=='.md':media='text/markdown'
    if path.suffix in ('.tex','.bib'):media='text/plain'
    if media not in {'application/pdf','application/json','text/markdown','text/plain','text/csv','application/zip','image/png','image/jpeg','image/svg+xml'}:raise ValueError('unsupported_artifact_media')
    target=service.data/'artifacts'/project_id/(aid+path.suffix)
    target.parent.mkdir(exist_ok=True)
    if target.is_symlink() or target.exists() and hashlib.sha256(target.read_bytes()).hexdigest()!=sha:raise Conflict('artifact_collision')
    if not target.exists():
        with target.open('xb') as output:output.write(blob)
    artifact=FormalArtifact(id=aid,project_id=project_id,title=title,kind='figure' if media.startswith('image/') else 'report',media_type=media,storage_root='pathoreason_artifacts',relative_path=str(target.relative_to(service.data/'artifacts')),sha256=sha,size_bytes=len(blob),source_ref=FormalRef(project_id=project_id,resource_id=relative,revision=sha),run_ref=None,stage_ref=None,verification_scope='bytes_verified',evidence_role='not_assessed')
    with service.store.connect(True) as db:
        service.store.check_project(db,project_id,writable=True)
        db.execute('INSERT OR IGNORE INTO artifacts VALUES(?,?,?)',(artifact.id,project_id,encoded(artifact)))
        if context:append_artifact_link(service,db,project_id,artifact.id,context,actor)
        value=json.loads(db.execute('SELECT document FROM artifacts WHERE id=?',(artifact.id,)).fetchone()[0])
    return FormalArtifact.model_validate(value)
