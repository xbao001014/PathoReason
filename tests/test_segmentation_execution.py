import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

try:
    import torch
except ImportError:
    torch=None

from pathoreason.segmentation_execution import preflight,run


@unittest.skipIf(torch is None,'Torch is needed for the adapter execution check')
class SegmentationExecutionTests(unittest.TestCase):
    def setUp(self):
        torch.set_num_threads(1)

    def fixture(self,root,split):
        image=root/(split+'.png');mask=root/(split+'-mask.png')
        pixels=np.zeros((16,16,3),dtype=np.uint8);pixels[:,:8]=[200,20,20];pixels[:,8:]=[20,200,20]
        labels=np.zeros((16,16),dtype=np.uint8);labels[:,8:]=1
        Image.fromarray(pixels).save(image);Image.fromarray(labels).save(mask)
        return {'id':split,'subject_id':split,'slide_id':split,'split':split,
                'image_path':str(image),'mask_path':str(mask)}

    def test_synthetic_forward_backward_and_odd_size(self):
        result=preflight()
        self.assertEqual(result['output_shape'],[1,4,33,35])
        self.assertFalse(result['real_data_read'])
        self.assertGreater(result['parameter_count'],0)

    def test_fit_checkpoint_and_separate_evaluation(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);classes={'a':0,'b':1}
            train=self.fixture(root,'train');val=self.fixture(root,'val');test=self.fixture(root,'test')
            manifest=root/'trainval.json'
            manifest.write_text(json.dumps({'schema_version':'pathoreason.segmentation-dataset/1','classes':classes,'tiles':[train,val]}))
            cfg=root/'config.json';cfg.write_text(json.dumps({'dataset_manifest':str(manifest),'channels':8,'epochs':1}))
            output=root/'fit';fitted=run(cfg,output)
            self.assertTrue((output/'checkpoint.pt').is_file())
            self.assertEqual(fitted['history'][0]['patients'],1)
            manifest.write_text(json.dumps({'schema_version':'pathoreason.segmentation-dataset/1','classes':classes,'tiles':[test]}))
            cfg.write_text(json.dumps({'dataset_manifest':str(manifest),'channels':8,'checkpoint':str(output/'checkpoint.pt')}))
            evaluated=run(cfg,root/'evaluation','evaluate')
            self.assertEqual(evaluated['patients'],1)
            self.assertTrue(0<=evaluated['macro_patient_dice']<=1)
            # Exercise the task-local runner against the supervisor's actual
            # dependency interface, rather than assuming checkpoints are inputs.
            cfg.write_text(json.dumps({'dataset_manifest':str(manifest),'channels':8,'checkpoint_unit_id':'fit_0'}))
            binding=root/'binding.json'
            binding.write_text(json.dumps({'phase':'evaluate','files':[{'path':str(p)} for p in
                [cfg,manifest,Path(test['image_path']),Path(test['mask_path'])]],'dependencies':[
                    {'unit_id':'fit_0','name':'checkpoint.pt','path':str(output/'checkpoint.pt')}] }))
            runner=Path(__file__).resolve().parents[1]/'templates/semantic-segmentation/1.0.0/payload/runner.py'
            receipt=subprocess.run([sys.executable,str(runner),'train','--config',str(cfg),'--phase','evaluate'],
                env={**os.environ,'PATHOREASON_INPUT_MANIFEST':str(binding),'PATHOREASON_OUTPUT_DIR':str(root/'runner-evaluation')},
                capture_output=True,text=True,timeout=30)
            self.assertEqual(receipt.returncode,0,receipt.stderr)
            self.assertEqual(json.loads((root/'runner-evaluation/metrics.json').read_text())['patients'],1)
            with self.assertRaisesRegex(ValueError,'train_val_only'):
                run(cfg,root/'wrong-fit')
            cfg.write_text(json.dumps({'dataset_manifest':str(manifest),'channels':8,'checkpoint':str(output/'checkpoint.pt')}))
            manifest.write_text(json.dumps({'schema_version':'pathoreason.segmentation-dataset/1','classes':{'b':0,'a':1},'tiles':[test]}))
            with self.assertRaisesRegex(ValueError,'class_mapping_changed'):
                run(cfg,root/'wrong-evaluation','evaluate')


if __name__=='__main__':unittest.main()
