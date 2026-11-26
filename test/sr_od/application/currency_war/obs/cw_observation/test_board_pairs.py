"""备战面板阵营徽标计数判定(``_board_pairs`` / ``read_board``)测试。

锁的约定(契约正文 = ``cw_observation._board_pairs`` docstring;常量 = ``_BOARD_BADGE_X_MIN``
与 ``_BOARD_ROW_DY`` 的定义注释):

- 阵营图标被 OCR 读成的数字记号(框左缘落在图标列)不得被当徽标计数——左缘下界取 68;
- 名称行旁有这种记号的行不走徽标小格放大重读(裁格与图标右半重叠,重读会把图标读成数字);
- 行旁没有这种记号的行照常走放大重读——跳过条件没有写宽到把第四级整个关掉;
- 真徽标(左缘 ≥ 下界)与图标列两位数记号所在的行都不被误拒。

整表期望值来源 = 夹具帧看图核真值;夹具按画面归档在 ``screens/<画面名>/``(文件名即子态名;
徽标判定在备战及其「开商店」「茶歇预告」态画面上同形,三张夹具分属这两态)。
"""
from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from one_dragon.base.matcher.ocr.ocr_match_result import OcrMatchResult
from sr_od.application.currency_war.obs.cw_observation import (
    _is_board_icon_token,
    read_board,
)

if TYPE_CHECKING:
    from test.conftest import SrTestContext

#: 本文件消费的六张夹具:(画面名 = 夹具目录名, 子态名 = 文件名去后缀)。
#: 羁绊面板读区与徽标列在备战 / 开商店 / 茶歇预告三态画面上位置相同,夹具按帧的真实画面归档。
_FIXTURES: dict[str, str] = {
    '徽标误读-云上五骁读9': '货币战争-备战',
    '徽标真值-三位2': '货币战争-备战',
    '第四级-无图标记号行读2': '货币战争-备战',
    '徽标误读-少女乐队读8': '货币战争-备战-茶歇预告',
    '徽标误读-遮挡态云上五骁读9': '货币战争-备战-开商店',
    '徽标下界-仙舟舰队2': '货币战争-备战-开商店',
}


def test_fixtures_archived(test_context: SrTestContext) -> None:
    """六张夹具已随测试进仓。夹具测试缺帧按惯例 skip,本条是「缺了要给明确的红」的那道锁——
    否则夹具没归档时其余用例全部静默跳过,整文件假绿。不跑 OCR。"""
    missing = [f'screens/{_FIXTURES[s]}/{s}.webp' for s in _FIXTURES
               if not test_context.has_screen(_FIXTURES[s], s)]
    assert missing == [], f'夹具缺失:{missing}'


def _load(test_context: SrTestContext, state: str):
    """夹具缺失 → skip;否则读图(整帧全图 OCR 各用例只跑这一次,结果给该用例的全部断言)。"""
    screen = _FIXTURES[state]
    if not test_context.has_screen(screen, state):
        pytest.skip(f'存档截图缺失:screens/{screen}/{state}.webp')
    return test_context.load_screen(screen, state)


@pytest.mark.parametrize(('state', 'expected'), [
    # 阵营图标读成一位数、落在徽标位:图标列记号被拒,同行 X/Y 记号给出真值
    ('徽标误读-云上五骁读9',
     {'幻月游戏': 1, '千星商会': 1, '云上五骁': 1, '击破': 1, '梦境交织': 1, '召唤': 1, '守护': 1}),
    # 图标记号左缘恰 66:锁下界取 68 而不是 66
    ('徽标误读-少女乐队读8',
     {'开拓银轨': 2, '群攻': 2, '星间旅人': 1, '少女乐队': 1, '幻月游戏': 1, '连击': 1, '追击': 1}),
])
def test_icon_digit_not_counted_as_badge(test_context: SrTestContext,
                                         state: str, expected: dict[str, int]) -> None:
    """图标列数字记号不得被当徽标计数(整表 = 看图真值)。缺帧 skip。"""
    assert read_board(test_context, _load(test_context, state)) == expected


@pytest.mark.parametrize(('state', 'expected'), [
    # 图标列两位数纯数字记号(读成 00)所在的行:三位真徽标读 2、该行读 1(位数不是判据)
    ('徽标真值-三位2',
     {'连击': 2, '千星商会': 2, '召唤': 2, '小小巨人': 2, '幻月游戏': 1, '奇兽花园': 1, '云上五骁': 1}),
    # 遮挡态图标横跨图标列与徽标列、该行无 X/Y:第四级对该行跳过,落恒 1(不跳过会把图标读成 2)
    ('徽标误读-遮挡态云上五骁读9', None),
    # 真徽标左缘 70 的整表回归(下界不得误拒真徽标)
    ('徽标下界-仙舟舰队2',
     {'连击': 2, '仙舟舰队': 2, '群攻': 2, '星间旅人': 2, '幻月游戏': 1, '奇兽花园': 1, '持续伤害': 1}),
    # 仙舟舰队、幻月游戏两行的 2 只来自第四级(行旁无图标列数字记号):第四级照常触发;
    # 同帧少女乐队行是图标被拒后按 X/Y 读 2
    ('第四级-无图标记号行读2',
     {'仙舟舰队': 2, '开拓银轨': 2, '幻月游戏': 2, '追击': 2, '少女乐队': 2, '连击': 1, '持续伤害': 1}),
])
def test_badge_lower_bound_and_level4_skip(test_context: SrTestContext,
                                           state: str, expected: dict[str, int] | None) -> None:
    """下界不误伤真徽标、第四级跳过生效且没有写宽(整表 = 看图真值;遮挡态帧只锁出错行,
    其余行不在判据内)。缺帧 skip。"""
    board = read_board(test_context, _load(test_context, state))
    if expected is None:
        assert board['云上五骁'] == 1
    else:
        assert board == expected


def _token(text: str, x: float) -> OcrMatchResult:
    """合成一枚记号(单字宽高;y 任意——谓词只读文本与左缘)。"""
    return OcrMatchResult(c=1.0, x=x, y=0, w=13, h=16, data=text)


@pytest.mark.parametrize(('text', 'x', 'is_icon'), [
    ('2', 65, True),     # 图标列
    ('2', 66, True),     # 全样本图标列记号左缘的右端
    ('2', 67, True),     # 下界带内(真徽标落在这里 = 双重失效,仍按图标拒并由日志可查)
    ('2', 68, False),    # 下界
    ('2', 70, False),    # 全样本真徽标左缘的左端
    ('12', 66, True),    # 两位数图标列记号同样判图标——位数不是判据,左缘才是
    ('12', 74, False),
])
def test_is_board_icon_token_by_left_edge(text: str, x: float, is_icon: bool) -> None:
    """「图标列数字记号」谓词只看左缘与纯数字,不看位数(不经 OCR)。

    夹具帧从外部只能观察整表:真徽标那一行往往同时有 X/Y 记号或落在放大重读的裁格里,
    把下界调到 71…103 整表照样等于基线——徽标侧的下界只能靠直接测谓词锁住。"""
    assert _is_board_icon_token(_token(text, x)) is is_icon
