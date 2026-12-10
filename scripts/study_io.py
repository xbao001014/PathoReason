"""Explicit study I/O; does not start training or approve scientific outcomes."""
import argparse,json,sys,urllib.request,urllib.error
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from pathoreason.settings import settings
from pathoreason.study_io import fetch_data,generate_image
from pathoreason.bridge_feedback import http_failure
p=argparse.ArgumentParser();p.add_argument('operation',choices=['data','image','publish']);p.add_argument('--project',required=True);p.add_argument('--disease');p.add_argument('--limit',type=int,default=1000);p.add_argument('--output');p.add_argument('--request');p.add_argument('--file');p.add_argument('--title');p.add_argument('--research-context',help='JSON file with relation, pinned sources and reason; use independent with a reason when no link is established');p.add_argument('--turn-id',help='Current running research turn, when publishing from an Agent');args=p.parse_args();cfg=settings()
if args.operation=='data':
 if not args.disease or not args.output:p.error('data requires --disease and --output')
 print(fetch_data(args.project,args.disease,args.limit,args.output,cfg))
elif args.operation=='image':
 if not args.request or not args.output:p.error('image requires --request and --output')
 print(generate_image(args.project,args.request,args.output,cfg))
else:
 if not args.file or not args.title:p.error('publish requires --file and --title')
 token=Path(cfg['data_root'])/'runtime/control/business-token'
 if token.is_symlink() or token.stat().st_mode & 0o077:raise ValueError('bridge_token_permissions')
 body={'project_id':args.project,'relative_path':args.file,'title':args.title}
 if args.research_context:
  from pathoreason.research_link_contracts import ResearchContext
  body['research_context']=ResearchContext.model_validate_json(Path(args.research_context).read_bytes()).model_dump(mode='json')
 if args.turn_id:body['turn_id']=args.turn_id
 req=urllib.request.Request(f"http://127.0.0.1:{cfg['api_port']}/internal/formal/artifacts",data=json.dumps(body).encode(),headers={'Content-Type':'application/json','Authorization':'Bearer '+token.read_text().strip()})
 try:
  with urllib.request.urlopen(req,timeout=30) as r:result=json.load(r)
 except urllib.error.HTTPError as exc:
  print(json.dumps(http_failure(exc),ensure_ascii=False));sys.exit(1)
 print(json.dumps({'artifact_id':result['id'],'citation':'artifact:'+result['id'],'sha256':result['sha256'],'research_links':result.get('research_links',[])},ensure_ascii=False))
