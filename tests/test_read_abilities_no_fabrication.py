"""A read-only query ability must not fabricate its source file when that file is absent.

Reading Chrome's "Login Data" through the sqlite3 CLI created an empty database at the
queried path on a host with the Chrome profile directory but no browser data, leaving a
0-byte file that looks like a real collected credential store. The command now checks that
the file exists before it queries.

The type these tests guard is: a shipped ability that only reads a local file (here through
the sqlite3 CLI) must leave no new file behind when the source does not exist. Subjects are
discovered from the ability files on disk, never listed, so a new ability of the same kind is
checked without a change here.
"""
import glob
import os
import re
import shutil
import subprocess

import pytest
import yaml

PLUGIN_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ABILITIES_DIR = os.path.join(PLUGIN_DIR, 'data', 'abilities')

# A path a command reads from the running user's home, e.g. "${HOME}/.../Login Data".
# Capture the path after HOME up to the first quote, '?' (URI query) or redirection char.
HOME_PATH = re.compile(r'\$\{?HOME\}?(/[^"\'?<>]*)')


def _ability_files():
    return sorted(glob.glob(os.path.join(ABILITIES_DIR, '**', '*.yml'), recursive=True))


def _sh_commands(path):
    """Every POSIX-shell command string an ability file defines, in both file formats."""
    with open(path, encoding='utf-8') as fh:
        abilities = yaml.safe_load(fh) or []
    for ability in abilities:
        for executor in ability.get('executors') or []:
            if executor.get('name') == 'sh' and executor.get('command'):
                yield ability['id'], executor['command']
        for systems, by_names in (ability.get('platforms') or {}).items():
            for names, executor in by_names.items():
                if 'sh' in names.split(',') and executor.get('command'):
                    yield ability['id'], executor['command']


def _sqlite_read_subjects():
    """Ability commands that read a file in the user's home through the sqlite3 CLI.

    Only commands with no unresolved fact placeholders are returned: those can be run
    as they ship, so the fabrication property can be checked by running them.
    """
    subjects = []
    for path in _ability_files():
        for ability_id, command in _sh_commands(path):
            if 'sqlite3' not in command or '#{' in command:
                continue
            home_paths = HOME_PATH.findall(command)
            if home_paths:
                subjects.append((os.path.basename(path), ability_id, command, home_paths))
    return subjects


SUBJECTS = _sqlite_read_subjects()

# Floor: the browser-credential ability is one such subject today. Lower only with a reason.
MIN_SUBJECTS = 1

sqlite3_bin = shutil.which('sqlite3') or ('/usr/bin/sqlite3' if os.path.exists('/usr/bin/sqlite3') else None)


def _run(command, home):
    return subprocess.run(['sh', '-c', command], env={'HOME': home, 'PATH': '/usr/bin:/bin:/usr/local/bin'},
                          capture_output=True, text=True, timeout=30)


def test_there_are_read_abilities_to_check():
    assert len(SUBJECTS) >= MIN_SUBJECTS, \
        'no sqlite3 read abilities found; the discovery or the floor is wrong'


@pytest.mark.skipif(not sqlite3_bin, reason='no sqlite3 CLI on this machine')
@pytest.mark.parametrize('name,ability_id,command,home_paths', SUBJECTS,
                         ids=[s[0] for s in SUBJECTS])
def test_read_ability_leaves_no_file_when_source_absent(name, ability_id, command, home_paths, tmp_path):
    """The command reads; with the source gone it must create nothing at the queried path."""
    home = str(tmp_path)
    # Recreate the realistic "no browser data" state: the containing directory exists, the
    # target file does not. Without the directory the CLI cannot create the file for an
    # unrelated reason, which would hide the fault.
    targets = []
    for rel in home_paths:
        target = os.path.join(home, rel.lstrip('/'))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        assert not os.path.exists(target)
        targets.append(target)

    result = _run(command, home)

    for target in targets:
        assert not os.path.exists(target), \
            f'{name} fabricated {target!r} though the source was absent (stdout={result.stdout!r})'


@pytest.mark.skipif(not sqlite3_bin, reason='no sqlite3 CLI on this machine')
def test_browser_credential_ability_reads_rows_when_present(tmp_path):
    """The fix must not break the real query: with a Login Data database present it returns rows."""
    logins = [s for s in SUBJECTS if 'Login Data' in s[2]]
    assert logins, 'the browser credential ability was not discovered'
    name, ability_id, command, home_paths = logins[0]
    home = str(tmp_path)
    seeded = False
    for rel in home_paths:
        target = os.path.join(home, rel.lstrip('/'))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        subprocess.run([sqlite3_bin, target,
                        "CREATE TABLE logins(origin_url TEXT, username_value TEXT, password_value BLOB);"
                        "INSERT INTO logins VALUES('https://seed.example','seed-user', X'0102030405');"],
                       check=True)
        seeded = True
    assert seeded
    result = _run(command, home)
    assert result.returncode == 0, result.stderr
    assert 'https://seed.example' in result.stdout and 'seed-user' in result.stdout
