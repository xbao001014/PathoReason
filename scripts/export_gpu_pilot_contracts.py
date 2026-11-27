"""Export the GPU pilot contract version without rewriting historical schemas."""
import ast
import json
from pathlib import Path
from pathoreason.training_contracts import TrainingPlan,TrainingUnit,TrainingView,TrainingToolInput,GpuExecutionProfile,GpuPilotSpec

root=Path(__file__).resolve().parents[1]
# Reuse the existing structural renderer without executing its historical exports.
tree=ast.parse((root/'scripts/export_web_types.py').read_text())
function=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='ts')
namespace={'json':json}
exec(compile(ast.Module(body=[function],type_ignores=[]),'export_web_types.ts','exec'),namespace)
lines=(root/'apps/web/src/generated.ts').read_text().splitlines()
target=root/'contracts/p5-gpu-pilot';target.mkdir(exist_ok=True)
for model in [TrainingPlan,TrainingUnit,TrainingView,TrainingToolInput,GpuExecutionProfile,GpuPilotSpec]:
    schema=model.model_json_schema()
    (target/(model.__name__+'.schema.json')).write_text(json.dumps(schema,ensure_ascii=False,indent=2)+'\n')
    prefix='export type '+model.__name__+' = '
    index=next((i for i,line in enumerate(lines) if line.startswith(prefix)),None)
    if index is not None:lines[index]=prefix+namespace['ts'](schema)+';'
    elif model in [GpuExecutionProfile,GpuPilotSpec]:lines.append(prefix+namespace['ts'](schema)+';')
(root/'apps/web/src/generated.ts').write_text('\n'.join(lines)+'\n')
print('GPU pilot schemas and TypeScript types exported')
