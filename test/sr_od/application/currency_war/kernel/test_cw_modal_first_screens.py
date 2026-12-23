"""CW_MODAL_FIRST_SCREENS 模态优先集一致性测试(文件镜像 src cw_dispatch_tables.py)。

锁的设计约定(静态表一致性归测试不进 import 期,sr-od-test/README「禁止清单」):
- 模态集非空、⊆ 分发清单、含全部「已建档且在分发清单」的 decision overlay
  (派生口径 = ``derive_decision()`` ∩ 分发清单,常量 = 派生值防手改绕过);
- 快照回归(设计对抗定的实证要求):现役 decision 屏 × 测试仓 CW 兄弟帧集,模态优先
  三段判定结果 = 单趟全清单结果,零翻转——「decision 全为全屏顶层弹窗、
  先判模态对现役零行为变化」的实证背书;任何翻转 = 该条目出模态集并回设计。
"""
from __future__ import annotations

import os
from pathlib import Path

from test.conftest import SrTestContext

from one_dragon.base.screen import screen_utils
from sr_od.application.currency_war.kernel.cw_dispatch_tables import (
    CW_DISPATCH_SCREENS,
    CW_MODAL_FIRST_SCREENS,
)
from sr_od.application.currency_war.kernel.cw_overlay_registry import (
    OVERLAY_REGISTRY,
    SEMANTIC_DECISION,
)


def test_constant_equals_derived_and_wellformed() -> None:
    """常量 = 派生值;非空、⊆ 分发清单、含本画面与梦境交织共舞;全表唯一性。"""
    expect = frozenset(spec.screen_name for spec in OVERLAY_REGISTRY
                       if spec.semantic == SEMANTIC_DECISION
                       and spec.screen_name in CW_DISPATCH_SCREENS)
    assert CW_MODAL_FIRST_SCREENS == expect, '模态集应 = derive_decision() ∩ 分发清单'
    assert CW_MODAL_FIRST_SCREENS, '模态集不应为空(decision 分发屏存在)'
    assert CW_MODAL_FIRST_SCREENS <= set(CW_DISPATCH_SCREENS)
    assert '货币战争-备战-机心巧匠改装' in CW_MODAL_FIRST_SCREENS
    assert '货币战争-备战-梦境交织共舞' in CW_MODAL_FIRST_SCREENS


def _cw_fixture_frames() -> list[tuple[str, str, Path]]:
    """测试仓 ``screens/`` 下货币战争域的归档帧(CW 兄弟帧集)。

    只有模态屏命中的帧才可能翻转:模态屏目录下的帧全取,其余目录每个画面取第一张
    (和识别标志测试用的是同一批帧,整图文字识别的结果两边共用)。
    全量设 SR_TEST_CW_MODAL_FULL=1。
    """
    root = Path(__file__).resolve().parents[5] / 'screens'
    out: list[tuple[str, str, Path]] = []
    current_dir: Path | None = None
    index_in_dir = 0
    for p in sorted(root.glob('货币战争-*/*.webp')):
        if p.parent != current_dir:
            current_dir = p.parent
            index_in_dir = 0
        take = (bool(os.environ.get('SR_TEST_CW_MODAL_FULL'))
                or p.parent.name in CW_MODAL_FIRST_SCREENS or index_in_dir == 0)
        index_in_dir += 1
        if take:
            out.append((p.parent.name, p.stem, p))
    return out


def test_modal_first_snapshot_no_flip(test_context: SrTestContext) -> None:
    """快照回归:CW 兄弟帧集上,现役 decision 条目先判不翻转任何帧。

    翻转 = 模态趟命中了非本帧单趟胜者的屏(修法把一个本该底屏胜出的帧改派给
    模态屏)→ 响亮暴露,该条目应出模态集并回设计。本画面(机心巧匠改装)自己
    的商店展开帧是本修法的标靶(单趟被开商店抢判是正在修的洞),从零翻转断言
    排除;梦境交织共舞归档帧全为商店收起态,应零翻转(同类洞的离线背书)。

    只有模态屏命中的帧才可能翻转,所以单趟全清单只对这些帧跑,结果与逐帧都跑等价。
    """
    modal_names = tuple(sorted(CW_MODAL_FIRST_SCREENS))
    flips: list[str] = []
    checked = 0
    modal_frames = 0
    for screen, state, path in _cw_fixture_frames():
        if screen == '货币战争-备战-机心巧匠改装':
            continue   # 本画面商店展开帧 = 修法标靶,不属「现役零翻转」断言面
        try:
            test_context.screen_loader.get_screen(screen)
        except Exception:
            continue   # 孤儿 fixture(id_mark 批已记,不在此重复)
        img = test_context.load_screen(screen, state)
        modal_hit = screen_utils.get_match_screen_name(
            test_context, img, screen_name_list=modal_names, crop_first=False)
        checked += 1
        if modal_hit is None:
            continue
        modal_frames += 1
        full_hit = screen_utils.get_match_screen_name(
            test_context, img, screen_name_list=list(CW_DISPATCH_SCREENS),
            crop_first=False)
        if modal_hit != full_hit:
            flips.append(f'{screen}/{state}: modal={modal_hit} full={full_hit}')
    assert checked > 50, f'快照回归帧数异常少: {checked}'
    assert modal_frames > 0, '归档帧里没有模态屏命中的帧,零翻转断言空转'
    assert not flips, f'模态优先翻转了 {len(flips)} 帧(该条目应出模态集并回设计): {flips[:8]}'

