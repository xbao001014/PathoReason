"""Build an explicit file-level training plan from researcher-supplied identities."""
import argparse,json,re
from pathlib import Path
from .training_contracts import TrainingInput,TrainingPlan
from .training_files import InputVerifier,canonical,validate_input_references


def bind_references(plan,groups,allowed_roots,verifier):
    """Groups map an existing manifest/CSV input ID to explicit TrainingInput records.

    Subject IDs, split roles and prior exposures are authored by the researcher,
    never inferred from filenames by the platform. The output is a new plan.
    """
    result=TrainingPlan.model_validate(plan).model_dump()
    original={f['id']:f for f in result['inputs']};files=dict(original);members={}
    for value in original.values():
        path=canonical(value['path'])
        if not any(path.is_relative_to(root) for root in allowed_roots):raise ValueError('training_input_outside_project')
        verifier.verify(path,value['sha256'],error='training_input_digest_changed')
    if not isinstance(groups,dict) or set(groups)-original.keys():raise ValueError('training_reference_parent_not_registered')
    for parent,items in groups.items():
        if not isinstance(items,list):raise ValueError('training_reference_records_required')
        members[parent]=[]
        for raw in items:
            if not isinstance(raw,dict):raise ValueError('training_reference_records_required')
            p=canonical(raw.get('path',''))
            if not any(p.is_relative_to(root) for root in allowed_roots):raise ValueError('training_input_outside_project')
            # Validate identities and split roles before spending time on large bytes.
            value=TrainingInput.model_validate({**raw,'sha256':raw.get('sha256') or '0'*64}).model_dump()
            value['sha256']=verifier.verify(p,raw.get('sha256'),error='training_input_digest_changed')
            if value['id'] in files and files[value['id']]!=value:raise ValueError('duplicate_training_identity')
            files[value['id']]=value;members[parent].append(value['id'])
            if len(files)>100000:raise ValueError('training_input_count_limit')
    result['inputs']=list(files.values())
    for unit in result['units']:
        unit['input_ids']=list(dict.fromkeys([*unit['input_ids'],*[child for parent in unit['input_ids'] for child in members.get(parent,[])]]))
    result=TrainingPlan.model_validate(result).model_dump()
    validate_input_references(result)
    return result


def main():
    from .settings import settings
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project-id',required=True);parser.add_argument('--plan',required=True)
    parser.add_argument('--references',required=True);parser.add_argument('--output',required=True)
    args=parser.parse_args();config=settings()
    if not re.fullmatch(r'prj_[a-zA-Z0-9]+',args.project_id):raise ValueError('training_project_id_invalid')
    data=Path(config['data_root']);project=canonical(data/'projects'/args.project_id)
    def project_file(raw):
        p=canonical(Path(raw) if Path(raw).is_absolute() else project/raw)
        if not p.is_relative_to(project):raise ValueError('training_plan_path_outside_project')
        return p
    plan_path=project_file(args.plan);references_path=project_file(args.references);output=project_file(args.output)
    if output.exists():raise ValueError('training_output_already_exists')
    allowed=[project,data/'studies'/args.project_id,*[canonical(p) for p in config.get('training_input_roots',[])]]
    verifier=InputVerifier(data/'training/input-digests.json')
    plan=bind_references(json.loads(plan_path.read_text()),json.loads(references_path.read_text()),allowed,verifier)
    with output.open('x') as f:json.dump(plan,f,ensure_ascii=False,indent=2)
    verifier.save()
    print(json.dumps({'output':str(output),'input_count':len(plan['inputs']),'full_hash_reads':verifier.hash_reads,'cache_hits':verifier.cache_hits,'training_started':False},ensure_ascii=False))
