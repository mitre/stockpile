"""Every parser answers any output with a list, and finds something in the output that it is made for.

Caldera asks for the length of the answer: with None or an error instead of a list, the facts of the step are lost and only
the debug log says so.

What a parser finds stands in the output, also when a line of it is missing. A later step runs with a value that was made up.

The parsers are found, not listed: those of this plugin, and those of Caldera and of its other plugins if this plugin is in
the plugins folder of Caldera. Each one gets the mappings of the abilities that use it. What Caldera has in app/learning is
not for abilities, and is not checked here.
"""

import ast
import importlib.util
import re
import sys
from pathlib import Path

import pytest
import yaml

from tests.conftest import FakeFact, FakeMapper

PLUGIN = Path(__file__).resolve().parents[1]
OF_THIS_PLUGIN = 'plugins.stockpile.'
WITHOUT_ABILITY = [dict(source='a.b', edge='has', target='c.d', custom_parser_vals=dict(source='text'))]

EXPECTED_OUTPUT = {
    'plugins.atomic.app.parsers.atomic_powershell': '    + FullyQualifiedErrorId : CommandNotFoundException',
    'plugins.emu.app.parsers.vssadmin_shadow': '    Shadow Copy Volume Name: \\\\?\\GLOBALROOT\\Device\\HarddiskVolumeShadowCopy1',
    'plugins.response.app.parsers.basic_strip': '  text  ',
    'plugins.response.app.parsers.childprocess': 'ProcessId: 42',
    'plugins.response.app.parsers.ecs_sysmon': '{"_id": "1", "_source": {"process": {"entity_id": "{2}", "pid": 42}}}',
    'plugins.response.app.parsers.key_value': 'C:\\file.txt > 0123abcd',
    'plugins.response.app.parsers.ports': '[{"pid": 42, "port": 8080}]',
    'plugins.response.app.parsers.process': '42',
    'plugins.response.app.parsers.processguids': 'ProcessGuid: {1}\nProcessId: 42\nParentProcessGuid: {2}\nParentProcessId: 4',
    'plugins.response.app.parsers.sysmon': 'Id : 1\nRecordId : 2\nUser: DOMAIN\\user',
    'plugins.stockpile.app.parsers.54ndc47_remote_copy': 'VERBOSE: Performing the operation "Copy File" on target "Item: a"',
    'plugins.stockpile.app.parsers.acrn': 'vm1\t\tstarted',
    'plugins.stockpile.app.parsers.antivirus': 'Norton Security',
    'plugins.stockpile.app.parsers.basic': 'text',
    'plugins.stockpile.app.parsers.bookmarks': '{"roots": {"bookmark_bar": {"children": [{"name": "a", "url": "https://example.com"}]}}}',
    'plugins.stockpile.app.parsers.broadcastip': 'inet 192.168.1.5 netmask 255.255.255.0 broadcast 192.168.1.255',
    'plugins.stockpile.app.parsers.esc_auth': "Got hash for 'user@example.com': 0123456789abcdef0123456789abcdef:0123456789abcdef0123456789abcdef",
    'plugins.stockpile.app.parsers.esc_find': ('{"Certificate Templates": {"0": {\n"Template Name": "User",\n'
                                               '"Certificate Authorities": ["EXAMPLE-CA"],\n"[!] Vulnerabilities": {"ESC1": "text"}}}}'),
    'plugins.stockpile.app.parsers.esc_pfx': '/tmp/user.pfx',
    'plugins.stockpile.app.parsers.filename': 'report.txt',
    'plugins.stockpile.app.parsers.firewallping': '    Packets: Sent = 4, Received = 4, Lost = 0 (0% loss),',
    'plugins.stockpile.app.parsers.gdomain': 'dnshostname : dc01.example.com\noperatingsystemversion : 10.0 (17763)',
    'plugins.stockpile.app.parsers.ipaddr': 'inet 192.168.1.5',
    'plugins.stockpile.app.parsers.json': '{"Id": 42, "Path": "C:\\\\file.txt"}',
    'plugins.stockpile.app.parsers.katz': ('Authentication Id : 0 ; 1\nLogon Server : DC01\nmsv :\n[00000003] Primary\n'
                                           '* Username : user\n* Domain : DOMAIN\n* NTLM : 0123abcd\n'
                                           'wdigest :\n* Username : user\n* Domain : DOMAIN\n* Password : text\n'),
    'plugins.stockpile.app.parsers.nbtstat': 'WORKGROUP <00> GROUP',
    'plugins.stockpile.app.parsers.net_view': 'Public      Disk',
    'plugins.stockpile.app.parsers.netlocalgroup': ('ComputerName : HOST\r\nMemberName : DOMAIN\\user\r\nSID : S-1-5-21\r\n'
                                                    'IsGroup : False\r\nIsDomain : True\r\n\r\nWARNING'),
    'plugins.stockpile.app.parsers.nmap': '22/tcp open ssh',
    'plugins.stockpile.app.parsers.printer_queue': '1 user 1 report.txt 1024 bytes',
    'plugins.stockpile.app.parsers.reverse_nslookup': 'Name:\thost.example.com\nAddress:\t192.168.1.5',
    'plugins.stockpile.app.parsers.scan': '192.168.1.5:22',
    'plugins.stockpile.app.parsers.share_mounted': 'The command completed successfully.',
    'plugins.stockpile.app.parsers.ssh': 'ssh user@192.168.1.5',
    'plugins.stockpile.app.parsers.static': 'text',
    'plugins.stockpile.app.parsers.wifipref': '    All User Profile     : Home',
}
OTHER_OUTPUT = {
    'nothing': '',
    'blank lines': ' \n\n',
    'words': 'some words\nmore words',
    'number': '42',
    'JSON object': '{"a": [1]}',
    'JSON list': '[{"a": null}]',
    'JSON null': 'null',
    'separators': ':::\n||\n==\n\t\t',
    'control characters': '\u00e9\x00\x1b[0m',
    'long line': 'a:b ' * 2000,
    'markup': '<a><b/></a>',
}
NOT_JSON = {'nothing', 'blank lines', 'words', 'separators', 'control characters', 'long line', 'markup'}
KNOWN_ISSUES = {
    'plugins.response.app.parsers.ecs_sysmon':
        ((KeyError, ValueError), NOT_JSON | {'JSON object'}, 'takes the events that it expects only'),
    'plugins.response.app.parsers.key_value':
        ((IndexError, ValueError), set(OTHER_OUTPUT) - {'nothing', 'blank lines', 'markup'}, 'takes lines with a separator only'),
    'plugins.response.app.parsers.ports':
        ((KeyError, TypeError), set(OTHER_OUTPUT), 'takes a list of ports only'),
    'plugins.stockpile.app.parsers.bookmarks':
        ((KeyError, TypeError), {'number', 'JSON object', 'JSON list'}, 'takes the objects that it expects only'),
    'plugins.stockpile.app.parsers.reverse_nslookup':
        (TypeError, set(OTHER_OUTPUT), 'takes output with a name and an address only'),
    'plugins.stockpile.app.parsers.scan':
        (IndexError, set(OTHER_OUTPUT) - {'nothing', 'JSON object', 'JSON list', 'long line'}, 'takes lines with a separator only'),
}
NOT_FROM_THE_OUTPUT = {
    'plugins.stockpile.app.parsers.netlocalgroup': 'gives the name of an ability, and fails without the block of the users',
}


