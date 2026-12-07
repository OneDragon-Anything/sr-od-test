"""材料数据的单测。

锁的内容（assets/game_data/material/dungeon_drops.json）：
- 副本产出表的反查语义不变即应绿(不锁具体材料数值,版本更新不误红)；
- 数据文件缺失或损坏时报错，不给空数据。
"""
from pathlib import Path

import pytest

from one_dragon.utils import os_utils
from sr_od.services.material.material_service import MaterialService

_SERVICE = MaterialService()


def test_find_known_material_returns_dungeon() -> None:
    """登记过的材料反查出非空副本列表,且列表元素都来自产出表键集。"""
    any_material = next(iter(_SERVICE.dungeon_drops))  # 表内任意键对应的首个材料
    some_material = next(iter(_SERVICE.dungeon_drops[any_material]))
    dungeons = _SERVICE.find_dungeon_by_material(some_material)

    assert dungeons, '表内材料反查结果不应为空'
    assert all(d in _SERVICE.dungeon_drops for d in dungeons)


def test_find_unregistered_material_returns_empty() -> None:
    """表外材料返回空列表(调用方据此走非副本途径/实机读数兜底)。"""
    assert _SERVICE.find_dungeon_by_material('不存在的材料') == []


def test_data_file_missing_or_broken_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """数据文件缺失或损坏时报错，不给空数据。文件缺失时读取不建任何目录。"""
    monkeypatch.setattr(os_utils, 'get_work_dir', lambda: str(tmp_path))
    with pytest.raises(FileNotFoundError):
        _ = MaterialService().missions
    assert list(tmp_path.iterdir()) == []

    broken_dir = tmp_path / 'material'
    broken_dir.mkdir()
    (broken_dir / 'dungeon_drops.json').write_text('{"drops": ', encoding='utf-8')
    with pytest.raises(ValueError, match='dungeon_drops.json'):
        _ = MaterialService(data_dir=tmp_path).missions
