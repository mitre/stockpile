"""Every ability file says what is true about itself, and the ability that decodes a text prints that text."""
import base64
import glob
import os
import re
import subprocess
import sys
from collections import Counter
from uuid import UUID

import pytest
import yaml

PLUGIN_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ABILITIES_DIR = os.path.join(PLUGIN_DIR, 'data', 'abilities')
FILES = sorted(os.path.relpath(path, ABILITIES_DIR)
               for path in glob.glob(os.path.join(ABILITIES_DIR, '**', '*'), recursive=True) if os.path.isfile(path))
DECODE_FILE = os.path.join('defense-evasion', 'f96ed096-9757-41ba-a29f-7e8511609abe.yml')
# These are payloads of the agent plugin
AGENT_PAYLOADS = {'sandcat.go', 'sandcat.go-darwin', 'sandcat.go-linux', 'sandcat.go-windows'}


def read_ability(file):
    with open(os.path.join(ABILITIES_DIR, file), encoding='utf-8') as fh:
        abilities = yaml.safe_load(fh)
    assert isinstance(abilities, list) and len(abilities) == 1, 'a file is a list with one ability'
    return abilities[0]


def find_executors(ability):
    """The executors of an ability, in both formats that Caldera reads, by system and name."""
    executors = {(executor['platform'], executor['name']): executor for executor in ability.get('executors') or []}
    for systems, by_names in (ability.get('platforms') or {}).items():
        for names, executor in by_names.items():
            executors.update({(system, name): executor for system in systems.split(',') for name in names.split(',')})
    return executors


def find_payloads():
    """The names and ids that an ability can give for a payload of this plugin."""
    found = {name.removesuffix('.xored') for name in os.listdir(os.path.join(PLUGIN_DIR, 'payloads'))}
    for path in glob.glob(os.path.join(PLUGIN_DIR, 'data', 'payloads', '*.yml')):
        with open(path, encoding='utf-8') as fh:
            listed = yaml.safe_load(fh)['standard_payloads']
        found |= {payload['id'] for name, payload in listed.items() if name.removesuffix('.xored') in found}
    return found


class TestEveryAbilityFile:
    """One rule for every file: what it says about itself is true, so Caldera shows, finds and runs what is meant."""

    def test_subjects_are_found(self):
        assert len(FILES) >= 212
        used = {payload for file in FILES for executor in find_executors(read_ability(file)).values()
                for payload in executor.get('payloads') or []}
        assert AGENT_PAYLOADS <= used, 'remove what no ability uses'

    @pytest.mark.parametrize('file', FILES)
    def test_every_file(self, file):
        ability = read_ability(file)
        assert file == os.path.join(ability['tactic'], ability['id'] + '.yml')
        assert re.fullmatch(r'[\w-]+', ability['id'])
        assert ability['name'].strip() and ability['description'].strip()
        technique = ability.get('technique') or dict(attack_id=ability.get('technique_id'), name=ability.get('technique_name'))
        assert re.fullmatch(r'T\d{4}(\.\d{3})?', technique['attack_id']) and technique['name'].strip()
        executors = find_executors(ability)
        assert executors, 'the ability runs nowhere'
        for (system, name), executor in executors.items():
            assert system in ('windows', 'linux', 'darwin') and re.fullmatch(r'\w+', name)
            assert executor.get('command') or executor.get('cleanup') or \
                executor.get('code') and executor.get('language') and executor.get('build_target'), 'there is nothing to run'
            for payload in set(executor.get('payloads') or []) - find_payloads() - AGENT_PAYLOADS:
                # A tool the user supplies is not shipped with the plugin; the ability names it so the user knows to bring it.
                assert os.path.splitext(payload)[0] in ability['description'], \
                    '%s is used but not shipped, and the description does not name it' % payload

    def test_every_agent_file_in_a_command_is_a_payload(self):
        """An agent saves a payload under the name that the ability lists, so a command finds no other build of the agent."""
        builds = {name for name in AGENT_PAYLOADS if '-' in name}
        used = {(file, build): executor.get('payloads') or [] for file in FILES for executor in find_executors(read_ability(file)).values()
                for build in builds if re.search(re.escape(build) + r'(?![\w-])', executor.get('command') or '')}
        assert {build for _, build in used} == builds
        assert [(file, build) for (file, build), payloads in used.items() if build not in payloads] == []

    def test_every_name_is_used_once(self):
        """Caldera renames the second ability of a name."""
        names = Counter(read_ability(file)['name'] for file in FILES)
        assert [name for name, count in names.items() if count > 1] == []


class TestDecodeAbility:

    @staticmethod
    def find_text(command):
        text, = re.findall(r"'([A-Za-z0-9+/]{8,}={0,2})'", command)
        return base64.b64decode(text, validate=True).decode()

    def test_every_system_decodes_the_same_text(self):
        ability = read_ability(DECODE_FILE)
        executors = find_executors(ability)
        assert str(UUID(ability['id'])) == ability['id'] and ability['technique']['attack_id'] == 'T1140'
        assert set(executors) == {('linux', 'sh'), ('darwin', 'sh'), ('windows', 'psh'), ('windows', 'pwsh')}
        assert len({self.find_text(executor['command']) for executor in executors.values()}) == 1
        assert all(set(executor) == {'command'} for executor in executors.values()), 'needs no payload and no clean-up'

    @pytest.mark.skipif(sys.platform not in ('darwin', 'linux'), reason='there is no sh')
    def test_command_prints_the_text_and_leaves_nothing(self, tmp_path):
        command = find_executors(read_ability(DECODE_FILE))[sys.platform, 'sh']['command'].strip()
        done = subprocess.run(['sh', '-c', command], cwd=tmp_path, capture_output=True, text=True, timeout=30,
                              env=dict(PATH='/usr/bin:/bin', HOME=str(tmp_path), TMPDIR=str(tmp_path)))
        assert (done.returncode, done.stdout, done.stderr) == (0, self.find_text(command), '')
        assert os.listdir(tmp_path) == []
