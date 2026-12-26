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
        assert 'darwin' in sp
        assert 'linux' in sp
        assert 'sh' in sp['darwin']
        assert 'sh' in sp['linux']
        # 'windows'/psh is supported: its decode-and-run was trialled end-to-end
        # on a real Windows 11 host (PowerShell 5.1). See TEN-FAULTS/caesar-windows.
        assert 'psh' in sp['windows']

    def test_sh_builds_a_command_that_runs(self):
        o = self.Cls()
        link = _make_link('whoami')
        result = o.sh(link)
        # It no longer only prints the decoded text: it un-shifts with tr and runs
        # the result with eval.
        assert 'eval' in result
        assert 'tr ' in result
        assert 'whoami' not in result  # the plaintext is enciphered, not sent in the clear

    @pytest.mark.parametrize('command,expected_out,expected_code', [
        ('printf caldera_ok', 'caldera_ok', 0),
        ('exit 4', '', 4),
        ("printf 'a b'; exit 2", 'a b', 2),
    ])
    def test_sh_reproduces_the_command(self, command, expected_out, expected_code):
        o = self.Cls()
        built = o.sh(_make_link(command))
        for shell in _available_shells():
            proc = subprocess.run([shell, '-c', built], capture_output=True, text=True, timeout=30)
            assert proc.stdout == expected_out and proc.returncode == expected_code

    def test_cipher_is_reversible_for_every_shift(self):
        o = self.Cls()
        plain = 'The Quick brown FOX 123!'
        for shift in range(1, 26):
            enciphered = o._encipher(plain, shift)
            # tr decode with the same alphabets returns the original text
            back = o._encipher(enciphered, 26 - shift)
            assert back == plain

    def test_psh_builds_a_command_that_runs(self):
        o = self.Cls()
        result = o.psh(_make_link('whoami'))
        # It un-shifts the cipher in PowerShell and runs the result with
        # Invoke-Expression; it never emits the plaintext or merely prints it.
        assert 'Invoke-Expression' in result
        assert 'ToCharArray' in result
        assert 'Write-Output' not in result
        assert 'whoami' not in result  # the plaintext is enciphered, not sent in the clear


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


# ===== type test: every obfuscator must run the command or refuse out loud =====
#
# The caesar-cipher fault (A2) was an obfuscator that emitted a command which
# only printed the decoded text and never ran it, yet the step was reported as a
# success. The invariant below holds for every obfuscator found at run time, and
# for every executor each one lists in supported_platforms:
#
#   - When the command can be run here (a POSIX shell executor that does not need
#     the network), its output and exit code must match the plain command exactly.
#   - When it cannot be run here (PowerShell, or a command that fetches a remote
#     resource), it must at least contain a primitive that executes the decoded
#     payload (eval / exec / Invoke-Expression / a base64-decode-and-run), never
#     only an echo/write-output of the text.
#   - A declared refusal (raising NotImplementedError) is acceptable: nothing is
#     emitted, so nothing runs. Any other exception is a bug, not a refusal.
#
# It never accepts a command that exits without actually running the payload.

_MARKER = 'caldera_ok_marker'
_HARMLESS_CASES = [('printf ' + _MARKER, _MARKER, 0), ('exit 7', '', 7)]
_EXEC_PRIMITIVES = ('eval', 'exec ', 'iex ', 'invoke-expression', 'powershell -enc', 'frombase64string')
_NETWORK_HINTS = ('curl', 'wget', 'invoke-webrequest', 'http://', 'https://')
_POSIX_EXECUTORS = ('sh',)


def _available_shells():
    return [p for p in (shutil.which(s) for s in ('sh', 'bash', 'dash', 'zsh')) if p]


def _discover_obfuscator_names():
    return [p.stem for p in sorted((_REPO_ROOT / 'app' / 'obfuscators').glob('*.py'))
            if not p.stem.startswith('_')]


def _executor_names(obf_cls):
    names = set()
    for executors in obf_cls().supported_platforms.values():
        names.update(executors)
    return sorted(names)


class _TypeTestLink:
    def __init__(self, plain, executor):
        self.command = base64.b64encode(plain.encode()).decode()
        self.executor = types.SimpleNamespace(name=executor)
        self.id = 'type-test-link'


def _faithful_dispatch(self, link, **kwargs):
    # Mimic core's BaseObfuscator.run dispatch, but WITHOUT its fallback to the
    # plaintext command, so any obfuscator is driven through its real executor
    # (including those that override run()).
    return getattr(self, link.executor.name)(link, **kwargs)


def _build(obf_cls, plain, executor):
    import app.utility.base_obfuscator as base_obfuscator
    orig = base_obfuscator.BaseObfuscator.run
    base_obfuscator.BaseObfuscator.run = _faithful_dispatch
    try:
        return obf_cls().run(_TypeTestLink(plain, executor))
    finally:
        base_obfuscator.BaseObfuscator.run = orig


def _contains_exec_primitive(command):
    low = command.lower()
    return any(p in low for p in _EXEC_PRIMITIVES)


