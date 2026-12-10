"""Small explicit U-Net adapter, independent of the research job controller.

Task-local copies are executed by the existing controlled training service.
This module does not select data, launch jobs, or authorize evaluation.
"""
from __future__ import annotations

import json
import math
from pathlib import Path


def build_model(num_classes, channels=16):
    import torch
    from torch import nn
    if type(num_classes) is not int or not 2 <= num_classes <= 128 or channels not in (8, 16, 32, 64):
        raise ValueError('segmentation_model_dimensions_invalid')

    class Block(nn.Sequential):
        def __init__(self, inputs, outputs):
            super().__init__(nn.Conv2d(inputs, outputs, 3, padding=1), nn.ReLU(),
                             nn.Conv2d(outputs, outputs, 3, padding=1), nn.ReLU())

    class UNet(nn.Module):
        def __init__(self):
            super().__init__()
            self.encoder1=Block(3,channels);self.encoder2=Block(channels,channels*2)
            self.bottleneck=Block(channels*2,channels*4)
            self.decoder2=Block(channels*6,channels*2);self.decoder1=Block(channels*3,channels)
            self.head=nn.Conv2d(channels,num_classes,1)

        def forward(self, x):
            e1=self.encoder1(x);e2=self.encoder2(nn.functional.max_pool2d(e1,2))
            b=self.bottleneck(nn.functional.max_pool2d(e2,2))
            d2=self.decoder2(torch.cat([nn.functional.interpolate(b,size=e2.shape[-2:],mode='bilinear',align_corners=False),e2],dim=1))
            d1=self.decoder1(torch.cat([nn.functional.interpolate(d2,size=e1.shape[-2:],mode='bilinear',align_corners=False),e1],dim=1))
            return self.head(d1)

    return UNet()


def preflight(num_classes=4, channels=8):
    import torch
    torch.manual_seed(17)
    torch.set_num_threads(1)
    model=build_model(num_classes,channels)
    x=torch.randn(1,3,33,35);target=torch.zeros((1,33,35),dtype=torch.long)
    target[:,0,:]=255
    output=model(x)
    loss=torch.nn.functional.cross_entropy(output,target,ignore_index=255)
    loss.backward()
    if output.shape!=(1,num_classes,33,35) or not torch.isfinite(loss) or not all(
            p.grad is not None and torch.isfinite(p.grad).all() for p in model.parameters()):
        raise ValueError('segmentation_synthetic_preflight_failed')
    return {'schema_version':'pathoreason.segmentation-preflight/1','status':'passed',
            'scope':'synthetic_forward_loss_backward','output_shape':list(output.shape),
            'loss':float(loss.detach()),'parameter_count':sum(p.numel() for p in model.parameters()),
            'real_data_read':False,'scientific_validation':False,'execution_authorized':False}


def run(config_path, output_dir, phase='fit', *, checkpoint_path=None):
    import numpy as np
    import torch
    try:
        from .segmentation_data import validate_segmentation_manifest,load_tile,semantic_metrics
    except ImportError:
        from segmentation_data import validate_segmentation_manifest,load_tile,semantic_metrics
    cfg=json.loads(Path(config_path).read_text(encoding='utf-8'))
    manifest_path=Path(cfg['dataset_manifest'])
    manifest=validate_segmentation_manifest(json.loads(manifest_path.read_text(encoding='utf-8')))
    if phase not in ('fit','evaluate'):
        raise ValueError('segmentation_phase_invalid')
    splits={r['split'] for r in manifest['tiles']}
    if phase=='fit' and ('test' in splits or not {'train','val'}.issubset(splits)):
        raise ValueError('segmentation_fit_requires_train_val_only_manifest')
    if phase=='evaluate' and splits!={'test'}:
        raise ValueError('segmentation_evaluate_requires_test_only_manifest')
    torch.manual_seed(int(cfg.get('seed',0)))
    epochs=cfg.get('epochs',1)
    if type(epochs) is not int or not 1<=epochs<=1000:
        raise ValueError('segmentation_epoch_count_invalid')
    if cfg.get('device','cpu') not in ('cpu','cuda'):
        raise ValueError('segmentation_device_invalid')
    lr=float(cfg.get('lr',1e-3))
    if not math.isfinite(lr) or lr<=0:
        raise ValueError('segmentation_learning_rate_invalid')
    device=torch.device(cfg.get('device','cpu'))
    model=build_model(len(manifest['classes']),cfg.get('channels',16)).to(device)
    ignore=manifest.get('ignore_index',255)
    out=Path(output_dir);out.mkdir(parents=True,exist_ok=True)

    def tensors(row):
        image,target=load_tile(row,manifest)
        image=torch.from_numpy(np.asarray(image).copy().transpose(2,0,1)).float().unsqueeze(0)/255.
        label=torch.from_numpy(target.astype(np.int64)).unsqueeze(0)
        if not torch.any(label!=ignore):raise ValueError('segmentation_tile_has_no_supervised_pixels')
        return image.to(device),label.to(device)

    def evaluate(rows):
        groups={};model.eval()
        with torch.no_grad():
            for row in rows:
                x,y=tensors(row);prediction=model(x).argmax(1)[0].cpu().numpy()
                metric=semantic_metrics(y[0].cpu().numpy(),prediction,len(manifest['classes']),ignore)
                groups.setdefault(row['subject_id'],[]).append(metric)
        # Each patient has equal weight regardless of its number of sampled tiles.
        patient_scores=[sum(v['macro_dice'] for v in values)/len(values) for values in groups.values()]
        return {'macro_patient_dice':sum(patient_scores)/len(patient_scores),
                'patients':len(groups),'tiles':sum(len(v) for v in groups.values()),
                'per_patient':[{'subject_id':key,'tiles':value} for key,value in groups.items()]}

    if phase=='evaluate':
        checkpoint=torch.load(checkpoint_path or cfg['checkpoint'],map_location=device,weights_only=True)
        if checkpoint.get('classes')!=manifest['classes']:
            raise ValueError('segmentation_checkpoint_class_mapping_changed')
        model.load_state_dict(checkpoint['model'])
        result=evaluate(manifest['tiles'])
    else:
        optimizer=torch.optim.AdamW(model.parameters(),lr=lr)
        history=[];best=-1.
        for epoch in range(epochs):
            model.train();losses=[]
            for row in manifest['tiles']:
                if row['split']!='train':continue
                x,y=tensors(row);optimizer.zero_grad()
                loss=torch.nn.functional.cross_entropy(model(x),y,ignore_index=ignore)
                if not torch.isfinite(loss):raise ValueError('segmentation_nonfinite_loss')
                loss.backward();optimizer.step();losses.append(float(loss.detach()))
            validation=evaluate([r for r in manifest['tiles'] if r['split']=='val'])
            history.append({'epoch':epoch+1,'train_loss':sum(losses)/len(losses),**validation})
            if validation['macro_patient_dice']>best:
                best=validation['macro_patient_dice']
                torch.save({'model':model.state_dict(),'classes':manifest['classes'],'epoch':epoch+1},out/'checkpoint.pt')
            (out/'history.json').write_text(json.dumps(history),encoding='utf-8')
        result={'best_val_macro_patient_dice':best,'epochs':epochs,'history':history}
    result={'schema_version':'pathoreason.segmentation-result/1','phase':phase,
            'metric_aggregation':'mean tile macro Dice within each patient, then equal-weight patient mean',**result}
    (out/'metrics.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    return result
