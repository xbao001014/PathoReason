"""Shared scientific configuration for pilot and formal MIL entrypoints."""


def runtime_compatibility():
    import torch
    torch.backends.mha.set_fastpath_enabled(False)
    try:
        from torch._native.registry import deregister_op_overrides
    except ImportError:
        return
    deregister_op_overrides(disable_dsl_names=['triton'])


def configuration(params,csv_path):
    return {
        'General': {'MODEL_NAME':params['model_name'],'seed':params['seed'],'num_classes':params.get('num_classes',2),
                    'num_epochs':params['num_epochs'],'num_workers':0,'best_model_metric':'macro_auc','earlystop':{'use':False}},
        'Model': {'in_dim':params.get('in_dim',2560),'dropout':params.get('dropout',0.1),
                  'act':params.get('act','relu'),'criterion':'ce',
                  'optimizer':{'which':'adam','adam_config':{'lr':params['lr'],'weight_decay':params['weight_decay']}},
                  'scheduler':{'which':'none','warmup':0},**(params.get('model_extra') or {})},
        'Dataset': {'dataset_csv_path':csv_path,'balanced_sampler':{'use':False,'replacement':True}},
    }
