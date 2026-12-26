import ast
import glob
import os
import re

import pytest

yaml = pytest.importorskip("yaml")


PLUGIN_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
ABILITIES_DIR = os.path.join(PLUGIN_DIR, 'data', 'abilities')
PAYLOADS_DIR = os.path.join(PLUGIN_DIR, 'payloads')
OBFUSCATORS_DIR = os.path.join(PLUGIN_DIR, 'app', 'obfuscators')
PARSERS_DIR = os.path.join(PLUGIN_DIR, 'app', 'parsers')

REQUIRED_ABILITY_FIELDS = {'id', 'name', 'tactic'}


class TestHookModule:
    """Tests that the stockpile hook.py module can be loaded and has expected attributes."""

    def test_hook_module_loads(self):
        hook_path = os.path.join(PLUGIN_DIR, 'hook.py')
        assert os.path.isfile(hook_path), 'hook.py not found'
        with open(hook_path, encoding='utf-8') as f:
            source = f.read()
        tree = ast.parse(source)
        top_level_names = [
            node.name
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        ]
        assert 'enable' in top_level_names, 'hook.py must define an enable() function'

    def test_hook_has_name_and_description(self):
        hook_path = os.path.join(PLUGIN_DIR, 'hook.py')
        with open(hook_path, encoding='utf-8') as f:
            source = f.read()
        tree = ast.parse(source)
        assigned_names = [
            node.targets[0].id
            for node in ast.walk(tree)
            if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
        ]
        assert 'name' in assigned_names, 'hook.py should assign a name variable'
        assert 'description' in assigned_names, 'hook.py should assign a description variable'


class TestAbilitiesYAML:
    """Tests that all ability YAML files are valid and have required fields."""

    @staticmethod
    def _collect_yaml_files():
        pattern = os.path.join(ABILITIES_DIR, '**', '*.yml')
        return glob.glob(pattern, recursive=True)

    def test_abilities_directory_exists(self):
        assert os.path.isdir(ABILITIES_DIR), 'abilities directory not found'

    def test_at_least_one_ability_exists(self):
        files = self._collect_yaml_files()
        assert len(files) > 0, 'No ability YAML files found'

    def test_all_abilities_are_parseable(self):
        for yml_file in self._collect_yaml_files():
            with open(yml_file, encoding='utf-8') as f:
                try:
                    data = yaml.safe_load(f)
                except yaml.YAMLError as e:
                    pytest.fail(f'Failed to parse {yml_file}: {e}')
                assert data is not None, f'{yml_file} is empty'

    def test_all_abilities_have_required_fields(self):
        for yml_file in self._collect_yaml_files():
            with open(yml_file, encoding='utf-8') as f:
                data = yaml.safe_load(f)
            if not isinstance(data, list):
                data = [data]
            for ability in data:
                for field in REQUIRED_ABILITY_FIELDS:
                    assert field in ability, (
                        f'{yml_file}: ability missing required field "{field}"'
                    )

    def test_all_abilities_have_technique_info(self):
        """Technique can be either a nested 'technique' dict or 'technique_id' AND 'technique_name' fields."""
        for yml_file in self._collect_yaml_files():
            with open(yml_file, encoding='utf-8') as f:
                data = yaml.safe_load(f)
            if not isinstance(data, list):
                data = [data]
            for ability in data:
                has_technique = 'technique' in ability
                has_technique_id = 'technique_id' in ability and 'technique_name' in ability
                assert has_technique or has_technique_id, (
                    f'{yml_file}: ability missing technique information '
                    '(need either "technique" dict or both "technique_id" and "technique_name" fields)'
                )

    def test_ability_ids_are_unique(self):
        seen_ids = {}
        for yml_file in self._collect_yaml_files():
            with open(yml_file, encoding='utf-8') as f:
                data = yaml.safe_load(f)
            if not isinstance(data, list):
                data = [data]
            for ability in data:
                aid = ability.get('id')
                if aid is None:
                    continue
                if aid in seen_ids:
                    pytest.fail(
                        f'Duplicate ability id {aid} in {yml_file} and {seen_ids[aid]}'
                    )
                seen_ids[aid] = yml_file


