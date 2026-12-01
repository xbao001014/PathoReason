"""Detached worker: tests and reload only this configured application deployment."""
import sys
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from pathoreason.settings import settings
from pathoreason.persistence import Store
from pathoreason.platform_maintenance import PlatformMaintenance
from pathoreason.platform_maintenance_worker import Deployment,run_job

if __name__=='__main__':
    cfg=settings();data=Path(cfg['data_root'])
    service=SimpleNamespace(config=cfg,data=data,store=Store(data/'state/pathoreason.sqlite3'))
    manager=PlatformMaintenance(service)
    pending=[sys.argv[1]];processed=set()
    while pending:
        rid=pending.pop(0)
        if not run_job(manager,rid,Deployment(manager)):break
        processed.add(rid)
        pending=[p.stem for p in sorted(manager.directory.glob('maint_*.json'))
                 if p.stem not in processed and manager.get(p.stem)['status'] not in ('completed','failed','cancelled')]
