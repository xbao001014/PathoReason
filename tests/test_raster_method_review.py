from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess
import sys
import zlib

import pytest
from test_manuscript_semantics import packet
from pathoreason.manuscript_figures import check_figures


def png(width=300,height=200):
    def chunk(kind,payload):
        return len(payload).to_bytes(4,'big')+kind+payload+zlib.crc32(kind+payload).to_bytes(4,'big')
    rows=(b'\0'+b'\xff\xff\xff'*width)*height
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',width,height,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(rows))+chunk(b'IEND',b'')


def raster_packet(packet):
    root,ref,spec,manifest,body,put,_=packet
    graph=spec['graph']
    image=put('manuscript/method.png',png())
    receipt=put('manuscript/candidate.json',{'schema':'method-figure-candidate/1.0',
                 'status':'pending_review','sha256':image['sha256'],'image':'method.png'})
    figure=manifest['figures'][0]
    figure.update(kind='illustration',file=image['path'],sha256=image['sha256'],generation=receipt)
    review={'schema_version':'pathoreason.raster-method-review/1','status':'passed',
            'review_method':'multimodal','reviewer':'synthetic test fixture',
            'image_sha256':image['sha256'],'graph_sha256':figure['diagram']['sha256'],'image_dimensions':[300,200],
            'nodes':{name:{'status':'passed','finding':'Synthetic node coverage fixture'} for name in graph['nodes']},
            'edges':[{**{k:e[k] for k in ('from','to')},'status':'passed','finding':'Synthetic edge coverage fixture',
                      'from_point':[20,30],'to_point':[100,120]} for e in graph['edges']],
            'caption_status':'passed'}
    figure['visual_review']=put('manuscript/visual-review.json',review)
    body=body.replace('](figure.svg)','](method.png)')
    return root,ref,manifest,body,review,put


def validate(candidate):
    root,ref,manifest,body,_,_=candidate
    return check_figures(root,'manuscript/draft.md',body.encode(),manifest,semantic_contract=ref)


def test_generated_original_png_passes_semantic_gate_without_svg(packet):
    candidate=raster_packet(packet)
    report=validate(candidate)
    assert report['semantics']['mode']=='instance'
    assert report['figures'][0]['file'].endswith('.png')
    assert report['figures'][0]['diagram_edges']==24


@pytest.mark.parametrize('damage,error',[
    ('missing_edge','raster_visual_edge_coverage'),
    ('missing_node','raster_visual_node_coverage'),
    ('wrong_image','raster_visual_review_version_mismatch'),
    ('wrong_graph','raster_visual_review_version_mismatch'),
    ('outside_point','raster_visual_endpoint_outside_image'),
    ('unresolved','raster_visual_edge_unresolved'),
])
def test_incomplete_or_stale_visual_reviews_are_blocked(packet,damage,error):
    candidate=raster_packet(packet)
    root,ref,manifest,body,review,put=candidate
    if damage=='missing_edge':review['edges'].pop()
    if damage=='missing_node':review['nodes'].pop('query')
    if damage=='wrong_image':review['image_sha256']='0'*64
    if damage=='wrong_graph':review['graph_sha256']='0'*64
    if damage=='outside_point':review['edges'][0]['to_point']=[400,100]
    if damage=='unresolved':review['edges'][0]['status']='blocked'
    manifest['figures'][0]['visual_review']=put('manuscript/changed-review.json',review)
    with pytest.raises(ValueError,match=error):validate(candidate)


def test_generation_receipt_must_bind_actual_original(packet):
    candidate=raster_packet(packet)
    root,_,manifest,_,_,put=candidate
    manifest['figures'][0]['generation']=put('manuscript/stale-generation.json',{'status':'pending_review','sha256':'0'*64})
    with pytest.raises(ValueError,match='raster_generation_image_mismatch'):validate(candidate)


def test_svg_cli_requires_explicit_enablement(tmp_path):
    repo=Path(__file__).resolve().parents[1]
    cli=repo/'scripts/manuscript_figures.py'
    command=[sys.executable,str(cli),'diagram','--graph',str(tmp_path/'missing.json'),'--svg',str(tmp_path/'diagram.svg')]
    process=subprocess.run(command,text=True,capture_output=True)
    assert process.returncode==1
    assert 'svg_generation_requires_explicit_opt_in' in process.stdout
    assert not (tmp_path/'diagram.svg').exists()
