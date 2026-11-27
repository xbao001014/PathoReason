"""Only bounded resource trials; no formal epochs, validation or checkpoints."""
import json
import os
import sys
from pathlib import Path
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
from input_bindings import resolve_split_input
from mil_unit_config import configuration,runtime_compatibility
from mil_gpu_pilot import run_pilot


def main():
    runtime_compatibility()
    import mil_execution as mil
    manifest=json.loads(Path(os.environ['PATHOREASON_INPUT_MANIFEST']).read_text())
    split=resolve_split_input(manifest)
    device=sys.argv[1] if len(sys.argv)>1 else 'cuda:0'
    return run_pilot(manifest,configuration(manifest['parameters'],split['path']),mil,
                     Path(__file__).resolve().parent/'vendor',device,Path(os.environ['PATHOREASON_OUTPUT_DIR']))


if __name__=='__main__':main()