class TestPayloads:
    """Tests that the payloads directory contains expected files."""

    def test_payloads_directory_exists(self):
        assert os.path.isdir(PAYLOADS_DIR), 'payloads directory not found'

    def test_payloads_not_empty(self):
        files = os.listdir(PAYLOADS_DIR)
        assert len(files) > 0, 'payloads directory is empty'

    def test_ragdoll_payload_exists(self):
        ragdoll = os.path.join(PAYLOADS_DIR, 'ragdoll.py')
        assert os.path.isfile(ragdoll), 'ragdoll.py payload not found'

    def test_scanner_payload_exists(self):
        scanner = os.path.join(PAYLOADS_DIR, 'scanner.py')
        assert os.path.isfile(scanner), 'scanner.py payload not found'


class TestObfuscators:
    """Tests that obfuscator modules load correctly."""

    EXPECTED_OBFUSCATORS = [
        'base64_jumble',
        'base64_no_padding',
        'caesar_cipher',
        'steganography',
    ]

    def test_obfuscators_directory_exists(self):
        assert os.path.isdir(OBFUSCATORS_DIR), 'obfuscators directory not found'

    @pytest.mark.parametrize('module_name', EXPECTED_OBFUSCATORS)
    def test_obfuscator_file_exists(self, module_name):
        path = os.path.join(OBFUSCATORS_DIR, f'{module_name}.py')
        assert os.path.isfile(path), f'Obfuscator module {module_name}.py not found'

    @pytest.mark.parametrize('module_name', EXPECTED_OBFUSCATORS)
    def test_obfuscator_module_is_valid_python(self, module_name):
        path = os.path.join(OBFUSCATORS_DIR, f'{module_name}.py')
        with open(path, encoding='utf-8') as f:
            try:
                ast.parse(f.read())
            except SyntaxError as e:
                pytest.fail(f'{module_name}.py has syntax error: {e}')

    @pytest.mark.parametrize('module_name', EXPECTED_OBFUSCATORS)
    def test_obfuscator_defines_obfuscation_class(self, module_name):
        path = os.path.join(OBFUSCATORS_DIR, f'{module_name}.py')
        with open(path, encoding='utf-8') as f:
            tree = ast.parse(f.read())
        class_names = [node.name for node in ast.walk(tree) if isinstance(node, ast.ClassDef)]
        assert 'Obfuscation' in class_names, (
            f'{module_name}.py should define an Obfuscation class'
        )


class TestParsers:
    """Tests that parser modules load correctly."""

    def test_parsers_directory_exists(self):
        assert os.path.isdir(PARSERS_DIR), 'parsers directory not found'

    def test_parsers_not_empty(self):
        py_files = [f for f in os.listdir(PARSERS_DIR) if f.endswith('.py') and f != '__init__.py']
        assert len(py_files) > 0, 'No parser modules found'

    def test_all_parsers_are_valid_python(self):
        for f in os.listdir(PARSERS_DIR):
            if f.endswith('.py') and not f.startswith('__'):
                path = os.path.join(PARSERS_DIR, f)
                with open(path, encoding='utf-8') as fh:
                    try:
                        ast.parse(fh.read())
                    except SyntaxError as e:
                        pytest.fail(f'{f} has syntax error: {e}')


class TestSteganographySecurity:
    """Tests that steganography.py uses verify=True and has timeout on requests."""

    def _get_source(self):
        path = os.path.join(OBFUSCATORS_DIR, 'steganography.py')
        with open(path, encoding='utf-8') as f:
            return f.read()

    def test_steganography_verify_flag(self):
        source = self._get_source()
        # Check for verify=False which is insecure
        matches = re.findall(r'verify\s*=\s*False', source)
        if matches:
            pytest.fail(
                f'steganography.py uses verify=False ({len(matches)} occurrence(s)). '
                'SSL verification should not be disabled.'
            )

    def test_steganography_requests_have_timeout(self):
        source = self._get_source()
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                is_requests_call = False
                if isinstance(func, ast.Attribute) and func.attr in ('get', 'post', 'put', 'delete', 'patch', 'head'):
                    if isinstance(func.value, ast.Name) and func.value.id == 'requests':
                        is_requests_call = True
                if is_requests_call:
                    keyword_names = [kw.arg for kw in node.keywords if kw.arg is not None]
                    if 'timeout' not in keyword_names:
                        line = getattr(node, 'lineno', '?')
                        pytest.fail(
                            f'steganography.py line {line}: requests call missing timeout parameter'
                        )


