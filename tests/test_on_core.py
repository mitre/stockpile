"""The tests in this folder use stand-ins for the parts of Caldera. Those in addresses_on_core.py need Caldera itself, so they run in a process of their own."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
CALDERA = TESTS.parents[2]


@pytest.mark.skipif(not (CALDERA / 'app/service/app_svc.py').is_file(), reason='needs the plugin in the plugins folder of Caldera')
def test_addresses(tmp_path):
    run = subprocess.run([sys.executable, '-m', 'pytest', '-q', '--noconftest', '--import-mode=importlib', '--asyncio-mode=auto', '-p', 'no:cacheprovider',
                          f'--rootdir={CALDERA}', f'--basetemp={tmp_path / "on_core"}', str(TESTS / 'addresses_on_core.py')],
                         cwd=CALDERA, capture_output=True, text=True, timeout=300, env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))
    assert run.returncode == 0, run.stdout + run.stderr
