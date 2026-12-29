"""The player's shop weights typed in the Mirror task (asked for on 2026-12-10)."""
import json
from pathlib import Path
from types import SimpleNamespace

from maalimbus.shop import shop_weights

ROOT = Path(__file__).resolve().parents[1]
CATALOG = SimpleNamespace(entries={'Prestige Card': {}, 'Golden Urn': {}, 'Voracious Hammer': {}})


def test_pairs_are_read_with_either_separator_and_any_case():
    weights, problems = shop_weights.parse('prestige card=100；Golden Urn ＝ 90\nVoracious Hammer:0', CATALOG)
    assert weights == {'Prestige Card': 100, 'Golden Urn': 90, 'Voracious Hammer': 0}
    assert problems == []


def test_what_cannot_be_used_is_named_and_the_rest_still_applies():
    weights, problems = shop_weights.parse('Golden Urn=90; Nope=5; Prestige Card=101; Golden Urn=1; hello', CATALOG)
    assert weights == {'Golden Urn': 90}
    assert [p['reason'] for p in problems] == ['not_a_catalog_gift', 'weight_outside_0_100',
                                               'named_twice', 'not_name_equals_weight']
    line = shop_weights.summary(weights, problems)
    assert 'Golden Urn=90' in line and '礼物名不在目录里' in line


def test_the_players_weight_replaces_the_packaged_one_and_zero_takes_it_away(tmp_path):
    shop_weights.save(tmp_path, 'Prestige Card=0; Golden Urn=95')
    players, problems = shop_weights.load(tmp_path, CATALOG)
    merged = shop_weights.overlay({'Prestige Card': 100, 'Voracious Hammer': 85}, players)
    assert merged == {'Prestige Card': 0, 'Voracious Hammer': 85, 'Golden Urn': 95} and problems == []
    assert shop_weights.load(tmp_path / 'absent', CATALOG) == ({}, [])


def test_the_real_catalog_knows_the_packaged_priority_names():
    from maalimbus.gifts.gift_vision import GiftCatalog
    catalog = GiftCatalog(ROOT / 'assets/resource/base')
    packaged = json.loads((ROOT / 'assets/resource/base/shop-priorities.json').read_text(encoding='utf-8'))
    text = '; '.join('%s=%d' % (row['name'], row['weight']) for row in packaged['priorities'])
    weights, problems = shop_weights.parse(text, catalog)
    assert problems == [] and len(weights) == len(packaged['priorities'])


def test_the_mirror_task_offers_the_box_and_its_node_exists():
    interface = json.loads((ROOT / 'assets/interface.json').read_text(encoding='utf-8'))
    mirror = next(t for t in interface['task'] if t.get('entry') == 'MirrorTask')
    assert 'mirror_shop_weights' in mirror['option']
    option = interface['option']['mirror_shop_weights']
    assert option['pipeline_override'] == {'MirrorShopWeights': {'attach': {'weights': '{weights}'}}}
    pipeline = json.loads((ROOT / 'assets/resource/base/pipeline/mirror.json').read_text(encoding='utf-8'))
    assert pipeline['MirrorShopWeights']['attach'] == {'weights': ''}
    for language in ('zh_cn', 'en_us', 'ja_jp'):
        labels = json.loads((ROOT / 'assets/i18n' / (language + '.json')).read_text(encoding='utf-8'))
        assert labels['mirror_shop_weights'] and labels['mirror_shop_weights_description']


def test_the_shop_reads_the_players_weights_over_the_packaged_ones():
    source = (ROOT / 'src/maalimbus/mirror/runner.py').read_text(encoding='utf-8')
    load = source.index("explicit_priorities=load_shop_priorities(")
    assert load < source.index('shop_weights.overlay(explicit_priorities,players)', load) < source.index(
        'names=shop_wanted(profile,catalog,explicit_priorities', load)
    agent = (ROOT / 'agent/recognition.py').read_text(encoding='utf-8')
    assert 'self.save_shop_weights(context, directory)' in agent


def test_on_the_floor_5_shop_economic_gifts_lose_their_priority():
    from maalimbus.shop.shop_settings import final_floor_shop
    active = dict(id='run', phase='entered', floors=[1, 2, 3, 4])
    assert final_floor_shop(active=active, scope='run', observed_floor=5)
    assert final_floor_shop(active=active, scope='run', observed_floor=None)
    assert not final_floor_shop(active=dict(active, floors=[1, 2, 3]), scope='run', observed_floor=4)
    assert not final_floor_shop(active=active, scope='other', observed_floor=5)
    merged = {'Prestige Card': 100, 'Golden Urn': 90, 'Some Team Gift': 40}
    assert shop_weights.demote_economy(merged, {'Prestige Card', 'Golden Urn'}) == {
        'Prestige Card': 0, 'Golden Urn': 0, 'Some Team Gift': 40}


def test_the_floor_5_demotion_puts_the_team_system_first():
    from maalimbus.gifts.gift_plan import shop_wanted
    catalog = SimpleNamespace(entries={'Prestige Card': dict(keywords=[]), 'Burn Gift': dict(keywords=['Burn'])})
    team = SimpleNamespace(allow=(), block=(), keywords=('Burn',))
    before = shop_wanted(team, catalog, {'Prestige Card': 100})
    after = shop_wanted(team, catalog, shop_weights.demote_economy({'Prestige Card': 100}, {'Prestige Card'}))
    assert before == ['Prestige Card', 'Burn Gift'] and after == ['Burn Gift']


def test_the_runner_demotes_only_on_the_final_floor_and_says_so_once_per_change():
    source = (ROOT / 'src/maalimbus/mirror/runner.py').read_text(encoding='utf-8')
    at = source.index('final=self._final_floor_shop(state)')
    assert source.index("weight=_gift_score_policy()['economy_final_floor'])", at) \
        < source.index('names=shop_wanted(profile,catalog,explicit_priorities', at)
    assert "if said!=getattr(self,'_shop_weights_said',None):" in source
