"""Task routing and segmentation geometry regressions, without a live service."""
import copy
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from pathoreason.research_tasks import resolve_research_task, profile_stages
from pathoreason.segmentation_data import rasterize_annotations, semantic_metrics, validate_segmentation_manifest, load_tile


def intent(task, kinds, route='baseline_improvement'):
    return {'objective': 'Study a pathology cohort', 'task_type': task, 'research_route': route,
            'endpoint': 'research target', 'selection_reason': 'Output and available annotation match this task',
            'assets': [{'kind': k, 'source': 'verified input manifest', 'status': 'observed'} for k in kinds]}


def polygon(label, x1, y1, x2, y2, holes=None):
    rings = [[[x1,y1],[x2,y1],[x2,y2],[x1,y2],[x1,y1]], *(holes or [])]
    return {'type':'Feature','properties':{'classification':{'name':label}},
            'geometry':{'type':'Polygon','coordinates':rings}}


def collection(*features):
    return {'type':'FeatureCollection','features':list(features)}


class RoutingTests(unittest.TestCase):
    def test_classification_and_comparison_do_not_require_innovation(self):
        r=resolve_research_task(intent('mil_classification',['slide_features','patient_labels','subject_mapping'],'method_comparison'))
        self.assertEqual(r['adapter']['template_family'],'mil-classification')
        self.assertEqual(r['status'],'preparation_available')
        self.assertEqual(r['workflow']['stages'],['data','baseline','analysis','manuscript'])
        self.assertFalse(r['execution_authorized']);self.assertFalse(r['execution_ready'])

    def test_region_annotations_route_to_segmentation_with_partial_label_check(self):
        q=intent('semantic_segmentation',['wsi','region_polygons','subject_mapping'])
        q['objective']='HCC treatment-response cohort, now study the tissue masks'
        r=resolve_research_task(q)
        self.assertEqual(r['adapter']['template_family'],'semantic-segmentation')
        self.assertIn('ignore_unannotated_pixels',r['preparation_checks'])
        self.assertNotIn('AUROC',r['adapter']['metrics'])

    def test_reported_assets_and_wrong_label_granularity_are_not_verified(self):
        q=intent('semantic_segmentation',['wsi','patient_labels','subject_mapping'])
        q['assets'].append({'kind':'region_polygons','status':'reported','source':'a note'})
        r=resolve_research_task(q)
        self.assertEqual(r['status'],'needs_data')
        self.assertIn(['region_polygons','semantic_masks'],r['missing_inputs'])

    def test_survival_and_instances_never_fall_back_to_mil(self):
        for task in ['survival','instance_segmentation','object_detection']:
            r=resolve_research_task(intent(task,['wsi','patch_features','patient_labels','subject_mapping']))
            self.assertEqual(r['status'],'adapter_not_implemented')
            self.assertIsNone(r['adapter']['template_family'])

    def test_unspecified_task_needs_a_choice_even_when_features_exist(self):
        r=resolve_research_task(intent('unspecified',['patch_features','subject_mapping']))
        self.assertEqual(r['status'],'needs_task_choice')

    def test_legacy_stages_and_frozen_profile(self):
        old=[('data','original data'),('baseline','original baseline'),('innovation','original innovation')]
        self.assertEqual(profile_stages({},old),old)
        profile=resolve_research_task(intent('mil_classification',[],'method_comparison'))
        self.assertNotIn('innovation',dict(profile_stages({'research_profile':profile},old)))
        profile['workflow']['stages'].append('innovation')
        with self.assertRaisesRegex(ValueError,'definition_changed'):
            profile_stages({'research_profile':profile},old)


class SegmentationTests(unittest.TestCase):
    classes={'Tumor':0,'Stroma':1}

    def test_scale_origin_and_unknown_pixels(self):
        doc=collection(polygon('Tumor',100,200,104,204))
        mask=rasterize_annotations(doc,self.classes,x=100,y=200,width=3,height=3,downsample=2)
        np.testing.assert_array_equal(mask,[[0,0,255],[0,0,255],[255,255,255]])

    def test_holes_remain_ignored(self):
        hole=[[1,1],[3,1],[3,3],[1,3],[1,1]]
        doc=collection(polygon('Tumor',0,0,4,4,[hole]))
        mask=rasterize_annotations(doc,self.classes,x=0,y=0,width=4,height=4,downsample=1)
        self.assertEqual(int((mask==255).sum()),4)
        self.assertEqual(int((mask==0).sum()),12)

    def test_overlap_requires_explicit_resolution(self):
        doc=collection(polygon('Tumor',0,0,3,3),polygon('Stroma',1,1,4,4))
        args=dict(x=0,y=0,width=4,height=4,downsample=1)
        with self.assertRaisesRegex(ValueError,'overlapping_classes'):
            rasterize_annotations(doc,self.classes,**args)
        mask=rasterize_annotations(doc,self.classes,**args,overlap_priority=['Stroma','Tumor'])
        self.assertEqual(mask[1,1],0);self.assertEqual(mask[3,3],1)

    def test_exhaustive_background_is_limited_to_reviewed_area(self):
        reviewed=polygon('Tumor',0,0,3,3)['geometry']
        mask=rasterize_annotations(collection(polygon('Tumor',0,0,1,1)),self.classes,
            x=0,y=0,width=4,height=4,downsample=1,reviewed_region=reviewed,background_class='Stroma')
        self.assertEqual(mask[0,0],0);self.assertEqual(mask[2,2],1);self.assertEqual(mask[3,3],255)

    def test_metrics_exclude_unknown_and_do_not_reward_absent_classes(self):
        r=semantic_metrics(np.array([[0,255],[0,0]]),np.array([[0,1],[0,0]]),2)
        self.assertEqual(r['macro_dice'],1)
        self.assertIsNone(r['per_class'][1]['dice'])
        self.assertEqual(r['annotated_pixel_coverage'],.75)
        empty=semantic_metrics(np.full((2,2),255),np.zeros((2,2),dtype=int),2)
        self.assertIsNone(empty['macro_dice'])

    def test_patient_split_and_image_mask_alignment(self):
        with tempfile.TemporaryDirectory() as tmp:
            image=Path(tmp)/'image.png';mask=Path(tmp)/'mask.png'
            Image.new('RGB',(8,8)).save(image);Image.fromarray(np.zeros((8,8),dtype=np.uint8)).save(mask)
            row={'id':'tile1','subject_id':'p1','slide_id':'s1','split':'train','image_path':str(image),'mask_path':str(mask)}
            m={'schema_version':'pathoreason.segmentation-dataset/1','classes':self.classes,'tiles':[row]}
            validate_segmentation_manifest(m);im,lab=load_tile(row,m)
            self.assertEqual(im.size,(8,8));self.assertEqual(lab.shape,(8,8))
            m['tiles'].append({**row,'id':'tile2','split':'val'})
            with self.assertRaisesRegex(ValueError,'patient_split_leakage'):
                validate_segmentation_manifest(m)
            Image.fromarray(np.zeros((4,4),dtype=np.uint8)).save(mask)
            with self.assertRaisesRegex(ValueError,'misaligned'):
                load_tile(row,m)


if __name__=='__main__':
    unittest.main()
