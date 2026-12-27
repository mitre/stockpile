"""Every address of Caldera in the files of this plugin is one of today, and something answers there. The plugin itself answers only below
/api/v2/plugins/<name of the plugin>/, and only a user.

The test finds the files, the addresses in them and the routes by itself. It does not see an address that a program puts together from parts."""
import re

import pytest
from aiohttp.test_utils import make_mocked_request

from plugins.stockpile.tests.core import CALDERA, PLUGIN, Core, copy_plugin

FEWEST_ADDRESSES, FEWEST_ROUTES = 21, 0  # so many are there. One less: it is gone, or its first part is wrong and the search below did not know it
LEFT_OUT = {'tests/'}  # what Caldera or a user of the plugin adds, and the tests
OUTSIDE = {}  # routes in another place, with the reason

PLACE, PLACE_BEFORE = f'/api/v2/plugins/{PLUGIN.name}/', f'/plugin/{PLUGIN.name}/'
OLD = re.compile(r'/(plugin|file/download_exfil|api(?!/(v2|docs)(/|$)))(/|$)')
METHODS = ('GET', 'POST', 'PUT', 'PATCH', 'DELETE')
CALL = re.compile(r"""\$api\s*\.(\w+)\(\s*['"`]""")
FILLED_IN = re.compile(r'[$#]?\{[^{}]*\}|%s|\$\w+|<[\w-]+>')
SERVER = re.compile(r"""(^|[(=\[]|[})]|%s|\$\w+|//(localhost|[\d.]+|[^/]*:\d+))$""")  # what is in front of an address: nothing, or the name of the server
LITERAL = re.compile(r"""(['"`])(/[A-Za-z][^\s'"`?#]*)[^\s'"`]*\1""")
REST = r"""(?:(?<=/)<[\w-]+>|[^\s'"`?#,;)<>|\\])*"""
AT_SERVER = re.compile(r"""(?:/(?:localhost|127\.0\.0\.1)(?::\d+)?|[$#]?\{[\w.]*server\w*\}|\$server)(/%s)""" % REST, re.IGNORECASE)
NO_SLASH = re.compile(r"""(?<=['"`])(?:api|plugin|file)/%s""" % REST)  # a text can lack the first slash
PAGES, MANUAL = CALDERA / 'plugins/magma/src/router.js', CALDERA / 'plugins/fieldmanual/sphinx-docs'
SERVED, IS_OLD, LOST, NOT_KNOWN = 'something answers', 'an old address', 'nothing answers', 'the plugin with the pages is not here'


@pytest.fixture
async def core(aiohttp_client, monkeypatch, tmp_path):
    copy_plugin(tmp_path)
    return await Core().start(aiohttp_client, monkeypatch, tmp_path)


def read_files():
    """{path: text}"""
    files = {}
    for path in sorted(PLUGIN.rglob('*')):
        name = path.relative_to(PLUGIN).as_posix()
        if path.is_file() and not any(part.startswith('.') or part == '__pycache__' for part in name.split('/')) and not any(name.startswith(left_out) for left_out in LEFT_OUT):
            try:
                files[name] = path.read_text(encoding='utf-8')
            except UnicodeDecodeError:
                continue  # a program or a picture
    return files


def find_addresses(core, files):
    """{(file, method, address)}. The method is None where the text does not tell it. A page is asked from a browser, so each text in it that begins with
    a slash is an address. Anywhere else an address is known by the server in front of it, or by its first part: those of the routes that are there,
    and those of old."""
    routes = [resource.canonical for resource in core.app.router.resources()] + [address for _, address in routes_of(core)]
    parts = [part for part in (route.split('/')[1:] for route in routes) if re.match(r'[\w-]+$', part[0])]
    alone, more = {part[0] for part in parts if len(part) == 1}, {part[0] for part in parts if len(part) > 1} | {'api', 'plugin'}
    known = re.compile(r"""([^\s'"`]*?)(/(?:(?:%s)(?![\w.-])|(?:%s)/)%s)""" % ('|'.join(sorted(alone)), '|'.join(sorted(more)), REST))
    found = set()
    for file, text in files.items():
        methods = {call.end(): call[1].upper() for call in CALL.finditer(text)}
        places = {address.start(2): address[2] for address in known.finditer(text) if SERVER.search(address[1])}
        places.update({address.start(1): address[1] for address in AT_SERVER.finditer(text)})
        places.update({address.start(): '/' + address[0] for address in NO_SLASH.finditer(text)})
        if file.endswith(('.vue', '.html', '.js')):
            places.update({address.start(2): address[2] for address in LITERAL.finditer(text)})
        found |= {(file, methods.get(place), FILLED_IN.sub('x', address)) for place, address in places.items()}
    return found


def routes_of(core):
    return sorted({(route.method, route.resource.canonical) for route in core.services['app_svc'].plugin_routes if route.method != 'HEAD'})


