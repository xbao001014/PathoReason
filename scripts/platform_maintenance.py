"""Current-turn maintenance request/inspection bridge; never restarts inline."""
import sys,json,urllib.request,urllib.error
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from pathoreason.settings import settings
from pathoreason.platform_maintenance import MaintenanceTool
from pathoreason.bridge_feedback import http_failure
from pydantic import ValidationError

def main():
    cfg=settings()
    try:body=MaintenanceTool.model_validate(json.load(sys.stdin)).model_dump(mode='json')
    except ValidationError as exc:
        print(json.dumps({'error':'invalid_maintenance_arguments','issues':exc.errors(include_input=False,include_context=False,include_url=False)}));return 1
    token=Path(cfg['data_root'])/'runtime/control/guidance-token'
    if token.is_symlink() or token.stat().st_mode&0o077:raise ValueError('bridge_token_unavailable')
    request=urllib.request.Request('http://127.0.0.1:'+str(cfg['api_port'])+'/internal/platform-maintenance',
        data=json.dumps(body).encode(),headers={'Content-Type':'application/json','Authorization':'Bearer '+token.read_text().strip()})
    try:
        with urllib.request.urlopen(request,timeout=30) as response:result=json.load(response)
    except urllib.error.HTTPError as exc:
        print(json.dumps(http_failure(exc),ensure_ascii=False));return 1
    print(json.dumps(result,ensure_ascii=False));return 0

if __name__=='__main__':sys.exit(main())
