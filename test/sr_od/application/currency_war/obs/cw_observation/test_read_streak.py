"""备战连胜/连败数 ``read_streak`` 测试。

锁的设计约定(契约正文 = ``cw_observation.read_streak`` 的说明文字):
- 两级管线:第一级 ``_ocr_upscaled``(3 倍放大)取不到整数 → 第二级 ``_ocr_upscaled_binarized``
  (3 倍放大 + OTSU 二值化)重试;两级互不可替——3 倍放大读不到「6」「8」「9」的实机帧
  (二值化读得到),二值化读不到「1」(放大读成「01」);
- 第一级取到整数就不跑第二级:二值化对彩色小字有信息损失,不可作第一级;
- 值域门 0..20(magnitude,符号待核)在两级读完以后过一次;第一级读到的整数越界时
  不跑第二级,直接给空值;
- 读不到(两级都取不到整数,或取到的整数越界)→ None,不冒认;0 是真值,不是没读到。

真帧回归 5 张在文件末尾;两级管线的先后与值域门用桩用例锁(识别函数打桩,画面档区域取真的)。
"""
from __future__ import annotations

import types
from pathlib import Path

import numpy as np
import pytest
from test.conftest import SrTestContext

from one_dragon.utils import cv2_utils
from sr_od.application.currency_war.obs import cw_observation as mod
from sr_od.application.currency_war.obs.cw_observation import read_streak

#: 逻辑测试用的假画面(空白 1080p):识别函数打了桩,画面只走 ``_area_rect`` 取真的画面档区域。
_BLANK: np.ndarray = np.zeros((1080, 1920, 3), dtype=np.uint8)
#: 样本裁片的范围 = 画面档区域「文本-连胜数」。
_SAMPLE_RECT: tuple[int, int, int, int] = (1502, 825, 1544, 926)


def _paste(sample: np.ndarray) -> np.ndarray:
    """把样本裁片贴到一张空白的 1080p 画布的原位置上。"""
    x1, y1, x2, y2 = _SAMPLE_RECT
    canvas: np.ndarray = np.zeros((1080, 1920, 3), dtype=np.uint8)
    canvas[y1:y2, x1:x2] = sample
    return canvas


@pytest.mark.parametrize(('l1_texts', 'l2_texts', 'expected'), [
    pytest.param([], ['6'], 6, id='第一级读空第二级补上'),
    pytest.param([], [], None, id='两级都空不冒认'),
    pytest.param(['5'], None, 5, id='第一级有数不跑第二级'),
    pytest.param(['71'], None, None, id='第一级越界值域门挡下'),
])
def test_read_streak_two_levels(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
    l1_texts: list[str], l2_texts: list[str] | None, expected: int | None,
) -> None:
    """两级管线的先后与值域门(识别函数打桩;画面档区域取真的)。

    ``l2_texts`` 为 ``None`` = 第二级不许被调(桩一被调用就抛断言错误):锁设计定的两条规矩——
    二值化不作第一级、第一级取到整数(有数或越界)都不跑第二级,值域门直接挡下。
    """
    calls: list[str] = []

    def _fake_res(texts: list[str]) -> list:
        return [types.SimpleNamespace(data=t) for t in texts]

    def _l1(ctx, screen, rect, scale: int = 3) -> list:
        calls.append('l1')
        return _fake_res(l1_texts)

    def _l2_forbidden(ctx, screen, rect, scale: int = 3) -> list:
        raise AssertionError('第一级取到整数时不应调第二级(二值化不作第一级;越界也不重试)')

    monkeypatch.setattr(mod, '_ocr_upscaled', _l1)
    if l2_texts is None:
        monkeypatch.setattr(mod, '_ocr_upscaled_binarized', _l2_forbidden)
    else:
        def _l2(ctx, screen, rect, scale: int = 3) -> list:
            calls.append('l2')
            return _fake_res(l2_texts)

        monkeypatch.setattr(mod, '_ocr_upscaled_binarized', _l2)

    got = read_streak(test_context, _BLANK)

    assert got == expected
    assert calls == (['l1'] if l2_texts is None else ['l1', 'l2']), \
        f'识别调用次序不符:期望 {["l1"] if l2_texts is None else ["l1", "l2"]},实际 {calls}'


#: 真帧样本的出处。来源帧 = 第 5 局实机局自动存档的整帧(``.temp/tracking/`` 下,不在版本控制里,只作出处);
#: 样本 = 从来源帧裁出的画面档区域「文本-连胜数」那块(42×101 像素,火焰图标在上、数字在下)。
#: 谁看的图:设计期设计者把候选裁片放大 4 倍逐张看过(数字依次 6、8、9、5、0、1;第 6 张「1」不进样本:
#: 两级管线里它走第一级,和「5」是同一条路);实现期实现的 agent 把入库的 5 张裁片放大 4 倍
#: 又逐张看过,数字和期望一致。人类老莫没有看过。
_REAL_FRAMES: list[tuple[str, str, str, int]] = [
    # 样本文件 | 来源帧文件 | 画面上是什么 | 期望
    ('streak_read_6_upscaled_missed',
     '5-3-1备战-出战前-进位面3-买了藿藿符玄开拓者花火-2354.png',
     '数字「6」:3 倍放大读空,二值化读到 6(第一级失读 → 第二级补回)', 6),
    ('streak_read_8_upscaled_missed',
     '5-3-4备战-出战前-升9级-绯英上后5-进化手册给银狼-爻光真珠带永动机-星期日真珠换2星-信心注入器给千冶刃-hp89-streak8-Lv9-xp2of84-金币0-0050.png',
     '数字「8」:3 倍放大读空,二值化读到 8(同上)', 8),
    ('streak_read_9_upscaled_missed',
     '5-3-5备战-出战前-选遭遇其四难度4奖励完美投影仪2-阵容没变-hp91-streak9-Lv9-xp8of84-金币9-0101.png',
     '数字「9」:3 倍放大读空,二值化读到 9(同上)', 9),
    ('streak_read_5_plain',
     '5-2-6备战-出战前-hp81-Lv8-xp3of72-streak5-金币53-上阵9of9-星期日换下瓦尔特-2327.png',
     '数字「5」:3 倍放大读得到(第一级读得到的帧读数不变)', 5),
    ('streak_read_0_plain',
     '5-3-6备战-出战前-刷38金币买到5张花火合成场上花火2星-hp27-streak0-Lv9-xp14of84-金币0-0117.png',
     '数字「0」:第一级读得到;0 是真值,不是没读到', 0),
]


@pytest.mark.parametrize(('sample', 'frame', 'what', 'expected'), [
    pytest.param(*row, id=row[0]) for row in _REAL_FRAMES
])
def test_read_streak_real_frames(
    test_context: SrTestContext, test_image_dir: Path,
    sample: str, frame: str, what: str, expected: int,
) -> None:
    """真帧回归:样本贴到空白画布的原位置上,走真的画面档区域和真的文字识别,读数 = 看过图确认的数。

    前三个参数锁第二级(3 倍放大读空,只有第二级读得到);后两个锁「第一级读得到的帧读数不变」
    和「0 是真值」。每个参数的出处见 :data:`_REAL_FRAMES`。样本文件不在就 skip。
    """
    path = test_image_dir / 'fixtures' / f'{sample}.webp'
    if not path.is_file():
        pytest.skip(f'样本缺失:{path}')
    screen = _paste(cv2_utils.read_image(str(path)))

    got = read_streak(test_context, screen)

    assert got == expected, (
        f'{sample}:来源帧 {frame},画面上是:{what};期望 {expected},实际 {got}')
