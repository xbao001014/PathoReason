"""Export additive maintenance schemas; preserve all historical snapshots."""
import json
from pathlib import Path
from pathoreason.platform_maintenance import MaintenanceRecovery, MaintenanceTool
from pathoreason.goals import GoalWait, GoalBlocker, GoalCheckpoint

root=Path(__file__).resolve().parents[1]/'contracts/p5-platform-maintenance'
root.mkdir(exist_ok=True)
for model in (MaintenanceRecovery,MaintenanceTool,GoalWait,GoalBlocker,GoalCheckpoint):
    (root/(model.__name__+'.schema.json')).write_text(json.dumps(model.model_json_schema(),ensure_ascii=False,indent=2)+'\n')
print('Exported platform maintenance schemas')