def _assert_reproduce_or_refuse(obf_cls):
    shells = _available_shells()
    assert shells, 'no shell available to run the type test'
    executors = _executor_names(obf_cls)
    assert executors, '%s claims no executor in any platform' % obf_cls.__module__
    for executor in executors:
        for plain, expected_out, expected_code in _HARMLESS_CASES:
            # Build offline: an obfuscator that fetches a remote resource must not
            # reach the network in tests; patch it out and let it use a local file.
            with patch('os.path.isfile', return_value=True), \
                 patch('requests.get', side_effect=OSError('no network in tests')):
                try:
                    built = _build(obf_cls, plain, executor)
                except NotImplementedError:
                    continue  # a declared refusal: nothing is emitted, nothing runs
                except Exception as e:
                    raise AssertionError(
                        '%s/%s raised %r while building - a bug, not a declared refusal'
                        % (obf_cls.__module__, executor, e))
            assert isinstance(built, str) and built.strip(), (
                '%s/%s produced no runnable command (%r)' % (obf_cls.__module__, executor, built))
            runnable_here = (executor in _POSIX_EXECUTORS
                             and not any(h in built.lower() for h in _NETWORK_HINTS))
            if not runnable_here:
                # Cannot execute it here (PowerShell, or it fetches a remote resource):
                # at least require that it executes the payload rather than printing it.
                assert _contains_exec_primitive(built), (
                    '%s/%s builds a command that never executes the payload: %r'
                    % (obf_cls.__module__, executor, built))
                continue
            for shell in shells:
                proc = subprocess.run([shell, '-c', built], capture_output=True, text=True, timeout=30)
                reproduced = proc.stdout == expected_out and proc.returncode == expected_code
                assert reproduced, (
                    '%s/%s in %s: obfuscated %r ran as %r/%r, expected %r/%r - a step '
                    'that did not reproduce the command'
                    % (obf_cls.__module__, executor, shell, plain,
                       proc.stdout, proc.returncode, expected_out, expected_code))


@pytest.mark.parametrize('name', _discover_obfuscator_names())
def test_obfuscator_reproduces_or_refuses(name):
    _assert_reproduce_or_refuse(_load_obfuscator(name))


# ----- planted faults of the same type: each must be caught -----
#
# Six broken obfuscators, one per way the fault can hide. The run-time check
# above must flag every one. If it stops catching any of them, the guarantee
# the real obfuscators rely on has weakened.

def _load_planted(tmp_path, name, body):
    src = (
        'from app.utility.base_obfuscator import BaseObfuscator\n'
        'class Obfuscation(BaseObfuscator):\n'
        '    @property\n'
        '    def supported_platforms(self):\n'
        '        return %s\n'
        '%s'
    ) % body
    path = tmp_path / ('%s.py' % name)
    path.write_text(src)
    spec = importlib.util.spec_from_file_location('obfuscators.%s' % name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.Obfuscation


_PLANTED = {
    # sh that only echoes the decoded text instead of running it (the A2 fault).
    'echo_only': ('dict(darwin=["sh"], linux=["sh"])',
                  '    def sh(self, link):\n'
                  '        return \'echo "$(echo %s | base64 --decode)"\' % link.command\n'),
    # psh that only prints the command: caught via the supported psh executor.
    'psh_print_only': ('dict(windows=["psh"], darwin=["sh"], linux=["sh"])',
                       '    def sh(self, link):\n'
                       '        return \'eval "$(echo %s | base64 --decode)"\' % link.command\n'
                       '    def psh(self, link):\n'
                       '        return \'write-output "$(echo %s | base64 --decode)"\' % link.command\n'),
    # sh that mangles the command so it fails with a non-zero exit even for a
    # command that should succeed.
    'nonsense': ('dict(darwin=["sh"], linux=["sh"])',
                 '    def sh(self, link):\n'
                 '        return \'exit 5\'\n'),
    # sh with a typo that raises at build time: a bug, not a declared refusal.
    'typo': ('dict(darwin=["sh"], linux=["sh"])',
             '    def sh(self, link):\n'
             '        return self.this_attribute_does_not_exist(link)\n'),
    # sh that returns no command at all.
    'returns_none': ('dict(darwin=["sh"], linux=["sh"])',
                     '    def sh(self, link):\n'
                     '        return None\n'),
    # a fetch-a-resource obfuscator that only prints the payload (echo, not eval),
    # hidden behind a network hint that the old test skipped entirely.
    'fetch_echo': ('dict(darwin=["sh"], linux=["sh"])',
                   '    def sh(self, link):\n'
                   '        return \'curl -s http://127.0.0.1/x > p; echo "$(cat p)"\'\n'),
}


@pytest.mark.parametrize('name', sorted(_PLANTED))
def test_type_check_catches_planted_fault(name, tmp_path):
    platforms, body = _PLANTED[name]
    planted = _load_planted(tmp_path, name, (platforms, body))
    with pytest.raises(AssertionError):
        _assert_reproduce_or_refuse(planted)
