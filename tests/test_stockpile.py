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


# ===== ragdoll: the result status must tell the truth, and no answer may be lost =====

def _load_ragdoll():
    import sys
    import types
    import importlib.util
    if 'bs4' not in sys.modules:
        stub = types.ModuleType('bs4')
        stub.BeautifulSoup = object
        sys.modules['bs4'] = stub
    path = os.path.join(PAYLOADS_DIR, 'ragdoll.py')
    spec = importlib.util.spec_from_file_location('ragdoll_under_test', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _run_instruction(execute_fn, command, timeout=30):
    import base64
    i = dict(id='x', command=base64.b64encode(command.encode()).decode(), timeout=timeout, sleep=0)
    result, _sleep = execute_fn(i)
    return result


def _outcome_matrix():
    """Harmless commands with their true exit status, built at run time."""
    cases = [('exit %d' % code, code) for code in (0, 1, 3, 7, 42)]
    cases.append(('printf ok', 0))
    cases.append(('this_is_not_a_real_program_xyz', 127))  # /bin/sh: command not found
    return cases


def _check_truthful_status(execute_fn, timeout_status):
    """The fault type: a result reported with the wrong status, or an answer
    lost entirely. Every outcome must come back as a result whose status
    matches what really happened."""
    for command, expected in _outcome_matrix():
        result = _run_instruction(execute_fn, command)
        assert isinstance(result, dict) and 'status' in result, 'no result returned for %r' % command
        assert result['status'] == expected, 'status %r != %r for %r' % (result['status'], expected, command)
    # A command that overruns its timeout must still return a result.
    result = _run_instruction(execute_fn, 'sleep 5', timeout=1)
    assert isinstance(result, dict) and result['status'] == timeout_status, 'timeout lost its answer'


class TestRagdollResult:
    mod = _load_ragdoll()

    def _execute(self):
        inst = self.mod.OperationLoop.__new__(self.mod.OperationLoop)
        return inst._execute_instruction

    def test_good_command_still_reports_success(self):
        import base64
        result = _run_instruction(self._execute(), 'printf hi')
        assert result['status'] == 0
        assert base64.b64decode(result['output']).decode() == 'hi'

    def test_failed_command_reports_its_real_status(self):
        result = _run_instruction(self._execute(), 'exit 3')
        assert result['status'] == 3

    def test_timeout_returns_a_result_not_an_exception(self):
        result = _run_instruction(self._execute(), 'sleep 5', timeout=1)
        assert result['status'] == self.mod.TIMEOUT_STATUS
        assert result['id'] == 'x'

    def test_status_is_truthful_for_every_outcome(self):
        _check_truthful_status(self._execute(), self.mod.TIMEOUT_STATUS)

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
            # Same fault planted in another executor: it always claims success.
            return dict(output=base64.b64encode(output).decode(), pid=_os.getpid(),
                        status=0, id=i['id'], agent_reported_time=''), i['sleep']

        with pytest.raises(AssertionError):
            _check_truthful_status(buggy_execute, self.mod.TIMEOUT_STATUS)