def _folders():
    """This plugin, and Caldera with its other plugins if they are there."""
    caldera = PLUGIN.parents[1]
    if PLUGIN.parent.name != 'plugins' or not (caldera / 'server.py').is_file():
        return {OF_THIS_PLUGIN: PLUGIN}
    others = [hook.parent for hook in sorted(PLUGIN.parent.glob('*/hook.py')) if hook.parent != PLUGIN]
    return {OF_THIS_PLUGIN: PLUGIN, '': caldera, **{f'plugins.{path.name}.': path for path in others}}


def _is_parser(path):
    tree = ast.parse(path.read_text(encoding='utf-8'))
    return any(isinstance(node, ast.ClassDef) and node.name == 'Parser' for node in tree.body)


def _find_parsers():
    """The file of each parser, by the name that abilities use for it."""
    return {name + '.'.join(path.relative_to(folder).with_suffix('').parts): path
            for name, folder in _folders().items() for path in sorted((folder / 'app').rglob('parsers/*.py')) if _is_parser(path)}


def _mappings_in(data):
    """The mappings in an ability file, as (parser, mappings). A file has them by the name of the parser, or in a list."""
    if isinstance(data, dict):
        parsers = data.get('parsers') or {}
        yield from parsers.items() if isinstance(parsers, dict) else [(parser['module'], parser['parserconfigs']) for parser in parsers]
        data = list(data.values())
    if isinstance(data, list):
        for value in data:
            yield from _mappings_in(value)


