"""Python has nothing to say against a file of the plugin when it reads it."""
import warnings
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
NOT_OURS = {'node_modules', '.git'}


def test_every_file_compiles_without_a_warning():
    """Type: a file that Python reads with a warning now and refuses in a later version, such as a text with a backslash that means nothing."""
    files = [path for path in sorted(PLUGIN.rglob('*.py')) if not NOT_OURS & set(path.relative_to(PLUGIN).parts)]
    assert len(files) >= 60
    said = {}
    for path in files:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            compile(path.read_bytes(), str(path), 'exec')
        if caught:
            said[path.relative_to(PLUGIN).as_posix()] = [f'line {warning.lineno}: {warning.message}' for warning in caught]
    assert said == {}
