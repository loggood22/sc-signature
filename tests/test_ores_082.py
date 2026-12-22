"""Channel provenance and combined ORES filters against both complete datasets."""
import hashlib
import json
from pathlib import Path
import pytest
from sc_signature import blueprints as bp
from tools.update_scmdb import PINNED_COMMIT
ROOT = Path(__file__).resolve().parents[1] / 'shared/scmdb'

@pytest.fixture(params=['live', 'ptu'])
def index(request):
    return bp.load_index(ROOT / request.param / 'blueprints.json')

def test_channel_provenance_and_package_budget():
    total = 0
    # 19.12.2026: Star Citizen LIVE is 5.0; until the mirror has a LIVE 5.0 set the LIVE folder carries the nearest
    # set (PTU 5.0.0) and says so in dataChannel; the folder identity stays "live". Since mirror 6b826f3 (LIVE 5.0.0)
    # the mirror has no ptu set: the PTU folder carries the live set, dataChannel "live".
    for channel, version in [('live', '5.0.'), ('ptu', '5.0.')]:
        folder = ROOT / channel
        manifest = json.loads((folder / 'manifest.json').read_text())
        assert manifest['channel'] == channel and manifest['gameVersion'].startswith(version)
        assert manifest.get('dataChannel') in (None, 'ptu', 'live')
        assert manifest['mirrorCommit'] == PINNED_COMMIT
        assert 'permission' in (folder / 'SOURCE.md').read_text().lower()
        for name, meta in manifest['files'].items():
            raw = (folder / name).read_bytes()
            assert hashlib.sha256(raw).hexdigest() == meta['sha256']
            total += len(raw)
        assert (folder / 'blueprints.json').stat().st_size < 5_000_000
    # 0.9.1 adds contracts.json (~1 MB per channel, mission rewards and blueprints): budget 10 -> 12 MB.
    assert total < 12_000_000  # Both complete channels, no pruning.
    assert bp.data_channel(None) == bp.data_channel('LIVE') == 'live'
    assert bp.data_channel('PTU') == bp.data_channel('EPTU') == 'ptu'

def test_filters_and_detail_use_the_same_rocks(index):
    f = bp.OreFilters(system='Stanton', location_type='moon', method='ship', rarity='rare', chance=1, content=1, refinery=True)
    pages, ores = bp.filtered_pages(index, filters=f), bp.filtered_ores(index, filters=f)
    assert pages and ores
    for page in pages:
        assert page['system'] == 'Stanton' and page['locationType'] == 'moon' and page['refineries']
        for o in page['ores']:
            assert o['rarity'] == 'rare'
            assert all(r['method'] == 'ship' and r['share'] >= 1 and r['min'] >= 1 for r in o['rocks'])
    for o in ores:
        assert {p['locationId'] for p in o['places']} == {p['id'] for p in pages if any(row['name'] == o['name'] for row in p['ores'])}
    assert bp.filtered_ores(index, filters=bp.OreFilters(system='missing')) == []
    assert bp.filtered_pages(index, filters=bp.OreFilters(chance=100, content=100)) == []
    assert bp.filtered_ores(index, 'Stanton', f) == ores
    assert bp.filtered_ores(index, 'Pyro', f) == []

def test_thresholds_must_match_one_rock():
    f = bp.OreFilters(chance=50, content=50)
    assert f.rocks({'rocks':[{'method':'ship', 'share':90, 'min':1}, {'method':'ship','share':1,'min':90}]}) == []

def test_sorts_quality_and_rare_groups(index):
    for sort in ('name', 'chance', 'content', 'rarity', 'places'):
        f = bp.OreFilters(sort=sort)
        ores = bp.filtered_ores(index, filters=f)
        ranks = [bp._rank(o['name'], o['_rocks'], o.get('rarity'), len(o['places']), sort) for o in ores]
        assert ranks == sorted(ranks)
        assert bp.filtered_pages(index, filters=f)
    assert any(o.get('qualityBands') for o in index['ores'].values())
    assert any(r.get('rareGroup') for p in index['locationPages'] for o in p['ores'] for r in o['rocks'])
    assert {o['name'] for o in bp.filtered_ores(index)} == set(index['ores'])
