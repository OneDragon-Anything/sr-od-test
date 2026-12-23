"""备战席认人(``cw_identity_obs.identify_bench_row``)回归,文件镜像 src 同名文件。

锁的设计约定:物品模板那一条路(精确档)认出的备战席槽位不做放大重比——那一格的身份由物品模板定,
放大重比对它没有收益。全库路径与三层漏斗路径(上帧结果 / 本局已见 / 全库兜底)行为一致。

样本(入画奇航赛季实机帧,真值逐格看图人工核对):
- ``bench_blade_slot6``:刃在备战栏-6。刃的原尺寸内点不够,只有放大重比后才认得出——
  把刃那一格当成物品后认不认得出,直接说明这一格有没有做放大重比;
- ``后排8槽-饮月腾荒``:刃在备战栏-5(原尺寸就认得出),备战栏-6 是乱破。缺帧 / 缺模板 → skip。
"""
from __future__ import annotations

import copy
import types
from functools import cache
from pathlib import Path

import pytest
from cv2.typing import MatLike
from test.conftest import SrTestContext

import sr_od.application.currency_war.obs.cw_identity_obs as identity_mod
from sr_od.application.currency_war.obs.currency_war_char_id import (
    load_avatar_templates,
)

_SCREEN = '货币战争-备战'
_BLADE_FRAME = 'bench_blade_slot6'
_SLOT = 6

#: (读之前先让漏斗记熟哪一帧, 记熟后 6 号格上一遍认出的是谁)。带会话的三条分别让「全库兜底」「上帧结果」
#: 「本局已见」三层里各有一层拿着刃的模板——哪一层漏了「物品格不做第二遍」,刃就在那一层被认出来。
_PATHS = [
    (None, None),
    ('', None),
    (_BLADE_FRAME, '刃'),
    ('后排8槽-饮月腾荒', '乱破'),
]


def _templates_dir() -> Path:
    from one_dragon.utils.file_utils import get_project_root
    return get_project_root() / 'assets' / 'template' / 'cw_character_avatar'


@pytest.fixture(scope='module')
def avatar_templates() -> dict:
    """全库 SIFT 模板(贵加载,本模块只算一次)。"""
    return load_avatar_templates(_templates_dir())


@cache
def _load_frame(test_context: SrTestContext, name: str) -> MatLike:
    if not test_context.has_screen(_SCREEN, name):
        pytest.skip(f'存档截图缺失:screens/{_SCREEN}/{name}.webp')
    return test_context.load_screen(_SCREEN, name)


def _read_slot(test_context: SrTestContext, templates: dict, session, frame: MatLike) -> str | None:
    """读这一帧的备战席,返回 6 号格认出的角色(认不出 → None)。"""
    hits = identity_mod.identify_bench_row(test_context, frame, templates, session=session)
    return next((u.char_id for s, u in hits if s == _SLOT), None)


# 用例名用英文:慢速集名单按用例名尾串匹配,中文用例名在 pytest 里是转义存储的,写不进名单。
@pytest.mark.skipif(not any(_templates_dir().glob('*/raw.png')), reason='角色立绘模板库未归档')
@pytest.mark.parametrize(('warm', 'warm_slot'), _PATHS,
                         ids=['full-library', 'funnel-full', 'funnel-last', 'funnel-seen'])
def test_slot_seen_as_item_skips_upscale(
    test_context: SrTestContext, avatar_templates: dict, monkeypatch: pytest.MonkeyPatch,
    warm: str | None, warm_slot: str | None,
) -> None:
    """物品那一条路认出的备战席格不做放大重比:物品识别没认出东西时刃那一格认得出;
    把刃那一格当成物品后,同一格就认不出了。"""
    frame = _load_frame(test_context, _BLADE_FRAME)

    def warmed() -> types.SimpleNamespace | None:
        session = None if warm is None else types.SimpleNamespace()
        if warm:
            assert _read_slot(test_context, avatar_templates, session,
                              _load_frame(test_context, warm)) == warm_slot
        return session

    # 读一遍会改写漏斗状态;两次读各用热身结果的一份副本,起点才是同一个。
    session = warmed()
    assert _read_slot(test_context, avatar_templates, copy.deepcopy(session), frame) == '刃'

    with monkeypatch.context() as patched:
        patched.setattr(identity_mod, '_precise_item_slots', lambda screen, slots: {_SLOT})
        assert _read_slot(test_context, avatar_templates, copy.deepcopy(session), frame) is None
