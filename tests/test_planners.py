"""Exhaustive tests for all planners in app/planners/."""

import importlib.util
from pathlib import Path
from unittest.mock import MagicMock, AsyncMock, patch

import pytest
import yaml

from tests.conftest import (
    FakeOperation, FakeLink, FakeAgent, FakeAbility, FakeExecutor,
    FakeFact, FakeAdversary, FakeGoal, FakeObjective, FakeParser, FakeParserConfig,
)

_REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_planner(name):
    path = _REPO_ROOT / 'app' / 'planners' / f'{name}.py'
    spec = importlib.util.spec_from_file_location(f'planners.{name}', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ===== batch planner =====

class TestBatchPlanner:
    Mod = _load_planner('batch')

    def test_init(self):
        op = FakeOperation()
        planning_svc = MagicMock()
        planner = self.Mod.LogicalPlanner(op, planning_svc)
        assert planner.state_machine == ['batch']
        assert planner.next_bucket == 'batch'
        assert planner.stopping_condition_met is False

    @pytest.mark.asyncio
    async def test_execute(self):
        op = FakeOperation()
        planning_svc = AsyncMock()
        planning_svc.execute_planner = AsyncMock()
        planner = self.Mod.LogicalPlanner(op, planning_svc)
        await planner.execute()
        planning_svc.execute_planner.assert_awaited_once_with(planner)

    @pytest.mark.asyncio
    async def test_batch_no_links(self):
        op = FakeOperation()
        planning_svc = AsyncMock()
        planning_svc.get_links = AsyncMock(return_value=[])
        planner = self.Mod.LogicalPlanner(op, planning_svc)
        await planner.batch()
        assert planner.next_bucket is None

    @pytest.mark.asyncio
    async def test_batch_with_links(self):
        op = FakeOperation()
        link = FakeLink(id='link-1')
        call_count = [0]

        async def get_links_side_effect(operation):
            call_count[0] += 1
            if call_count[0] == 1:
                return [link]
            return []

        planning_svc = AsyncMock()
        planning_svc.get_links = get_links_side_effect
        planner = self.Mod.LogicalPlanner(op, planning_svc)
        await planner.batch()
        assert planner.next_bucket is None
        assert len(op._applied) == 1

    def test_stopping_conditions(self):
        op = FakeOperation()
        planning_svc = MagicMock()
        conditions = [FakeFact(trait='stop', value='now')]
        planner = self.Mod.LogicalPlanner(op, planning_svc, stopping_conditions=conditions)
        assert len(planner.stopping_conditions) == 1


# ===== buckets planner =====

class TestBucketsPlanner:
    Mod = _load_planner('buckets')

    def test_init(self):
        op = FakeOperation()
        planning_svc = MagicMock()
        planner = self.Mod.LogicalPlanner(op, planning_svc)
        assert planner.next_bucket == 'initial_access'
        assert len(planner.state_machine) == 12
        assert planner.current_length == 0

    @pytest.mark.asyncio
    async def test_execute(self):
        op = FakeOperation()
        planning_svc = AsyncMock()
        planning_svc.execute_planner = AsyncMock()
        planner = self.Mod.LogicalPlanner(op, planning_svc)
        await planner.execute()
        planning_svc.execute_planner.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_initial_access(self):
        op = FakeOperation()
        planning_svc = AsyncMock()
        planning_svc.exhaust_bucket = AsyncMock()
        planning_svc.default_next_bucket = AsyncMock(return_value='defense_evasion')
        planner = self.Mod.LogicalPlanner(op, planning_svc)
        await planner.initial_access()
        planning_svc.exhaust_bucket.assert_awaited_once_with(planner, 'initial-access', op)
        assert planner.next_bucket == 'defense_evasion'

    @pytest.mark.asyncio
    async def test_discovery(self):
        op = FakeOperation()
        planning_svc = AsyncMock()
        planning_svc.exhaust_bucket = AsyncMock()
        planning_svc.default_next_bucket = AsyncMock(return_value='execution')
        planner = self.Mod.LogicalPlanner(op, planning_svc)
        await planner.discovery()
        planning_svc.exhaust_bucket.assert_awaited_once_with(planner, 'discovery', op)

    @pytest.mark.asyncio
    async def test_impact_no_progress_auto_close(self):
        op = FakeOperation(auto_close=True, chain=[])
        planning_svc = AsyncMock()
        planning_svc.exhaust_bucket = AsyncMock()
        planning_svc.log = MagicMock()
        planner = self.Mod.LogicalPlanner(op, planning_svc)
        planner.current_length = 0
        await planner.impact()
        assert planner.next_bucket is None

    @pytest.mark.asyncio
    async def test_impact_progress_continues(self):
        link = FakeLink()
        op = FakeOperation(chain=[link])
        planning_svc = AsyncMock()
        planning_svc.exhaust_bucket = AsyncMock()
        planning_svc.default_next_bucket = AsyncMock(return_value='initial_access')
        planner = self.Mod.LogicalPlanner(op, planning_svc)
        planner.current_length = 0
        await planner.impact()
        assert planner.current_length == 1
        assert planner.next_bucket == 'initial_access'

    @pytest.mark.asyncio
    async def test_all_bucket_methods_exist(self):
        op = FakeOperation()
        planning_svc = AsyncMock()
        planning_svc.exhaust_bucket = AsyncMock()
        planning_svc.default_next_bucket = AsyncMock(return_value=None)
        planner = self.Mod.LogicalPlanner(op, planning_svc)
        for bucket in planner.state_machine:
            assert hasattr(planner, bucket)
            assert callable(getattr(planner, bucket))


# ===== bayes planner =====

class TestBayesPlanner:
    Mod = _load_planner('bayes')

    def _make_planner(self, **kwargs):
        op = kwargs.pop('operation', FakeOperation())
        planning_svc = kwargs.pop('planning_svc', MagicMock())
        planning_svc.log = MagicMock()
        return self.Mod.LogicalPlanner(
            operation=op,
            planning_svc=planning_svc,
            min_prob_link_success=kwargs.get('min_prob_link_success', 0.49),
            min_link_data=kwargs.get('min_link_data', 3),
            debug=kwargs.get('debug', False),
        )

    def test_init(self):
        planner = self._make_planner()
        assert planner.state_machine == ['bayes_state']
        assert planner.next_bucket == 'bayes_state'
        assert planner.links_executed == 0
        assert planner.matrix_past_links is None

    @pytest.mark.asyncio
    async def test_execute(self):
        planning_svc = AsyncMock()
        planning_svc.execute_planner = AsyncMock()
        planning_svc.log = MagicMock()
        planner = self._make_planner(planning_svc=planning_svc)
        await planner.execute()
        planning_svc.execute_planner.assert_awaited_once()

    def test_query_link_matrix_empty(self):
        planner = self._make_planner()
        result = planner._query_link_matrix([], {'Ability_ID': 'x'})
        assert result == []

    def test_query_link_matrix_match(self):
        planner = self._make_planner()
        # Build a row matching FEATURE_NAMES order
        from tests.conftest import FakeFact
        row = [
            'ab-1',  # Ability_ID
            'adv-1',  # Adversary_ID
            'Test',  # Adversary_Name
            'User',  # Agent_Privilege
            'http',  # Agent_Protocol
            'whoami',  # Command
            'psh',  # Executor_Name
            'windows',  # Executor_Platform
            'amd64',  # Host_Architecture
            {},  # Link_Facts
            0,  # Number_Facts
            'plain-text',  # Obfuscator
            'atomic',  # Planner
            0,  # Status
            True,  # Trusted_Status
            50,  # Visibility_Score
        ]
        result = planner._query_link_matrix([row], {'Ability_ID': 'ab-1'})
        assert len(result) == 1

    def test_query_link_matrix_no_match(self):
        planner = self._make_planner()
        row = ['ab-1'] + [''] * 15
        result = planner._query_link_matrix([row], {'Ability_ID': 'ab-2'})
        assert result == []

    def test_backup_atomic_ordering_empty(self):
        adversary = FakeAdversary(atomic_ordering=['ab-1', 'ab-2'])
        op = FakeOperation(adversary=adversary)
        planner = self._make_planner(operation=op)
        result = planner._backup_atomic_ordering([])
        assert result is None

    def test_backup_atomic_ordering_selects_first(self):
        adversary = FakeAdversary(atomic_ordering=['ab-1', 'ab-2'])
        op = FakeOperation(adversary=adversary)
        planner = self._make_planner(operation=op)
        link1 = FakeLink(ability=FakeAbility(ability_id='ab-2'))
        link2 = FakeLink(ability=FakeAbility(ability_id='ab-1'))
        result = planner._backup_atomic_ordering([link1, link2])
        assert result.ability.ability_id == 'ab-1'

    async def _pick_link(self, past, candidates):
        """Return the ability ID the planner picks, given (ability ID, status) pairs from past operations."""
        adversary = FakeAdversary(atomic_ordering=['ab-1', 'ab-2', 'ab-3'])
        planner = self._make_planner(operation=FakeOperation(adversary=adversary))

        def link(ability_id, status=0):
            return FakeLink(ability=FakeAbility(ability_id=ability_id), executor=FakeExecutor(), status=status)

        past_operation = FakeOperation(chain=[link(*entry) for entry in past], adversary=adversary)
        planner.matrix_past_links = await planner._build_past_links_matrix([past_operation])
        chosen = await planner._get_highest_probability_link([link(ability_id) for ability_id in candidates])
        return chosen.ability.ability_id if chosen else None

    @pytest.mark.asyncio
    async def test_untried_link_runs_when_known_links_are_unlikely(self):
        past = [('ab-1', 1)] * 3 + [('ab-2', 0)]
        assert await self._pick_link(past, ['ab-1', 'ab-2', 'ab-3']) == 'ab-2'
        assert await self._pick_link(past, ['ab-1', 'ab-3']) == 'ab-3'

    @pytest.mark.asyncio
    async def test_unlikely_link_is_still_dropped(self):
        assert await self._pick_link([('ab-1', 1)] * 3 + [('ab-2', 0)], ['ab-1']) is None

    @pytest.mark.asyncio
    async def test_no_successful_past_links(self):
        assert await self._pick_link([('ab-1', 1)] * 3, ['ab-1', 'ab-2']) == 'ab-2'
        assert await self._pick_link([('ab-1', 1)] * 3, ['ab-1']) is None

    def test_get_useful_facts(self):
        planner = self._make_planner()
        link = FakeLink()
        fact1 = FakeFact(trait='host.ip', value='10.0.0.5')
        fact2 = FakeFact(trait='safe.trait', value='value')
        link.used = [fact1, fact2]
        result = planner._get_useful_facts(link)
        # host. prefix should be excluded
        assert 'host.ip' not in result
        assert 'safe.trait' in result

    @pytest.mark.parametrize('statuses, expected', [
        ([1, 1, 1], (0, 3)), ([1, 0, 1, 1], (0.25, 4)), ([0, 0, 0], (1, 3)), ([1, 1], (None, 2)), ([], (None, 0)),
    ], ids=['none worked', 'one of four worked', 'all worked', 'too few', 'nothing yet'])
    async def test_probability_of_success(self, statuses, expected):
        link = dict(command='', executor=FakeExecutor(), ability=FakeAbility(ability_id='ab-1'))
        past = FakeOperation(adversary=FakeAdversary(), chain=[FakeLink(status=status, **link) for status in statuses])
        planner = self._make_planner()
        planner.matrix_past_links = await planner._build_past_links_matrix([past])
        chance, observations = planner._get_link_success_probability({'Ability_ID': 'ab-1'})
        assert (chance if chance is None else round(chance, 9), observations) == expected

    def test_feature_names(self):
        assert len(self.Mod.FEATURE_NAMES) == 16

    def test_update_after_links_constant(self):
        assert self.Mod.UPDATE_AFTER_LINKS == 10

    @pytest.mark.asyncio
    async def test_untried_links_run_when_best_known_link_is_low_probability(self):
        # Case test for the bayes early-exit fault: the one ability with enough
        # history has a low success chance, and a never-tried ability is still
        # available by atomic ordering. The docstring promises the untried link
        # runs; the pre-fix planner returned None and ended the operation.
        planner = _make_bayes_planner(self.Mod.LogicalPlanner)
        chosen, untried = await _run_low_prob_untried_scenario(planner)
        _assert_untried_not_dropped(chosen, untried)


# ===== bayes early-exit: find the planners at run time and check the type =====

def _make_bayes_planner(logical_planner_cls):
    adversary = FakeAdversary(atomic_ordering=['ab-tried', 'ab-untried'])
    planning_svc = MagicMock()
    planning_svc.log = MagicMock()
    return logical_planner_cls(
        operation=FakeOperation(adversary=adversary),
        planning_svc=planning_svc,
        min_prob_link_success=0.49,
        min_link_data=3,
    )


async def _run_low_prob_untried_scenario(planner):
    """Give the planner one ability with enough failed history (low probability)
    and one never-tried ability, then ask it to choose. Returns (chosen, untried)."""
    tried_id, untried_id = 'ab-tried', 'ab-untried'
    executor = dict(platform='linux', name='sh')
    past = FakeOperation(
        adversary=FakeAdversary(),
        chain=[FakeLink(status=1, command='', used=[], executor=FakeExecutor(**executor),
                        ability=FakeAbility(ability_id=tried_id)) for _ in range(4)],
    )
    planner.matrix_past_links = await planner._build_past_links_matrix([past])
    tried = FakeLink(command='', used=[], executor=FakeExecutor(**executor),
                     ability=FakeAbility(ability_id=tried_id))
    untried = FakeLink(command='', used=[], executor=FakeExecutor(**executor),
                       ability=FakeAbility(ability_id=untried_id))
    chosen = await planner._get_highest_probability_link([tried, untried])
    return chosen, untried


def _assert_untried_not_dropped(chosen, untried):
    assert chosen is not None, 'planner dropped never-tried links and ended the operation'
    assert chosen.ability.ability_id == untried.ability.ability_id


def _load_planner_from(path):
    spec = importlib.util.spec_from_file_location('planners.%s' % path.stem, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _discover_probability_planners(planners_dir=None):
    """Every planner that selects links by probability, discovered at run time by
    a public signal - its constructor takes min_prob_link_success - never by the
    names of its private methods.

    For comparison, the other planners do not drop never-tried steps, so the
    invariant below is not theirs to break: batch and look_ahead stop only when
    core returns no more links, guided omits by design the steps that lead to no
    goal, and buckets walks a fixed list of tactics. Only a probability planner
    weighs a step's past and so could wrongly discard one it has never run."""
    import inspect
    from pathlib import Path as _Path
    planners_dir = _Path(planners_dir) if planners_dir else (_REPO_ROOT / 'app' / 'planners')
    found = []
    for path in sorted(planners_dir.glob('*.py')):
        if path.stem.startswith('_'):
            continue
        mod = _load_planner_from(path)
        cls = getattr(mod, 'LogicalPlanner', None)
        if cls is None:
            continue
        try:
            params = inspect.signature(cls.__init__).parameters
        except (TypeError, ValueError):
            continue
        if 'min_prob_link_success' in params:
            found.append((path.stem, cls))
    return found


async def _drive_through_public_entry(planner):
    """Run the planner from its public entry (the current state bucket) with one
    ability that has enough failed history (low probability) and one never-tried
    ability both available, and report the links it actually ran. This exercises
    the real selection path, not a private method."""
    tried_id, untried_id = 'ab-tried', 'ab-untried'
    executor = dict(platform='linux', name='sh')
    past = FakeOperation(
        adversary=FakeAdversary(),
        chain=[FakeLink(status=1, command='', used=[], executor=FakeExecutor(**executor),
                        ability=FakeAbility(ability_id=tried_id)) for _ in range(4)],
    )
    planner.planning_svc.get_service.return_value.locate = AsyncMock(return_value=[past])
    planner.operation.agents = [FakeAgent()]
    tried = FakeLink(id='tried', command='', used=[], executor=FakeExecutor(**executor),
                     ability=FakeAbility(ability_id=tried_id))
    untried = FakeLink(id='untried', command='', used=[], executor=FakeExecutor(**executor),
                       ability=FakeAbility(ability_id=untried_id))
    planner.planning_svc.get_links = AsyncMock(return_value=[tried, untried])
    entry = getattr(planner, planner.next_bucket)
    await entry()
    return planner.operation._applied, untried


def _assert_ran_the_untried_link(applied, untried):
    assert applied, 'planner ran no link and ended the operation, dropping the never-tried ability'
    assert any(getattr(link, 'id', None) == untried.id for link in applied), (
        'planner never ran the untried ability: ran %r' % [getattr(link, 'id', None) for link in applied])


_PROBABILITY_PLANNERS = _discover_probability_planners()


@pytest.mark.asyncio
@pytest.mark.parametrize('name,logical_planner_cls', _PROBABILITY_PLANNERS,
                         ids=[n for n, _ in _PROBABILITY_PLANNERS])
async def test_probability_planners_run_untried_links_through_their_public_entry(name, logical_planner_cls):
    planner = _make_bayes_planner(logical_planner_cls)
    applied, untried = await _drive_through_public_entry(planner)
    _assert_ran_the_untried_link(applied, untried)


@pytest.mark.asyncio
async def test_type_check_catches_a_new_planner_that_drops_untried_links(tmp_path):
    # Plant a NEW planner file (not a subclass of the fixed one) carrying the old
    # fault - its low-probability branch ends the operation instead of falling
    # back to atomic ordering - then discover it at run time by the same public
    # signal and drive it through its public entry. The check must flag it.
    source = (_REPO_ROOT / 'app' / 'planners' / 'bayes.py').read_text()
    faulty = source.replace(
        'chosen_link = self._backup_atomic_ordering(links_insufficient_data)',
        'chosen_link = None')
    assert faulty != source, 'could not plant the fault: the fixed line was not found'
    (tmp_path / 'rogue_planner.py').write_text(faulty)
    discovered = _discover_probability_planners(tmp_path)
    assert discovered, 'the planted planner was not discovered at run time'
    _name, cls = discovered[0]
    planner = _make_bayes_planner(cls)
    applied, untried = await _drive_through_public_entry(planner)
    with pytest.raises(AssertionError):
        _assert_ran_the_untried_link(applied, untried)


# ===== look_ahead planner =====

class TestLookAheadPlanner:
    Mod = _load_planner('look_ahead')

    def test_init_defaults(self):
        op = FakeOperation()
        planning_svc = MagicMock()
        planning_svc.get_service = MagicMock(return_value=MagicMock())
        planner = self.Mod.LogicalPlanner(op, planning_svc)
        assert planner.depth == 3
        assert planner.discount == 0.9
        assert planner.default_reward == 1
        assert planner.state_machine == ['look_ahead']
        assert planner.next_bucket == 'look_ahead'

    def test_init_custom(self):
        op = FakeOperation()
        planning_svc = MagicMock()
        planning_svc.get_service = MagicMock(return_value=MagicMock())
        planner = self.Mod.LogicalPlanner(
            op, planning_svc, depth=5, discount=0.8,
            default_reward=2, ability_rewards={'ab-1': 10}
        )
        assert planner.depth == 5
        assert planner.discount == 0.8
        assert planner.default_reward == 2
        assert planner.ability_rewards == {'ab-1': 10}

    @pytest.mark.asyncio
    async def test_execute(self):
        op = FakeOperation()
        planning_svc = AsyncMock()
        planning_svc.execute_planner = AsyncMock()
        planning_svc.get_service = MagicMock(return_value=MagicMock())
        planner = self.Mod.LogicalPlanner(op, planning_svc)
        await planner.execute()
        planning_svc.execute_planner.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_future_reward_base_case(self):
        op = FakeOperation()
        planning_svc = MagicMock()
        planning_svc.get_service = MagicMock(return_value=MagicMock())
        planner = self.Mod.LogicalPlanner(op, planning_svc, depth=1)
        agent = FakeAgent()
        ability = FakeAbility(ability_id='ab-1')
        executor = FakeExecutor(parsers=[], command='test')
        ability._executor = executor
        # Depth > self.depth should return 0
        reward = await planner._future_reward(agent, ability, set(), 5)
        assert reward == 0

    @pytest.mark.asyncio
    async def test_future_reward_with_reward(self):
        op = FakeOperation()
        planning_svc = MagicMock()
        planning_svc.get_service = MagicMock(return_value=MagicMock())
        planner = self.Mod.LogicalPlanner(op, planning_svc, depth=1, default_reward=10)
        agent = FakeAgent()
        ability = FakeAbility(ability_id='ab-1')
        executor = FakeExecutor(parsers=[], command='test')
        ability._executor = executor
        reward = await planner._future_reward(agent, ability, set(), 0)
        # reward = 10 * 0.9^0 + 0 = 10
        assert reward == 10.0

    @pytest.mark.asyncio
    async def test_abilities_that_follow_empty(self):
        op = FakeOperation()
        planning_svc = MagicMock()
        planning_svc.get_service = MagicMock(return_value=MagicMock())
        planner = self.Mod.LogicalPlanner(op, planning_svc)
        agent = FakeAgent()
        ability = FakeAbility(ability_id='ab-1')
        executor = FakeExecutor(parsers=[], command='test')
        ability._executor = executor
        result = await planner._abilities_that_follow(agent, ability, set())
        assert result == []

    @pytest.mark.asyncio
    async def test_abilities_that_follow_with_match(self):
        op = FakeOperation()
        planning_svc = MagicMock()
        planning_svc.get_service = MagicMock(return_value=MagicMock())
        planner = self.Mod.LogicalPlanner(op, planning_svc)
        agent = FakeAgent()

        cfg = FakeParserConfig(source='host.ip', target='host.name')
        parser = FakeParser(parserconfigs=[cfg])
        exec1 = FakeExecutor(parsers=[parser], command='cmd1')
        ability1 = FakeAbility(ability_id='ab-1', _executor=exec1)

        exec2 = FakeExecutor(parsers=[], command='use #{host.ip} to connect')
        ability2 = FakeAbility(ability_id='ab-2', _executor=exec2)

        result = await planner._abilities_that_follow(agent, ability1, {ability2})
        assert len(result) == 1
        assert result[0].ability_id == 'ab-2'

    @pytest.mark.asyncio
    async def test_look_ahead_no_agents(self):
        op = FakeOperation(agents=[])
        planning_svc = AsyncMock()
        planning_svc.get_service = MagicMock(return_value=AsyncMock())
        planning_svc.execute_planner = AsyncMock()
        planner = self.Mod.LogicalPlanner(op, planning_svc)
        op.adversary = FakeAdversary(atomic_ordering=[])
        await planner.look_ahead()
        assert planner.next_bucket is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize('atomic_ordering, expected', [
        (['ab-1', 'ab-2'], ['ab-2', 'ab-1']),
        ([{'ability_id': 'ab-1', 'metadata': {'step_id': 's1'}}, 'ab-2'], ['ab-2', 'ab-1']),
        ([{'ability_id': 'ab-1', 'metadata': {'step_id': 's1'}}, 'ab-2',
          {'ability_id': 'ab-1', 'metadata': {'step_id': 's2'}}], ['ab-2', 'ab-1', 'ab-1']),
    ], ids=['plain ids', 'step with values', 'one ability twice'])
    async def test_look_ahead_runs_every_step(self, atomic_ordering, expected):
        abilities = {name: FakeAbility(ability_id=name, _executor=FakeExecutor(command='test')) for name in ('ab-1', 'ab-2')}
        links = [FakeLink(id=index, ability=abilities[step['ability_id'] if isinstance(step, dict) else step])
                 for index, step in enumerate(atomic_ordering)]
        op = FakeOperation(agents=[FakeAgent()], adversary=FakeAdversary(atomic_ordering=atomic_ordering))

        async def locate(_, match):
            return [ability for name, ability in abilities.items() if name in match['ability_id']]

        async def get_links(operation, agent, trim):
            return [link for link in links if link not in operation._applied]

        planning_svc = MagicMock()
        planning_svc.get_links = get_links
        planning_svc.get_service.return_value.locate = locate
        planner = self.Mod.LogicalPlanner(op, planning_svc, ability_rewards={'ab-2': 5})
        while planner.next_bucket:
            await planner.look_ahead()
        assert [link.ability.ability_id for link in op._applied] == expected
        uses = [link.id for link in op._applied if link.ability.ability_id == 'ab-1']
        assert uses == sorted(uses)


# ===== planners that support steps with their own values =====

def test_planners_marked_for_steps():
    # bayes and guided drop steps by design, so they must not carry the mark.
    planners = [yaml.safe_load(path.read_text()) for path in (_REPO_ROOT / 'data' / 'planners').glob('*.yml')]
    assert {planner['name'] for planner in planners if planner.get('supports_steps')} == {'batch', 'buckets', 'look ahead'}


# ===== guided planner =====

class TestGuidedPlanner:
    Mod = _load_planner('guided')

    def test_init(self):
        objective = FakeObjective(goals=[FakeGoal(target='host.ip')])
        adversary = FakeAdversary(atomic_ordering=['ab-1'])
        op = FakeOperation(objective=objective, adversary=adversary)
        planning_svc = MagicMock()
        planning_svc.get_service = MagicMock(return_value=MagicMock())
        planning_svc.log = MagicMock()
        planner = self.Mod.LogicalPlanner(op, planning_svc)
        assert planner.state_machine == ['guided']
        assert planner.next_bucket == 'guided'
        assert planner.half_life_penalty == self.Mod.DEFAULT_HALF_LIFE_PENALTY
        assert planner.half_life_gain == self.Mod.DEFAULT_HALF_LIFE_GAIN

    @pytest.mark.asyncio
    async def test_execute(self):
        objective = FakeObjective(goals=[])
        adversary = FakeAdversary(atomic_ordering=[])
        op = FakeOperation(objective=objective, adversary=adversary)
        planning_svc = AsyncMock()
        planning_svc.execute_planner = AsyncMock()
        planning_svc.get_service = MagicMock(return_value=MagicMock())
        planning_svc.log = MagicMock()
        planner = self.Mod.LogicalPlanner(op, planning_svc)
        await planner.execute()
        planning_svc.execute_planner.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_goal_without_matching_ability_is_skipped(self):
        executor = FakeExecutor(command='whoami', parsers=[FakeParser([FakeParserConfig(source='host.user.name')])])
        ability = FakeAbility(ability_id='ab-1', _executor=executor)
        goals = [FakeGoal(target='host.user.name'), FakeGoal(target='host.user.password')]
        op = FakeOperation(objective=FakeObjective(goals=goals), agents=[FakeAgent()],
                           adversary=FakeAdversary(atomic_ordering=['ab-1']))
        data_svc = MagicMock(locate=AsyncMock(return_value=[ability]))
        planning_svc = MagicMock(get_service=MagicMock(return_value=data_svc))
        planner = self.Mod.LogicalPlanner(op, planning_svc)
        graph = await planner._build_attack_graph(['ab-1'], None)
        assert await planner._build_distance_table(graph, goals) == {'ab-1': 1}

    def test_calculate_goal_action_penalty(self):
        objective = FakeObjective(goals=[])
        adversary = FakeAdversary(atomic_ordering=[])
        op = FakeOperation(objective=objective, adversary=adversary)
        planning_svc = MagicMock()
        planning_svc.get_service = MagicMock(return_value=MagicMock())
        planning_svc.log = MagicMock()
        planner = self.Mod.LogicalPlanner(op, planning_svc, goal_action_decay=2)
        result = planner._calculate_goal_action_penalty(max_value=5.0, effective_score=5.0)
        expected = 5.0 - 1 + float(5.0 + 1 - 5.0) / 2
        assert result == expected

    def test_calculate_non_goal_action_penalty_closer(self):
        objective = FakeObjective(goals=[])
        adversary = FakeAdversary(atomic_ordering=[])
        op = FakeOperation(objective=objective, adversary=adversary)
        planning_svc = MagicMock()
        planning_svc.get_service = MagicMock(return_value=MagicMock())
        planning_svc.log = MagicMock()
        planner = self.Mod.LogicalPlanner(op, planning_svc)
        # max_value > abs(absolute_score) => reset to absolute
        result = planner._calculate_non_goal_action_penalty(
            max_value=5.0, absolute_score=3.0, effective_score=2.0)
        assert result == 3.0

    def test_calculate_non_goal_action_penalty_not_closer(self):
        objective = FakeObjective(goals=[])
        adversary = FakeAdversary(atomic_ordering=[])
        op = FakeOperation(objective=objective, adversary=adversary)
        planning_svc = MagicMock()
        planning_svc.get_service = MagicMock(return_value=MagicMock())
        planning_svc.log = MagicMock()
        planner = self.Mod.LogicalPlanner(op, planning_svc, half_life_penalty=4)
        result = planner._calculate_non_goal_action_penalty(
            max_value=3.0, absolute_score=5.0, effective_score=4.0)
        assert result == 4.0 / 4

    def test_apply_effective_distance_penalty_goal_action(self):
        objective = FakeObjective(goals=[])
        adversary = FakeAdversary(atomic_ordering=[])
        op = FakeOperation(objective=objective, adversary=adversary)
        planning_svc = MagicMock()
        planning_svc.get_service = MagicMock(return_value=MagicMock())
        planning_svc.log = MagicMock()
        planner = self.Mod.LogicalPlanner(op, planning_svc)
        planner.last_action = FakeAbility(ability_id='ab-1')
        planner.goal_actions = {'ab-1'}
        result = planner._apply_effective_distance_penalty(5.0, 5.0, 5.0)
        assert isinstance(result, float)

    def test_apply_effective_distance_penalty_non_goal_action(self):
        objective = FakeObjective(goals=[])
        adversary = FakeAdversary(atomic_ordering=[])
        op = FakeOperation(objective=objective, adversary=adversary)
        planning_svc = MagicMock()
        planning_svc.get_service = MagicMock(return_value=MagicMock())
        planning_svc.log = MagicMock()
        planner = self.Mod.LogicalPlanner(op, planning_svc)
        planner.last_action = FakeAbility(ability_id='ab-1')
        planner.goal_actions = set()
        result = planner._apply_effective_distance_penalty(5.0, 3.0, 5.0)
        assert isinstance(result, float)

    def test_is_invalid_executor_none(self):
        objective = FakeObjective(goals=[])
        adversary = FakeAdversary(atomic_ordering=[])
        op = FakeOperation(objective=objective, adversary=adversary)
        planning_svc = MagicMock()
        planning_svc.get_service = MagicMock(return_value=MagicMock())
        planning_svc.log = MagicMock()
        planner = self.Mod.LogicalPlanner(op, planning_svc)
        assert planner._is_invalid_executor(None) is True

    def test_is_invalid_executor_no_command(self):
        objective = FakeObjective(goals=[])
        adversary = FakeAdversary(atomic_ordering=[])
        op = FakeOperation(objective=objective, adversary=adversary)
        planning_svc = MagicMock()
        planning_svc.get_service = MagicMock(return_value=MagicMock())
        planning_svc.log = MagicMock()
        planner = self.Mod.LogicalPlanner(op, planning_svc)
        executor = FakeExecutor(command=None)
        assert planner._is_invalid_executor(executor) is True

    def test_is_invalid_executor_valid(self):
        objective = FakeObjective(goals=[])
        adversary = FakeAdversary(atomic_ordering=[])
        op = FakeOperation(objective=objective, adversary=adversary)
        planning_svc = MagicMock()
        planning_svc.get_service = MagicMock(return_value=MagicMock())
        planning_svc.log = MagicMock()
        planner = self.Mod.LogicalPlanner(op, planning_svc)
        executor = FakeExecutor(command='whoami')
        assert planner._is_invalid_executor(executor) is False

    def test_default_constants(self):
        assert self.Mod.DEFAULT_HALF_LIFE_PENALTY == 4
        assert self.Mod.DEFAULT_HALF_LIFE_GAIN == 2
        assert self.Mod.DEFAULT_GOAL_ACTION_DECAY == 2
        assert self.Mod.DEFAULT_GOAL_WEIGHT == 1
        assert self.Mod.DEFAULT_FACT_SCORE_WEIGHT == 0
        assert self.Mod.DEFAULT_EXHAUSTION_GOAL_COUNT == 1


def test_attack_graph():
    """There are two ways from 's' to the goal 'g', one of them longer. The goal leads back to 's'."""
    graph = TestGuidedPlanner.Mod.AttackGraph()
    for source, target in ('ag', 'bg', 'cb', 'sa', 'sc', 'gs', 'se'):
        graph.add_edge(source, target)
    assert graph.shortest_paths('g') == dict(g=['g'], a=['a', 'g'], b=['b', 'g'], c=['c', 'b', 'g'], s=['s', 'a', 'g'])
    assert graph.shortest_paths('unknown') == {}
    assert graph.ends() == ['e']


class ReachableGoal(FakeGoal):

    def satisfied(self, facts):
        return any(fact.trait == self.target for fact in facts)


class TestGuidedPlannerChooses:
    """The planner with an agent that runs every command and finds every fact that the ability can find."""
    Mod = _load_planner('guided')
    # ability -> the facts that its command needs, and those that it finds
    ABILITIES = dict(prepare=([], []), long_1=([], ['a']), long_2=(['a'], ['b']), long_3=(['b'], ['goal']), short_1=([], ['c']),
                     short_2=(['c'], ['goal']), aside=([], ['d']), use=(['goal'], []), no_command=([], ['goal']))
    CIRCLE = dict(there=(['x'], ['y']), back=(['y'], ['x']))

    async def _run(self, abilities, goals, **params):
        """Returns the abilities in the order in which the planner used them, and what it wrote to the log."""
        made = {name: FakeAbility(ability_id=name, name=name, _executor=FakeExecutor(
            command=None if name == 'no_command' else name, test=' '.join('#{%s}' % fact for fact in needs),
            parsers=[FakeParser([FakeParserConfig(source=fact)]) for fact in finds])) for name, (needs, finds) in abilities.items()}
        operation = FakeOperation(agents=[FakeAgent()], objective=FakeObjective(goals=goals), adversary=FakeAdversary(atomic_ordering=list(made)))

        async def get_links(operation, agent=None):
            known = {fact.trait for fact in operation._facts}
            return [FakeLink(id=name, ability=ability) for name, ability in made.items()
                    if ability._executor.command and set(abilities[name][0]) <= known and name not in [link.id for link in operation._applied]]

        async def finish(links):
            operation._facts = [FakeFact(trait=fact, value='1') for link in operation._applied for fact in abilities[link.id][1]]

        async def locate(kind, match):
            found = made.values() if kind == 'abilities' else operation.agents
            return [each for each in found if kind == 'agents' or each.ability_id in match['ability_id']]

        operation.wait_for_links_completion = finish
        planning_svc = MagicMock(get_links=get_links)
        planning_svc.get_service.return_value.locate = locate
        planner = self.Mod.LogicalPlanner(operation, planning_svc, **params)
        await planner.guided()
        assert planner.next_bucket is None
        return [link.id for link in operation._applied], planning_svc.log

    async def test_shortest_way_to_a_goal(self):
        """What comes before a step and finds nothing is run before it. Nothing is run after the goal."""
        used, _ = await self._run(self.ABILITIES, [ReachableGoal(target='goal')])
        assert used == ['prepare', 'short_1', 'short_2']

    async def test_every_step_without_a_goal(self):
        for goals in ([], [FakeGoal(target='exhaustion')]):
            used, _ = await self._run(self.ABILITIES, goals)
            assert sorted(used) == sorted(set(self.ABILITIES) - {'no_command'})
            assert used.index('use') > used.index('short_2')

    async def test_goal_that_nothing_leads_to(self):
        """It is left out and named in the log. The planner still reaches the other goals."""
        used, log = await self._run(self.ABILITIES, [FakeGoal(target='unknown')])
        assert used == [] and 'unknown' in str(log.warning.call_args)
        used, log = await self._run(self.ABILITIES, [ReachableGoal(target='goal'), FakeGoal(target='unknown')])
        assert used[-1] == 'short_2' and 'unknown' in str(log.warning.call_args) and "'goal'" not in str(log.warning.call_args)
        _, log = await self._run(self.ABILITIES, [ReachableGoal(target='goal')])
        log.warning.assert_not_called()

    @pytest.mark.parametrize('abilities', [{}, dict(alone=([], [])), CIRCLE], ids=['no ability', 'no facts', 'circle'])
    @pytest.mark.parametrize('goals', [[], [FakeGoal(target='x')]], ids=['no goal', 'goal'])
    async def test_nothing_to_choose_from(self, abilities, goals):
        assert (await self._run(abilities, goals))[0] == []

    async def test_debug_writes_the_graph_to_the_log(self):
        _, log = await self._run(dict(find=([], ['a']), use=(['a'], [])), [], debug=True)
        lines = [call.args[0] % call.args[1:] for call in log.debug.call_args_list if len(call.args) == 3]
        assert lines == ['[guided] find..:find leads to a', '[guided] a leads to use..:use']

    async def test_supporting_steps_come_after_the_last_action(self):
        """A step that finds nothing and comes before a chosen step is run with it, but only one later than the last action,
        so a step the planner already passed is not run again."""
        abilities = dict(early=([], []), seed=([], ['fact']), between=([], []), chosen=(['fact'], []))
        made = {name: FakeAbility(ability_id=name, name=name, _executor=FakeExecutor(
            command=name, parsers=[FakeParser([FakeParserConfig(source=fact)]) for fact in finds]))
            for name, (needs, finds) in abilities.items()}
        order = list(made)
        operation = FakeOperation(agents=[FakeAgent()], objective=FakeObjective(goals=[]), adversary=FakeAdversary(atomic_ordering=order))

        async def get_links(operation, agent=None):
            return [FakeLink(id=name, ability=ability) for name, ability in made.items()]

        async def locate(kind, match):
            return operation.agents if kind == 'agents' else [made[ability_id] for ability_id in match['ability_id']]

        planning_svc = MagicMock(get_links=get_links)
        planning_svc.get_service.return_value.locate = locate
        planner = self.Mod.LogicalPlanner(operation, planning_svc)
        planner.last_action = made['seed']
        supporting = await planner._get_supporting_links(FakeLink(id='chosen', ability=made['chosen']), order)
        assert [link.id for link in supporting] == ['between']  # 'early' comes before the last action, so it is not run again
