"""光锥数据的单测。

锁的内容（assets/game_data/light_cone 下两份数据文件的契约；基准值与官方 wiki 快照一致，
不读本机易失快照件）：

- 快照完整性：光锥列表恰 171 把、名称唯一、rarity ∈ {3,4,5}、
  skill 特效全文齐备；
- id 契约：非空 id 为小写字母数字且唯一；空 id 仅限国际服词条未同步的
  白名单（补齐后同步收紧白名单）；
- 基准：银河铁道之夜（5 星 智识）/ 于夜色中（5 星）；
- 查询助手：名查命中与 miss 返回 None；
- 图标模板规范库锚点件在盘（id 键,light_cone_icon/<id>/raw.webp）；
- 数据文件缺失或损坏时报错，不给空数据。
"""

import os
import re
from pathlib import Path

import pytest

from one_dragon.utils import os_utils
from sr_od.services.light_cone.light_cone_service import LightConeService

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
