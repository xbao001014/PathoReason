"""Expand a task-authored reference list into a new explicit training plan."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from pathoreason.training_inputs import main
if __name__=='__main__':main()
