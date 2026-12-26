"""Exhaustive tests for all obfuscators in app/obfuscators/."""

import base64
import importlib.util
import shutil
import subprocess
import types
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_obfuscator(name):
    path = _REPO_ROOT / 'app' / 'obfuscators' / f'{name}.py'
    spec = importlib.util.spec_from_file_location(f'obfuscators.{name}', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.Obfuscation


def _make_link(command_text='whoami'):
    """Create a mock link whose .command is the base64 of command_text."""
    encoded = base64.b64encode(command_text.encode()).decode()
    link = MagicMock()
    link.command = encoded
    link.id = 'link-123'
    return link


# ===== base64_jumble =====

class TestBase64Jumble:
    Cls = _load_obfuscator('base64_jumble')

    def test_supported_platforms(self):
        o = self.Cls()
        sp = o.supported_platforms
        assert 'windows' in sp
        assert 'darwin' in sp
        assert 'linux' in sp
        assert 'psh' in sp['windows']
        assert 'sh' in sp['darwin']

    def test_run_jumbles_command(self):
        o = self.Cls()
        link = _make_link('echo hello')
        # Seed the random source so the test is deterministic: always insert 'Z'
        # characters, which guarantees the jumbled string is no longer valid base64.
        with patch('random.choice', return_value='Z'):
            o.run(link)
        # After jumbling, command should not be valid base64 anymore
        assert not o.is_base64(link.command)

    def test_sh_wraps_command(self):
        o = self.Cls()
        link = _make_link('whoami')
        o.run(link)
        result = o.sh(link, extra=1)
        assert 'eval' in result
        assert 'base64 --decode' in result

    def test_psh_wraps_command(self):
        o = self.Cls()
        link = _make_link('whoami')
        o.run(link)
        result = o.psh(link, extra=1)
        assert 'powershell -Enc' in result

    def test_random_char_is_alphanumeric(self):
        o = self.Cls()
        for _ in range(50):
            c = o._random_char()
            assert c.isalnum()

    def test_jumble_adds_characters(self):
        o = self.Cls()
        cmd = base64.b64encode(b'test').decode()
        jumbled, extra = o._jumble_command(cmd)
        assert extra >= 0
        assert len(jumbled) >= len(cmd)

    def test_psh_handles_binascii_error(self):
        """When the jumbled command can't be decoded, the psh method
        should fall back to stripping extra chars."""
        o = self.Cls()
        link = _make_link('test command')
        o.run(link)
        # This should not raise
        result = o.psh(link, extra=1)
        assert 'powershell' in result


# ===== base64_no_padding =====

class TestBase64NoPadding:
    Cls = _load_obfuscator('base64_no_padding')

    def test_supported_platforms(self):
        o = self.Cls()
        sp = o.supported_platforms
        assert 'windows' in sp
        assert 'darwin' in sp
        assert 'linux' in sp

    def test_run_removes_padding(self):
        o = self.Cls()
        link = _make_link('hello')
        # base64 of 'hello' is 'aGVsbG8=' (has padding)
        assert '=' in link.command
        o.run(link)
        assert '=' not in link.command

    def test_run_no_padding_present(self):
        o = self.Cls()
        # 'abc' -> base64 'YWJj' (no padding)
        link = _make_link('abc')
        original = link.command
        o.run(link)
        assert link.command == original

    def test_sh_output(self):
        o = self.Cls()
        link = _make_link('test')
        o.run(link)
        result = o.sh(link)
        assert 'eval' in result
        assert 'base64 --decode' in result
        assert '===' in result

    def test_psh_output(self):
        o = self.Cls()
        link = _make_link('test')
        o.run(link)
        result = o.psh(link)
        assert 'Invoke-Expression' in result
        assert 'FromBase64String' in result


# ===== caesar_cipher =====

class TestCaesarCipher:
    Cls = _load_obfuscator('caesar_cipher')

    def test_supported_platforms(self):
        o = self.Cls()
        sp = o.supported_platforms
        # 'windows' was removed: the PowerShell path could never be tried there.
        assert 'windows' not in sp
        assert 'darwin' in sp
        assert 'linux' in sp
        assert 'sh' in sp['darwin']
        assert 'sh' in sp['linux']

    def test_sh_refuses_instead_of_a_no_op_success(self):
        o = self.Cls()
        link = _make_link('whoami')
        with pytest.raises(NotImplementedError):
            o.sh(link)

    def test_psh_refuses_instead_of_a_no_op_success(self):
        o = self.Cls()
        link = _make_link('whoami')
        with pytest.raises(NotImplementedError):
            o.psh(link)


# ===== steganography =====

class TestSteganography:
    Cls = _load_obfuscator('steganography')

    def test_supported_platforms(self):
        o = self.Cls()
        sp = o.supported_platforms
        assert 'darwin' in sp
        assert 'linux' in sp
        # steganography does NOT support windows
        assert 'windows' not in sp

    @patch('os.path.isfile', return_value=True)
    def test_sh_existing_file(self, mock_isfile):
        o = self.Cls()
        link = MagicMock()
        link.id = 'test-link-id'
        link.command = base64.b64encode(b'whoami').decode()
        result = o.sh(link)
        assert 'curl' in result
        assert 'meow-test-link-id.jpg' in result

    @patch('os.path.isfile', return_value=False)
    @patch('requests.get')
    def test_sh_downloads_image(self, mock_get, mock_isfile):
        o = self.Cls()
        link = MagicMock()
        link.id = 'dl-link'
        link.command = base64.b64encode(b'test').decode()

        mock_response = MagicMock()
        mock_response.json.return_value = {'file': 'http://example.com/cat.jpg'}
        mock_response.content = b'image-data'
        mock_get.return_value = mock_response

        import builtins
        from unittest.mock import mock_open
        m = mock_open()
        with patch.object(builtins, 'open', m):
            result = o.sh(link)
        assert 'curl' in result


# ===== type test: every obfuscator either reproduces the command or refuses =====
#
# The caesar-cipher fault was an obfuscator that emitted a command which only
# printed the decoded text and never ran it, yet the step was reported as a
# success. The invariant below holds for any obfuscator found at run time: its
# output, run in this Mac's shells with a harmless command, must reproduce that
# command's stdout and exit code, or it must refuse (raise) / fail loudly. It
# must never exit 0 without actually running the command.

_MARKER = 'caldera_ok_marker'
_NETWORK_HINTS = ('curl', 'wget', 'Invoke-WebRequest', 'http://', 'https://')
_HARMLESS_CASES = [('printf ' + _MARKER, _MARKER, 0), ('exit 7', '', 7)]


def _available_shells():
    return [p for p in (shutil.which(s) for s in ('sh', 'bash', 'dash', 'zsh')) if p]


def _discover_obfuscator_names():
    return [p.stem for p in sorted((_REPO_ROOT / 'app' / 'obfuscators').glob('*.py'))
            if not p.stem.startswith('_')]


def _faithful_run(self, link, **kwargs):
    # Mimic core's BaseObfuscator.run dispatch so any obfuscator can be driven
    # through its real code path, including those that override run().
    return getattr(self, link.executor.name)(link, **kwargs)


class _TypeTestLink:
    def __init__(self, plain, executor='sh'):
        self.command = base64.b64encode(plain.encode()).decode()
        self.executor = types.SimpleNamespace(name=executor)
        self.id = 'type-test-link'


def _build_obfuscated(obf_cls, plain):
    import app.utility.base_obfuscator as base_obfuscator
    orig = base_obfuscator.BaseObfuscator.run
    base_obfuscator.BaseObfuscator.run = _faithful_run
    try:
        return obf_cls().run(_TypeTestLink(plain))
    finally:
        base_obfuscator.BaseObfuscator.run = orig


def _assert_reproduce_or_refuse(obf_cls):
    shells = _available_shells()
    assert shells, 'no shell available to run the type test'
    for plain, expected_out, expected_code in _HARMLESS_CASES:
        # Tests use no network: an obfuscator that needs an external resource may
        # raise while building, which is an acceptable refusal (no command runs).
        with patch('requests.get', side_effect=OSError('no network in tests')):
            try:
                built = _build_obfuscated(obf_cls, plain)
            except Exception:
                continue
        if built is None:
            continue
        if any(hint in built for hint in _NETWORK_HINTS):
            # Fetches an external resource; building it is allowed, running it is not.
            continue
        for shell in shells:
            proc = subprocess.run([shell, '-c', built], capture_output=True, text=True, timeout=30)
            reproduced = proc.stdout == expected_out and proc.returncode == expected_code
            assert reproduced or proc.returncode != 0, (
                '%s in %s: obfuscated %r neither reproduced (%r/%r) nor failed loudly '
                '(got %r/%r) - a success that never ran'
                % (obf_cls.__module__, shell, plain, expected_out, expected_code,
                   proc.stdout, proc.returncode))


@pytest.mark.parametrize('name', _discover_obfuscator_names())
def test_obfuscator_reproduces_or_refuses(name):
    _assert_reproduce_or_refuse(_load_obfuscator(name))


def test_type_check_catches_an_echo_only_obfuscator(tmp_path):
    # Plant the same fault in another obfuscator: it decodes the command and
    # echoes the text instead of running it, so it would report success without
    # the command ever running. The run-time check above must flag it.
    src = (
        'from app.utility.base_obfuscator import BaseObfuscator\n'
        'class Obfuscation(BaseObfuscator):\n'
        '    @property\n'
        '    def supported_platforms(self):\n'
        '        return dict(darwin=["sh"], linux=["sh"])\n'
        '    def sh(self, link):\n'
        '        return \'echo "$(echo %s | base64 --decode)"\' % link.command\n'
    )
    path = tmp_path / 'echo_only.py'
    path.write_text(src)
    spec = importlib.util.spec_from_file_location('obfuscators.echo_only', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    with pytest.raises(AssertionError):
        _assert_reproduce_or_refuse(mod.Obfuscation)