class TestRagdollSecurity:
    """Tests that ragdoll.py has timeout on requests calls."""

    def _get_source(self):
        path = os.path.join(PAYLOADS_DIR, 'ragdoll.py')
        with open(path, encoding='utf-8') as f:
            return f.read()

    def test_ragdoll_requests_have_timeout(self):
        source = self._get_source()
        tree = ast.parse(source)
        requests_methods = {'get', 'post', 'put', 'delete', 'patch', 'head'}
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                is_requests_call = False
                if isinstance(func, ast.Attribute) and func.attr in requests_methods:
                    if isinstance(func.value, ast.Name) and func.value.id == 'requests':
                        is_requests_call = True
                if is_requests_call:
                    keyword_names = [kw.arg for kw in node.keywords if kw.arg is not None]
                    if 'timeout' not in keyword_names:
                        line = getattr(node, 'lineno', '?')
                        pytest.fail(
                            f'ragdoll.py line {line}: requests.{func.attr}() missing timeout parameter'
                        )


# ===== ragdoll: the result status must be one the server accepts, and the loop
# must never lose an answer =====


def _load_ragdoll():
    import sys
    import types
    import importlib.util
    added_bs4 = 'bs4' not in sys.modules
    if added_bs4:
        stub = types.ModuleType('bs4')
        stub.BeautifulSoup = object
        sys.modules['bs4'] = stub
    try:
        path = os.path.join(PAYLOADS_DIR, 'ragdoll.py')
        spec = importlib.util.spec_from_file_location('ragdoll_under_test', path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        # Do not leave a fake bs4 behind for other tests.
        if added_bs4:
            sys.modules.pop('bs4', None)
    return mod


def _core_status_values():
    """The status values the Caldera server accepts, read from core's own source
    at run time when the plugin runs inside the joined core. The test env shims
    the Link class, so the file is parsed rather than imported. Returns None when
    core is not alongside (a standalone plugin checkout)."""
    import re
    here = os.path.abspath(os.path.dirname(__file__))
    for _ in range(6):
        candidate = os.path.join(here, 'app', 'objects', 'secondclass', 'c_link.py')
        if os.path.isfile(candidate):
            with open(candidate, encoding='utf-8') as fh:
                source = fh.read()
            match = re.search(r'def states\(self\):.*?return dict\((.*?)\)', source, re.DOTALL)
            if match:
                return set(int(n) for n in re.findall(r'=\s*(-?\d+)', match.group(1)))
            return None
        here = os.path.dirname(here)
    return None


def _run_instruction(execute_fn, command, timeout=30):
    import base64
    i = dict(id='x', command=base64.b64encode(command.encode()).decode(), timeout=timeout, sleep=0)
    result, _sleep = execute_fn(i)
    return result


def _outcome_matrix(mod):
    """Harmless commands with the status the server should see and the real exit
    code it should carry, built at run time."""
    return [
        ('printf ok', mod.SUCCESS_STATUS, 0),
        ('exit 0', mod.SUCCESS_STATUS, 0),
        ('exit 1', mod.ERROR_STATUS, 1),
        ('exit 3', mod.ERROR_STATUS, 3),
        ('exit 42', mod.ERROR_STATUS, 42),
        ('this_is_not_a_real_program_xyz', mod.ERROR_STATUS, 127),  # /bin/sh: command not found
    ]


def _check_truthful_status(mod, execute_fn):
    """The fault type: a result reported with a status the server cannot read, or
    with the wrong status, or an answer lost entirely. Every outcome must come
    back as a result whose status is one the server accepts and matches what
    really happened, with the real exit code carried alongside."""
    accepted = {mod.SUCCESS_STATUS, mod.ERROR_STATUS, mod.TIMEOUT_STATUS}
    core = _core_status_values()
    if core is not None:
        assert accepted <= core, 'ragdoll reports statuses the server does not accept: %r' % (accepted - core)
    for command, status, exit_code in _outcome_matrix(mod):
        result = _run_instruction(execute_fn, command)
        assert isinstance(result, dict) and 'status' in result, 'no result returned for %r' % command
        assert result['status'] in accepted, (
            'status %r for %r is not one the server accepts' % (result['status'], command))
        assert result['status'] == status, 'status %r != %r for %r' % (result['status'], status, command)
        assert str(result.get('exit_code', '')) == str(exit_code), (
            'exit_code %r != %r for %r' % (result.get('exit_code'), exit_code, command))
    # A command that overruns its timeout must still return a result.
    result = _run_instruction(execute_fn, 'sleep 5', timeout=1)
    assert isinstance(result, dict) and result['status'] == mod.TIMEOUT_STATUS, 'timeout lost its answer'


# ----- driving the instruction loop: no answer may be lost -----

def _make_loop(mod, cls=None, server='http://127.0.0.1:0/weather'):
    cls = cls or mod.OperationLoop
    loop = cls.__new__(cls)
    loop.profile = dict(paw='p', results=[])
    loop.file_download_endpoint = '/file/download'
    loop.file_download_url = server.split('/weather')[0] + loop.file_download_endpoint
    return loop


def _instruction(cmd, iid, payloads=None, timeout=30):
    import base64
    return dict(id=iid, command=base64.b64encode(cmd.encode()).decode(),
                timeout=timeout, sleep=0, payloads=payloads or [])


def _beacon_instructions(instrs, sleep=0):
    import json
    return dict(paw='p', sleep=sleep, instructions=json.dumps([json.dumps(i) for i in instrs]))


def _assert_no_answer_lost(mod, loop, instrs, response):
    """Drive the real instruction loop with a misbehaving file server and require
    that every instruction still produces a result (none dropped)."""
    from unittest.mock import patch
    with patch('requests.get', return_value=response), patch('time.sleep'), patch('os.chmod'):
        try:
            loop._handle_instructions(_beacon_instructions(instrs))
        except Exception as e:
            raise AssertionError('the beacon loop aborted and lost answers: %r' % e)
    got = [r['id'] for r in loop.profile['results']]
    assert got == [i['id'] for i in instrs], 'answers lost: got %r, expected %r' % (got, [i['id'] for i in instrs])


class _BadFileServer:
    """A /file/download response with no FILENAME header and a non-text body -
    the two ways a payload download used to abort the whole beacon."""
    status_code = 200
    headers = {}
    content = b'\xff\xfe\x00not-utf8-binary'


class TestRagdollResult:
    mod = _load_ragdoll()

    def _execute(self):
        inst = self.mod.OperationLoop.__new__(self.mod.OperationLoop)
        return inst._execute_instruction

    def test_good_command_still_reports_success(self):
        import base64
        result = _run_instruction(self._execute(), 'printf hi')
        assert result['status'] == self.mod.SUCCESS_STATUS
        assert base64.b64decode(result['output']).decode() == 'hi'
        assert str(result['exit_code']) == '0'

    def test_failed_command_reports_error_status_and_real_exit_code(self):
        result = _run_instruction(self._execute(), 'exit 3')
        assert result['status'] == self.mod.ERROR_STATUS
        assert str(result['exit_code']) == '3'

    def test_timeout_returns_a_result_not_an_exception(self):
        result = _run_instruction(self._execute(), 'sleep 5', timeout=1)
        assert result['status'] == self.mod.TIMEOUT_STATUS
        assert result['id'] == 'x'

    def test_status_is_truthful_for_every_outcome(self):
        _check_truthful_status(self.mod, self._execute())

    def test_type_check_catches_an_always_success_executor(self):
        import base64
        import os as _os
        import subprocess

        def buggy_execute(i):
            cmd = base64.b64decode(i['command']).decode('utf-8', 'ignore').replace('\n', '')
            try:
                output = subprocess.check_output(cmd, shell=True, timeout=i['timeout'])  # nosec B602
            except subprocess.CalledProcessError as e:
                output = e.output or b''
            # Same fault planted in another executor: it always claims success and
            # sends the raw exit code as the status.
            return dict(output=base64.b64encode(output).decode(), pid=_os.getpid(),
                        status=0, id=i['id'], agent_reported_time=''), i['sleep']

        with pytest.raises(AssertionError):
            _check_truthful_status(self.mod, buggy_execute)

    def test_type_check_catches_a_raw_exit_code_sent_as_status(self):
        import base64
        import os as _os
        import subprocess

        def buggy_execute(i):
            cmd = base64.b64decode(i['command']).decode('utf-8', 'ignore').replace('\n', '')
            status = 0
            try:
                output = subprocess.check_output(cmd, shell=True, timeout=i['timeout'])  # nosec B602
            except subprocess.CalledProcessError as e:
                output, status = e.output or b'', e.returncode  # the reader's fault: a raw exit code the server cannot read
            return dict(output=base64.b64encode(output).decode(), pid=_os.getpid(),
                        status=status, id=i['id'], agent_reported_time=''), i['sleep']

        with pytest.raises(AssertionError):
            _check_truthful_status(self.mod, buggy_execute)

    def test_no_answer_lost_when_a_payload_misbehaves(self):
        instrs = [_instruction('printf a', 'i1', payloads=['needed.sh']),
                  _instruction('printf b', 'i2')]
        loop = _make_loop(self.mod)
        import os as _os
        cwd = _os.getcwd()
        import tempfile
        tmp = tempfile.mkdtemp()
        try:
            _os.chdir(tmp)
            _assert_no_answer_lost(self.mod, loop, instrs, _BadFileServer())
        finally:
            _os.chdir(cwd)

    def test_type_check_catches_a_loop_that_aborts_on_a_bad_payload(self):
        import requests

        class _OldDownloadLoop(self.mod.OperationLoop):
            # The pre-fix behaviour: a missing FILENAME header or a non-text body
            # raises and aborts the whole beacon, losing later answers.
            def _download_payloads(self, payloads):
                for p in payloads:
                    r = requests.get(self.file_download_url, headers={'file': p}, timeout=1)
                    with open(r.headers['FILENAME'], 'w') as fh:
                        fh.write(r.content.decode('utf-8'))

        instrs = [_instruction('printf a', 'i1', payloads=['needed.sh']),
                  _instruction('printf b', 'i2')]
        loop = _make_loop(self.mod, cls=_OldDownloadLoop)
        with pytest.raises(AssertionError):
            _assert_no_answer_lost(self.mod, loop, instrs, _BadFileServer())

    def test_results_are_kept_until_the_server_accepts_them(self):
        from unittest.mock import patch
        loop = _make_loop(self.mod)
        loop.profile['results'] = [dict(id='unsent')]

        class _Rejected:
            status_code = 500
            content = b'<html></html>'

        with patch.object(self.mod.OperationLoop, '_send_beacon', return_value=_Rejected()), \
             patch.object(self.mod.OperationLoop, '_next_instructions', return_value=_beacon_instructions([])), \
             patch('time.sleep'):
            loop._run_once()
        assert loop.profile['results'] == [dict(id='unsent')], 'results dropped before the server accepted them'

    def test_results_are_cleared_once_the_server_accepts_them(self):
        from unittest.mock import patch
        loop = _make_loop(self.mod)
        loop.profile['results'] = [dict(id='sent')]

        class _Accepted:
            status_code = 200
            content = b'<html></html>'

        with patch.object(self.mod.OperationLoop, '_send_beacon', return_value=_Accepted()), \
             patch.object(self.mod.OperationLoop, '_next_instructions', return_value=_beacon_instructions([])), \
             patch('time.sleep'):
            loop._run_once()
        assert loop.profile['results'] == [], 'accepted results were not cleared'
