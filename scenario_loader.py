"""Load one scenario object per JSON file, in filename order, without caching."""
import json
from pathlib import Path

SCENARIO_DIR = Path(__file__).resolve().parent / 'scenarios'


def load_scenarios(directory=None):
    directory = Path(directory) if directory is not None else SCENARIO_DIR
    return [json.loads(path.read_text(encoding='utf-8'))
            for path in sorted(directory.glob('*.json'))]
