import json
import sqlite3

import pytest

from pathoreason import manuscript_visual_review as visual
from pathoreason import provider_config
from pathoreason.provider_errors import provider_error_code


def test_vision_route_uses_frozen_source_project_and_does_not_change_selection(tmp_path,monkeypatch):
    root=tmp_path/'state';root.mkdir()
    database=root/'pathoreason.sqlite3'
    with sqlite3.connect(database) as db:
        db.executescript('CREATE TABLE turns(id TEXT,project_id TEXT,document TEXT);'
                         'CREATE TABLE project_model_selections(project_id TEXT,document TEXT);')
        db.execute('INSERT INTO turns VALUES(?,?,?)',('turn_a','study_a',json.dumps({
            'model':{'provider':'origin_provider','model':'origin_vision'}})))
        db.execute('INSERT INTO project_model_selections VALUES(?,?)',('study_a',json.dumps({
            'provider_id':'new_provider','model':'new_vision'})))
    def scoped(cfg,pid):return {**cfg,'_provider_id':pid,'provider':{'id':pid,'model':'default'}}
    monkeypatch.setattr(provider_config,'scoped_settings',scoped)
    config={'data_root':str(tmp_path),'project_routing_enabled':True,'provider_profiles_enabled':True,
            'provider':{'id':'legacy_provider','model':'legacy_vision'}}
    before=database.read_bytes()
    frozen=visual.project_vision_settings(config,'study_a','turn_a')
    assert frozen['_provider_id']=='origin_provider' and frozen['provider']['model']=='origin_vision'
    current=visual.project_vision_settings(config,'study_a')
    assert current['_provider_id']=='new_provider' and current['provider']['model']=='new_vision'
    with pytest.raises(ValueError,match='source_project_mismatch'):
        visual.project_vision_settings(config,'study_b','turn_a')
    assert database.read_bytes()==before and config['provider']['id']=='legacy_provider'


def test_preferred_capable_model_is_used_instead_of_legacy_first_model(monkeypatch):
    monkeypatch.setattr(visual,'vision_models',lambda cfg:['legacy_vision','selected_vision'])
    assert visual.default_vision_model({'provider':{'model':'selected_vision'}})=='selected_vision'


def test_balance_error_has_safe_code_without_raw_body():
    secret_error={'name':'APIError','data':{'statusCode':402,'message':'Insufficient Balance SECRET_KEY'}}
    code=provider_error_code(secret_error)
    assert code=='runtime_provider_quota_exceeded' and 'SECRET_KEY' not in code