PARSERS = _find_parsers()


@pytest.fixture(scope='module')
def mappings():
    """All mappings that the abilities give to each parser."""
    found = {}
    for folder in _folders().values():
        for path in sorted((folder / 'data' / 'abilities').rglob('*.yml')):
            for module, configs in _mappings_in(yaml.safe_load(path.read_text(encoding='utf-8'))):
                found.setdefault(module, []).extend(configs)
    return found


@pytest.fixture
def parse(mappings, monkeypatch):
    """Gives an output to a parser, as Caldera does after a step."""
    # a parser of another plugin may use other files of its plugin; the stand-in for the package has no folder to find them in
    monkeypatch.setattr(sys.modules['plugins'], '__path__', [str(PLUGIN.parent)], raising=False)

    def _parse(module, output):
        spec = importlib.util.spec_from_file_location(module, PARSERS[module])
        loaded = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(loaded)
        mappers = [FakeMapper(source=config['source'], edge=config.get('edge'), target=config.get('target'),
                              custom_parser_vals=config.get('custom_parser_vals')) for config in mappings.get(module) or WITHOUT_ABILITY]
        used_facts = [FakeFact(trait=mapper.source, value='1') for mapper in mappers]
        return loaded.Parser(dict(module=module, mappers=mappers, used_facts=used_facts, source_facts=[])).parse(output)
    return _parse


def _cases():
    for module in PARSERS:
        error, outputs, reason = KNOWN_ISSUES.get(module, (None, (), ''))
        for output in OTHER_OUTPUT:
            marks = pytest.mark.xfail(strict=True, raises=error, reason=reason) if output in outputs else ()
            yield pytest.param(module, output, marks=marks)


@pytest.mark.parametrize('module, output', _cases())
def test_any_output_gives_a_list(module, output, parse):
    assert type(parse(module, OTHER_OUTPUT[output])) is list


@pytest.mark.parametrize('module', [module for module in PARSERS if module in EXPECTED_OUTPUT])
def test_expected_output_gives_results(module, parse):
    answer = parse(module, EXPECTED_OUTPUT[module])
    assert type(answer) is list
    assert len(answer) > 0


def _words(*texts):
    return {word for text in texts for word in re.findall(r'\w+', str(text).lower())}


@pytest.mark.parametrize('module', [pytest.param(module, marks=pytest.mark.xfail(strict=True, reason=NOT_FROM_THE_OUTPUT[module]))
                                    if module in NOT_FROM_THE_OUTPUT else module for module in PARSERS if module in EXPECTED_OUTPUT])
def test_values_stand_in_the_output(module, parse, mappings):
    """The parsers with known issues get the whole output only, because they stop with an error at other output."""
    lines = EXPECTED_OUTPUT[module].splitlines(keepends=True)
    left_out = () if module in KNOWN_ISSUES else range(len(lines))
    given = _words('1', *(config.get('custom_parser_vals') for config in mappings.get(module) or WITHOUT_ABILITY))
    for output in (''.join(lines), *(''.join(lines[:number] + lines[number + 1:]) for number in left_out)):
        found = [answer for answer in parse(module, output) if hasattr(answer, 'source')]
        values = [fact.value for answer in found for fact in (answer.source, answer.target) if fact and fact.value]
        assert [value for value in values if not _words(value) <= _words(output) | given] == [], output


def test_enough_parsers_are_checked():
    of_this_plugin = {module for module in PARSERS if module.startswith(OF_THIS_PLUGIN)}
    assert len(of_this_plugin) >= 26
    assert of_this_plugin <= set(EXPECTED_OUTPUT)
    names = tuple(name for name in _folders() if name)
    assert {module for module in (*EXPECTED_OUTPUT, *KNOWN_ISSUES) if module.startswith(names)} <= set(PARSERS)
