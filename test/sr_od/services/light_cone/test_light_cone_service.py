"""LightConeService 的单测。名单读取走仓库名单文件；晋阶查询经假取数回调吃
test/fixtures/wiki/ 里的 BWIKI 光锥页样本，不发真实网络请求（假取数回调在
test/harness/fake_wiki_fetch.py，按地址回样本；造故障的用例自注入只返回坏数据
或只抛异常的取数函数）。

锁的判据：光锥名单快照完整性（恰 171 把、名称唯一、星级取值、特效全文齐备）；id 契约
（非空 id 小写字母数字且唯一，空 id 仅限国际服词条未同步白名单）；基准与查询助手（名查
命中、miss None、命途 id 合法、图标锚点件在盘）；晋阶按需取数（名单里没有的光锥不取数
返回 None；BWIKI 页面不存在、页面里没有晋阶材料表都返回 None 并告警）；没传取数客户端
时报错；数据文件缺失或损坏时报错，不给空数据。惊魂夜晋阶的段值锁在后端查询装配的测试
（test_data_lookup.py），这里不重复。
"""

import logging
import os
import re
from pathlib import Path

import pytest
from test.harness.fake_wiki_fetch import make_fake_wiki_fetch

from one_dragon.utils import os_utils
from sr_od.services.light_cone.light_cone_service import LightConeService
from sr_od.services.wiki_client import WikiClient, WikiPageNotFoundError

_SERVICE = LightConeService()

#: 国际服词条未建页、暂无官方英文名的光锥（id 留空待同步）。
PENDING_INTL_SYNC = {'放个短假', '向着地平线的终点', '当第一声「阿哈」响起'}


def test_light_cones_snapshot_completeness() -> None:
    """快照完整性：恰 171 把；名称唯一；rarity ∈ {3,4,5}。"""
    light_cones = _SERVICE.light_cones
    assert len(light_cones) == 171
    names = [c.name for c in light_cones]
    assert len(set(names)) == 171
    assert all(c.rarity in (3, 4, 5) for c in light_cones)
    assert all(c.skill for c in light_cones)  # 特效全文固化齐备（用户裁定进 py）


def test_light_cone_id_contract() -> None:
    """id 契约：非空 id 小写字母数字且唯一；空 id 仅限未同步白名单。"""
    non_empty = [c.id for c in _SERVICE.light_cones if c.id]
    assert len(non_empty) == len(set(non_empty))
    assert all(re.fullmatch(r'[a-z0-9]+', cid) for cid in non_empty)
    empty = {c.name for c in _SERVICE.light_cones if not c.id}
    assert empty == PENDING_INTL_SYNC


def test_anchor_cones_and_helpers() -> None:
    """基准与查询助手：名查命中；miss None 不抛异常；path_id ∈ 九命途 id 集；
    图标模板规范库锚点件在盘（id 键）。"""
    by_name = _SERVICE.resolve_light_cone('银河铁道之夜')
    assert by_name is not None
    assert by_name.rarity == 5
    assert by_name.path_id == 'erudition'
    assert '流星群' in by_name.skill  # 特效基准（skill 名 + 文本透传）

    night = _SERVICE.resolve_light_cone('于夜色中')
    assert night is not None
    assert night.id == 'inthenight'  # id 基准（官方英文名归一化）
    assert _SERVICE.resolve_light_cone('不存在的光锥') is None

    valid_paths = {'destruction', 'preservation', 'hunt', 'abundance', 'nihility',
                   'erudition', 'harmony', 'remembrance', 'elation'}
    assert all(c.path_id in valid_paths for c in _SERVICE.light_cones)
    # 锚点件模板在盘(id 键规范库;空 id 白名单锥无模板,回填 id 后补录)
    night_tpl = os.path.join(os_utils.get_work_dir(), 'assets', 'template', 'light_cone_icon', night.id, 'raw.webp')
    assert os.path.isfile(night_tpl), f'锚点模板缺失: {night_tpl}'


def test_ascension_unknown_cone_returns_none_without_fetch(tmp_path: Path) -> None:
    """名单里没有的光锥返回 None，并且一次取数都不发。"""
    fetch, calls = make_fake_wiki_fetch()
    service = LightConeService(wiki_client=WikiClient(fetch=fetch, cache_dir=tmp_path))
    assert service.get_ascension('不存在的光锥') is None
    assert calls == []


def test_ascension_missing_page_or_table_returns_none(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """BWIKI 上没有这一页（页面地址回 404）、或页面里没有晋阶材料表，都返回 None
    并打一条告警，不报错。"""

    def missing_page(url: str, kind: str) -> tuple[object, bytes]:
        raise WikiPageNotFoundError('HTTP 404')

    with caplog.at_level(logging.WARNING, logger='OneDragon'):
        service = LightConeService(
            wiki_client=WikiClient(fetch=missing_page, cache_dir=tmp_path / 'missing_page'))
        assert service.get_ascension('惊魂夜') is None
    assert any('BWIKI 上没有' in record.message for record in caplog.records)

    tableless_html = (
        '<html><body><table><tr><th>20级</th></tr>'
        '<tr><td><div>没有材料标记的表</div></td></tr></table></body></html>'
    )

    def tableless_page(url: str, kind: str) -> tuple[object, bytes]:
        return tableless_html, tableless_html.encode('utf-8')

    caplog.clear()
    with caplog.at_level(logging.WARNING, logger='OneDragon'):
        service = LightConeService(
            wiki_client=WikiClient(fetch=tableless_page, cache_dir=tmp_path / 'tableless'))
        assert service.get_ascension('惊魂夜') is None
    assert any('里找不到晋阶材料表' in record.message for record in caplog.records)


def test_ascension_without_client_raises() -> None:
    """没传取数客户端时查晋阶抛 ValueError（名单与模板照常能用，不受影响）。"""
    with pytest.raises(ValueError, match='查养成详情需要取数客户端'):
        LightConeService().get_ascension('惊魂夜')


def test_data_file_missing_or_broken_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """数据文件缺失或损坏时报错，不给空数据。文件缺失时读取不建任何目录。"""
    monkeypatch.setattr(os_utils, 'get_work_dir', lambda: str(tmp_path))
    with pytest.raises(FileNotFoundError):
        _ = LightConeService().light_cones
    assert list(tmp_path.iterdir()) == []

    broken_dir = tmp_path / 'light_cone'
    broken_dir.mkdir()
    (broken_dir / 'light_cones.json').write_text('{"id": ', encoding='utf-8')
    with pytest.raises(ValueError, match='light_cones.json'):
        _ = LightConeService(data_dir=tmp_path).light_cones
