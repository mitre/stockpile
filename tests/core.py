"""Core with its API and this plugin turned on, in a folder of its own. Core loads the plugin and checks the login."""
import shutil
from importlib import import_module
from pathlib import Path
from unittest.mock import AsyncMock

from aiohttp import web

from app.api.rest_api import RestApi
from app.api.v2 import make_app, request_size_middleware
from app.api.v2.security import pass_option_middleware
from app.objects.c_plugin import Plugin
from app.service.app_svc import AppService
from app.service.auth_svc import HEADER_API_KEY, AuthService
from app.service.contact_svc import ContactService
from app.service.data_svc import DataService
from app.service.event_svc import EventService
from app.service.file_svc import FileSvc
from app.service.knowledge_svc import KnowledgeService
from app.service.learning_svc import LearningService
from app.service.planning_svc import PlanningService
from app.service.rest_svc import RestService
from app.utility.base_service import BaseService
from app.utility.base_world import BaseWorld
from server import init_swagger_documentation

PLUGIN = Path(__file__).resolve().parents[1]
CALDERA = PLUGIN.parents[1]
SETTINGS = dict(main='default', agents='agents', payloads='payloads')  # the files in the folder conf of core
FOLDERS_OF_CORE = ('conf', 'static')
SERVICES = (DataService, KnowledgeService, ContactService, PlanningService, RestService, AuthService, FileSvc, LearningService, EventService)
WEB_CONTACTS = ('contact_http', 'contact_html')  # these answer on the web server and open no port of their own
NOT_COPIED = shutil.ignore_patterns('.git', '__pycache__', 'tests', '*.tar.gz', '*.zip')
TEAMS = ('red', 'blue')


def copy_plugin(folder):
    """A plugin can write into its folder. -> The folder of the copy in this folder."""
    return Path(shutil.copytree(PLUGIN, folder / 'plugins' / PLUGIN.name, ignore=NOT_COPIED))


class Core:

    async def start(self, aiohttp_client, monkeypatch, folder, saved=None):
        """`folder` holds a copy of the plugin, `saved` the objects of an earlier start."""
        monkeypatch.setattr(BaseService, '_services', {})
        monkeypatch.setattr(BaseWorld, '_app_configuration', {})
        monkeypatch.setattr(EventService, 'fire_event', AsyncMock())
        for name, file in SETTINGS.items():
            BaseWorld.apply_config(name, BaseWorld.strip_yml(CALDERA / 'conf' / f'{file}.yml')[0])
        self.keys = {team: BaseWorld.get_config('api_key_' + team) for team in TEAMS}
        settings = dict(BaseWorld.get_config(), plugins=[PLUGIN.name], exfil_dir='exfil', reports_dir='reports')
        BaseWorld.apply_config('main', settings, apply_hash=True)
        for name in ('data/' + kind for kind in DataService().schema):
            (folder / name).mkdir(parents=True, exist_ok=True)
        for name in FOLDERS_OF_CORE:
            shutil.copytree(CALDERA / name, folder / name, dirs_exist_ok=True)
        monkeypatch.chdir(folder)

        self.app = web.Application(middlewares=[pass_option_middleware, request_size_middleware])
        app_svc = AppService(self.app)
        for service in SERVICES:
            service()
        self.services = app_svc.get_services()
        self.services['data_svc'].ram.update(saved or {})
        for name in WEB_CONTACTS:
            await import_module('app.contacts.' + name).Contact(self.services).start()
        plugin, application = Plugin(name=PLUGIN.name), web.Application()
        assert plugin.load_plugin()
        for hook in (plugin.enable, plugin.expand):
            await app_svc.run_plugin_hook(hook, application)
        assert plugin.enabled and not plugin.error, plugin.error
        await app_svc.plugin_routes.swap(plugin.name, application)
        await RestApi(self.services).enable()
        await self.services['auth_svc'].apply(self.app, settings['users'])
        await self.services['auth_svc'].set_login_handlers(self.services)
        app_svc.register_subapp('/api/v2', make_app(self.services))
        init_swagger_documentation(self.app)
        self.client = await aiohttp_client(self.app)
        return self

    async def ask(self, method, path, team='red', **options):
        """-> The status and the answer to a user of this team, or without a team to somebody without a login. The key of any other team is wrong."""
        headers = {HEADER_API_KEY: self.keys.get(team, 'wrong')} if team else {}
        async with self.client.request(method, path, headers=headers, allow_redirects=False, **options) as answer:
            return answer.status, await (answer.json() if answer.content_type == 'application/json' else answer.text())
