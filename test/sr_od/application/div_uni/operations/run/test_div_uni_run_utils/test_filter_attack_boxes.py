"""filter_attack_boxes 攻击框过滤(纯函数)的真图测试。"""

from __future__ import annotations

from test.conftest import SrTestContext
from test.sr_od.application.div_uni.operations.run.test_div_uni_run_utils._run_utils_fixtures import (
    _load_fixture,
    _load_sample_screen,
)

from sr_od.application.div_uni.operations.run.div_uni_run_utils import (
    EXPLORE_SCREEN,
    AttackBox,
    filter_attack_boxes,
)


def _attack_box(x1: int, y1: int, x2: int, y2: int, score: float) -> AttackBox:
    """造一个喂给过滤函数的原始框(裁进画面后的整数框与得分;at_edge 由
    过滤函数按画面边现判,构造值只是占位)。"""
    return AttackBox(x1=x1, y1=y1, x2=x2, y2=y2, cx=(x1 + x2) // 2, cy=(y1 + y2) // 2,
                     score=score, category='界面提示可攻击', at_edge=False)


# 攻击框过滤的实测样本(帧 → [(框, 得分, 应不应该收), ...];框与得分是模型
# 在实机帧上的实测值,收不收由过滤判据定):
_ATTACK_BOX_FILTER_FRAMES: list[tuple[str, list[tuple[int, int, int, int, float, bool]]]] = [
    # 整框准星 60×58:得分 0.91 收;同一个框得分 0.59 不过不贴边下限 0.6,不收
    ('战斗站-朝怪走两步-准星整框',
     [(1188, 411, 1248, 469, 0.91, True), (1188, 411, 1248, 469, 0.59, False)]),
    # 贴边半个准星 29×64:得分 0.74 收
    ('战斗站-准星压在画面左边缘',
     [(0, 765, 29, 829, 0.74, True)]),
    # 贴边半个准星 28×60:得分 0.32 过贴边下限 0.3 收(白圈只剩一半、白
    # 0.027 不过线,靠亮红 0.496 过颜色);同一个框得分 0.29 不过下限,不收
    ('战斗站-准星压在画面左边缘-低分',
     [(0, 498, 28, 558, 0.32, True), (0, 498, 28, 558, 0.29, False)]),
    # 出生点被模型认成攻击框的可破坏物(43×43,不到可见高 48):不收
    ('战斗站-出生点-可破坏物被认成攻击框',
     [(365, 490, 408, 533, 0.89, False)]),
]


def test_filter_attack_boxes_on_real_frames(
    test_context: SrTestContext,
) -> None:
    """攻击框过滤在真图上(出处:`filter_attack_boxes` 的说明,纯函数不跑
    模型):整框准星按得分下限 0.6 收、贴边半个准星按下限 0.3 收(有一个
    靠亮红占比过颜色道),得分差一线的两种都不收,可破坏物的框大小不够
    不收;收下的框带贴边标记。"""
    for state_name, cases in _ATTACK_BOX_FILTER_FRAMES:
        frame = _load_sample_screen(test_context, EXPLORE_SCREEN, state_name)
        raw_boxes = [_attack_box(x1, y1, x2, y2, score) for x1, y1, x2, y2, score, _ in cases]
        kept = filter_attack_boxes(frame, raw_boxes)
        expected_kept = [(x1, y1, x2, y2, score) for x1, y1, x2, y2, score, keep in cases if keep]
        assert len(kept) == len(expected_kept), (
            f'{state_name} 应收 {len(expected_kept)} 个框,实际 {[repr(b) for b in kept]}')
        for box, (x1, y1, x2, y2, score) in zip(kept, expected_kept, strict=True):
            assert (box.x1, box.y1, box.x2, box.y2) == (x1, y1, x2, y2), (
                f'{state_name} 收下的框应保持原位:{box}')
            assert box.score == score, f'{state_name} 收下的框应保持得分:{box}'


def test_filter_attack_boxes_keeps_low_white_cross() -> None:
    """白色占比低的真准星(实机帧的裁片上白 0.0234、亮红 0.2451:亮红不过
    0.25 的线,靠白色那条收下)要收,框、得分、贴边标记原样交回。白色下限
    0.01 在真准星最低白占比(0.0135)之下(出处:`filter_attack_boxes` 的
    说明;fixture 为实机帧按框外扩的最小裁片,框为裁片坐标)。"""
    frame = _load_fixture('attack-box-low-white-cross.webp')
    kept = filter_attack_boxes(frame, [_attack_box(40, 40, 103, 101, 0.873)])
    assert len(kept) == 1, f'白 0.0234 的真准星应靠白色道收下:{[repr(b) for b in kept]}'
    box = kept[0]
    assert (box.x1, box.y1, box.x2, box.y2) == (40, 40, 103, 101), f'框应保持原位:{box}'
    assert box.score == 0.873 and not box.at_edge, f'得分与贴边标记应保持:{box}'
