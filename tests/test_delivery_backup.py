import importlib.util,json,sqlite3
from pathlib import Path
import pytest

spec=importlib.util.spec_from_file_location('delivery_backup',Path(__file__).resolve().parents[1]/'scripts/backup_delivery.py')
backup=importlib.util.module_from_spec(spec);spec.loader.exec_module(backup)

@pytest.mark.parametrize('status',['completed','failed','cancelled','stopped','interrupted','budget_exhausted'])
def test_terminal_attempts_allow_backup(tmp_path,status):
    path=tmp_path/'state.sqlite3'
    with sqlite3.connect(path) as db:
        db.executescript('CREATE TABLE turns(status TEXT); CREATE TABLE research_goals(document TEXT); CREATE TABLE training_attempts(document TEXT); CREATE TABLE context_operations(status TEXT);')
        db.execute('INSERT INTO training_attempts VALUES(?)',(json.dumps({'status':status}),))
    assert len(backup.platform_state(path))==64

@pytest.mark.parametrize('status',['running','unknown','queued'])
def test_active_or_unknown_attempts_block_backup(tmp_path,status):
    path=tmp_path/'state.sqlite3'
    with sqlite3.connect(path) as db:
        db.executescript('CREATE TABLE turns(status TEXT); CREATE TABLE research_goals(document TEXT); CREATE TABLE training_attempts(document TEXT); CREATE TABLE context_operations(status TEXT);')
        db.execute('INSERT INTO training_attempts VALUES(?)',(json.dumps({'status':status}),))
    with pytest.raises(RuntimeError,match='research_busy_backup_skipped'):backup.platform_state(path)
