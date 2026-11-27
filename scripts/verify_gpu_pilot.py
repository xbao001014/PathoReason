"""Bounded synthetic CUDA smoke in the real sandbox; no research data or ledger."""
import argparse
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import time
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from pathoreason.training_contracts import GpuPilotSpec,GpuExecutionProfile
from pathoreason.training_files import file_digest,atomic
from pathoreason.training_sandbox import run_unit
from pathoreason.training_worker import gpu_binding
from pathoreason.mil_gpu_pilot import verify_report


def main():
    p=argparse.ArgumentParser();p.add_argument('--database',required=True);p.add_argument('--environment',required=True);p.add_argument('--gpu',required=True);p.add_argument('--output',required=True)
    p.add_argument('--aux-loss',action='store_true')
    a=p.parse_args();root=Path(a.output);root.mkdir(parents=True,exist_ok=False)
    with sqlite3.connect(f'file:{a.database}?mode=ro',uri=True) as db:
        environment=json.loads(db.execute('SELECT document FROM training_environments WHERE id=?',(a.environment,)).fetchone()[0])
    code=root/'code';code.mkdir();inputs=root/'inputs';inputs.mkdir();out=root/'output';out.mkdir()
    source=Path(__file__).resolve().parents[1]
    for name in ['gpu_pilot_runner.py','mil_gpu_pilot.py','mil_unit_config.py']:
        shutil.copy2(source/'src/pathoreason'/name,code/name)
    shutil.copy2(source/'src/pathoreason/training_bindings.py',code/'input_bindings.py')
    shutil.copy2(source/'templates/mil-classification/1.0.3/payload/mil_performance.py',code/'mil_performance.py')
    (code/'mil_execution.py').write_text('''import csv,json,time
from pathlib import Path
from types import SimpleNamespace
import torch
class Tiny(torch.nn.Module):
 def __init__(self):super().__init__();self.projection=torch.nn.Linear(4,2)
 def forward(self,x,label=None):return {'logits':self.projection(x.mean(dim=1))}
class Bags(torch.utils.data.Dataset):
 def __init__(self,rows):self.slide_path_list=[r['train_slide_path'] for r in rows];self.labels=[int(r['train_label']) for r in rows]
 def __len__(self):return len(self.labels)
 def __getitem__(self,i):return torch.tensor(json.loads(Path(self.slide_path_list[i]).read_text())),torch.tensor(self.labels[i])
def build_components(config,vendor,device):
 torch.manual_seed(config['General']['seed']);torch.cuda.manual_seed_all(config['General']['seed'])
 model=Tiny().to(device)
 loss_fn=(lambda model,result,y,criterion:criterion(result['logits'],y)+0.01*model.projection.weight.square().mean()) if config['Model'].get('synthetic_aux') else None
 return SimpleNamespace(model=model,optimizer=torch.optim.Adam(model.parameters(),lr=config['Model']['optimizer']['adam_config']['lr']),criterion=torch.nn.CrossEntropyLoss(),config=config,loss_fn=loss_fn)
def trainval_loaders(c):
 rows=list(csv.DictReader(open(c.config['Dataset']['dataset_csv_path'])))
 return torch.utils.data.DataLoader(Bags(rows),batch_size=1,num_workers=0),None
def train_epoch(c,loader,device,epoch):
 start=time.monotonic();losses=[]
 for x,y in loader:
  x=x.to(device).float();y=y.to(device).long();c.optimizer.zero_grad();result=c.model(x,label=y)
  loss=c.loss_fn(c.model,result,y,c.criterion) if c.loss_fn else c.criterion(result['logits'],y)
  loss.backward();c.optimizer.step();losses.append(float(loss.detach()))
 return sum(losses)/len(losses),time.monotonic()-start
''')
    files=[]
    for i in range(4):
        f=inputs/f'training-{i}.json';f.write_text(json.dumps([[0.5+i,1.,-0.5,2.]]*(8*(i+1))))
        files.append(dict(id=f'bag-{i}',path=str(f),role='development',sha256=file_digest(f)))
    excluded=root/'validation-never-mounted.json';excluded.write_text('[99]')
    split=inputs/'split.csv';split.write_text('train_slide_path,train_label,val_slide_path,val_label\n'+'\n'.join(f"{f['path']},{i%2},{excluded},0" for i,f in enumerate(files))+'\n')
    files.append(dict(id='split',path=str(split),role='development',sha256=file_digest(split)))
    spec=GpuPilotSpec(parent_experiment_id='synthetic_parent',parent_plan_digest='a'*64,
        profiles=[GpuExecutionProfile(),GpuExecutionProfile(cpu_prefetch=2),GpuExecutionProfile(cpu_prefetch=2,gpu_prefetch=1),GpuExecutionProfile(precision='bf16',cpu_prefetch=2,gpu_prefetch=1)]).model_dump()
    parameters=dict(model_name='SYNTHETIC',seed=42,num_epochs=1,in_dim=4,lr=0.0002,weight_decay=0.0001)
    if a.aux_loss:parameters['model_extra']={'synthetic_aux':True}
    manifest=dict(files=files,parameters=parameters,phase='fit',unit_id='synthetic_unit',split_input_id='split',snapshot_id='b'*64,gpu_uuid=a.gpu,gpu_pilot=spec,pilot_samples=[f'bag-{i}' for i in range(4)])
    atomic(inputs/'manifest.json',manifest)
    # Verify validation bytes stay unavailable to the pilot in the OS sandbox.
    runner=code/'gpu_pilot_runner.py';runner.write_text(runner.read_text().replace("if __name__=='__main__':main()",f'''if __name__=='__main__':
    main()
    try:Path({str(excluded)!r}).read_bytes()
    except PermissionError:Path(os.environ['PATHOREASON_OUTPUT_DIR'],'train-only-proof.json').write_text('{{"validation_blocked":true,"synthetic":true}}')
    else:raise AssertionError('validation bytes exposed')
'''))
    started=time.monotonic();seconds=90.
    run_unit(environment=environment,code=code,inputs=inputs,output=out,entrypoint='gpu_pilot_runner.py',args=['cuda:0'],
        shared_files=[f['path'] for f in files],gpu=gpu_binding(a.gpu),allowance=seconds,
        check_limits=lambda:(True,max(0,seconds-(time.monotonic()-started))),memory_gib=8,
        record_launch=lambda receipt:atomic(root/'launch.json',receipt))
    report=json.loads((out/'gpu-pilot.json').read_text());profile=verify_report(report,spec,dict(id=manifest['unit_id'],parameters=parameters,pilot_samples=manifest['pilot_samples']),manifest['snapshot_id'],a.gpu)
    assert json.loads((out/'train-only-proof.json').read_text())['validation_blocked']
    atomic(root/'acceptance.json',dict(synthetic=True,status='passed',seconds=time.monotonic()-started,selected_profile=profile,report_sha256=file_digest(out/'gpu-pilot.json'),research_training_started=False))
    print(json.dumps(json.loads((root/'acceptance.json').read_text())))


if __name__=='__main__':main()