async def judge(core, method, address):
    if OLD.match(address):
        return IS_OLD
    matches = [await core.app.router.resolve(make_mocked_request(way, address)) for way in ([method] if method else METHODS)]
    resources = {match.route.resource for match in matches if match.http_exception is None}
    pages = {resource for resource in resources if resource.canonical == '/{tail}'}  # it answers whatever is asked. The script of the page looks at the address
    if resources - pages:
        files = next(iter(resources - pages)).get_info()
        return SERVED if 'directory' not in files or (files['directory'] / address.removeprefix(files['prefix'] + '/')).is_file() else LOST
    return judge_page(address) if pages else LOST


def judge_page(address):
    manual = re.match(r'/docs/([\w-]+)\.html$', address)
    if not (MANUAL if manual else PAGES).exists():
        return NOT_KNOWN
    if manual:
        return SERVED if any(MANUAL.glob(manual[1] + '.*')) else LOST
    pages = [re.sub(r':\w+', '[^/]+', page) for page in re.findall(r"""path: ["'](/[\w/:.-]*)["']""", PAGES.read_text(encoding='utf-8'))]
    return SERVED if any(re.fullmatch(page, address) for page in pages) else LOST


async def test_every_address_is_one_of_today_and_answers(core):
    found = {address: await judge(core, *address[1:]) for address in find_addresses(core, read_files())}
    assert len(found) >= FEWEST_ADDRESSES
    assert {address: answer for address, answer in found.items() if answer in (IS_OLD, LOST)} == {}
    if NOT_KNOWN in found.values():
        pytest.skip('Not all pages can be looked up: %s' % {address for address, answer in found.items() if answer == NOT_KNOWN})


@pytest.mark.parametrize('file, text, expected', [
    ('page.vue', '$api.post("/api/v2/agents", x)', {('POST', '/api/v2/agents'): SERVED}),
    ('page.vue', '$api.put(`/api/v2/agents`, x)', {('PUT', '/api/v2/agents'): LOST}),
    ('page.vue', '$api\n.get(\n"/api/v2/agents/${paw}?include=paw")', {('GET', '/api/v2/agents/x'): SERVED}),
    ('page.vue', '$api.get("/api/v2/plugins/%s/unknown")' % PLUGIN.name, {('GET', PLACE + 'unknown'): LOST}),
    ('page.vue', '$api.get("%sgui")' % PLACE_BEFORE, {('GET', PLACE_BEFORE + 'gui'): IS_OLD}),
    ('page.js', "fetch('/api/rest', {method: 'POST'})", {(None, '/api/rest'): IS_OLD}),
    ('page.html', '<img src="/gui/img/unknown.png"><script src="/gui/js/shared.js">', {(None, '/gui/img/unknown.png'): LOST, (None, '/gui/js/shared.js'): SERVED}),
    ('page.vue', "$api.get('api/rest')", {('GET', '/api/rest'): IS_OLD}),
    ('page.vue', "$api.get('api/v2/plugins/%s/unknown')" % PLUGIN.name, {('GET', PLACE + 'unknown'): LOST}),
    ('code.py', "address = '%sgui'" % PLACE_BEFORE[1:], {(None, PLACE_BEFORE + 'gui'): IS_OLD}),
    ('page.html', '<a href="/unknown/page.css">', {(None, '/unknown/page.css'): LOST}),
    ('code.py', "address = '%sgui'" % PLACE_BEFORE, {(None, PLACE_BEFORE + 'gui'): IS_OLD}),
    ('code.py', "'%s/file/download' % server, '/tmp/file', 'data/api/x', 'https://example.org/api/rest'", {(None, '/file/download'): SERVED}),
    ('agent.go', 'server + "/beacon", fmt.Sprintf("%s/file/downloads", server)', {(None, '/beacon'): SERVED, (None, '/file/downloads'): LOST}),
    ('ability.yml', '$url="$server/file/upload"; curl #{server}/api/agents; ./file/x', {(None, '/file/upload'): SERVED, (None, '/api/agents'): IS_OLD}),
    ('ability.yml', '$server/unknown "#{server}/files/x" http://localhost:8888/weathers', {(None, '/unknown'): LOST, (None, '/files/x'): LOST, (None, '/weathers'): LOST}),
    ('README.md', 'curl http://localhost:8888/file/download_exfil?file=x', {(None, '/file/download_exfil'): IS_OLD}),
    ('README.md', '`/api/v2/operations/<id>/steps`, </api>, "$folder"/file', {(None, '/api/v2/operations/x/steps'): SERVED}),
])
async def test_the_search_sees_each_kind_of_address(core, file, text, expected):
    assert {address[1:]: await judge(core, *address[1:]) for address in find_addresses(core, {file: text})} == expected


async def test_every_route_is_in_its_place_and_needs_a_login(core):
    routes = routes_of(core)
    assert len(routes) >= FEWEST_ROUTES
    assert {address for _, address in routes if not address.startswith(PLACE)} == set(OUTSIDE)
    for method, address in routes:
        for team in (None, 'nobody'):
            assert address in OUTSIDE or (await core.ask(method, address, team, json={}))[0] == 401, (method, address, team)


async def test_nothing_answers_at_the_places_before(core):
    before = [(method, address.replace(PLACE, PLACE_BEFORE)) for method, address in routes_of(core) if address.startswith(PLACE)]
    for method, address in [*before, ('GET', PLACE_BEFORE + 'gui')]:
        assert (await core.ask(method, address, json={}))[0] == 404, (method, address)
