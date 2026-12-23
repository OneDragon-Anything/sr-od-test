"""DivUniApproachDoor(差分宇宙走到随意门前)流程测试共用脚手架。

fixture 剧本驱动 ``execute()``(假控制器 + 测试仓归档样本图),识别走真实 OCR
与颜色找门(提示-交互键模板 / 文本-交互对象 / 区域-场景可寻),个别用例按
现有做法给 ``find_pink_door`` 喂替身。

锁的设计约定(按被测行为拆在各测试文件;出处:被测 op 类 docstring 与
层操作单元规范 G2/G11/G19/G30/G32/G33):
- 起点只认对局探索,其它画面有界失败,不动;
- 「文本-交互对象」读到「随意门」才算到,成功收场;
- 没有提示也看不到门板时先转镜头扫描(往一个方向每步 30 度,11 步转满一圈;
  发起时门可能在搜索区外,背对门直走会越走越远),扫满一圈没看到再按当前
  朝向直走(最多 10 步,每步都看 F 提示),直走满回到扫描封顶失败「转了一圈
  没看到随意门」;看到门板(有进展)时扫描计数清零,下一轮扫描从当时的
  朝向起重来(扫描目标按扫描起点记,不按出发朝向的绝对刻度);失败时就近
  转回出发朝向(一次转不超过上限,一次转不满分几轮转完,失败可能晚几轮
  才报出来);
- 看到门板:没对准只转镜头(修正转向连摆 3 次不再转、直接走一步),对准了
  往前走,走满 15 步仍无提示失败「可能在门的背面」,全程不横移;
- 一次转向(扫描步、分轮补转)不超过 MAX_SINGLE_TURN_DEG:要转的角度超过
  上限只转上限,扫描步数不加、下一轮接着朝同一目标转(转镜头是开环的一
  次鼠标位移,一次转的角度太大实际转不满);
- 同一个门板框「看到、转过去丢了、又看到」到第 2 遍不再朝它转:把看到
  它时的朝向记进放弃列表接着扫描(斜着看的门在画面边上被截掉一半认得出、
  转到中间整条露出反而认不出,就是这种循环);
- 往前走时门板下沿连续 2 步上缩(对准的是高处的东西):放弃这个朝向直接
  接着扫描(不朝它直走),扫描停在与放弃朝向差 20 度以内时认出的门板一律不算;
- 门板框高到占满搜索区是贴到门板上:画面中心在门板框里、或离框不超过
  120 像素(人物挡住门板、只认到半块)时不转镜头只往前走——贴着门板转镜头
  转不动门板;画面中心离框远是人偏在门板侧面,按偏差纠偏转向(框被搜索区
  边界截住时中心不能信,用没被截住的边减半个门宽算),转不近(连续 2 轮
  没靠近、或转满 4 轮)就报「人偏在门板侧面」;贴门阶段转向与往前走合计
  不超 8 轮;贴门往前走满 2 步仍无提示失败「门还睡着,或站在门的背面」;
- 贴过门以后门板框不占满高度、或看不到门板:门板还在画面里、画面中心在
  框里或贴着框时不是走过了门,撤贴门标记按没贴过门的走法重新对准走过去
  (贴门步数不清,撤后的往前走也计入它);门板看不到、或画面中心离框远,
  按上一轮动作区分:上一轮往前走的是人走过了门(门挡人,没正对时才从门
  旁边走过去),上一轮转的是镜头是人偏在门板侧面(人没走,门板不会自己出
  画面),连续 2 轮报失败,不直走、不扫描,贴门步数不清零;踩到别的交互点
  让开时贴门阶段整个复位;
- 后退横移让开别的交互点以后不再按当前朝向直走,直接扫描找门板;
- 提示是别的字(如实机见过的「调查」):后退+横移让开(横移时长随次数
  加大,前两次同方向、第三次换方向,让开后不再前进),满 3 次让不开失败;
- 每轮动身前认「还在对局探索」:楼层文字被压住时左面板两行兜住
  (is_in_explore),两样都认不出连等 2 轮失败。
- 传入 stop_check 检查回调:每轮动身(转向/走步/扫描)前调一次(键帽与
  文字判断之后),返回非空即以该状态成功收场、那一轮不再有任何动作;
  一直返回 None 与不传走完全一样的路。
"""

from __future__ import annotations

from collections.abc import Callable

import pytest
from cv2.typing import MatLike
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    WatchdogOperationMixin,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from sr_od.application.div_uni.operations.run.div_uni_approach_door import (
    DivUniApproachDoor,
)

_EXPLORE_DOOR_HINT: tuple[str, str] = ('差分宇宙-探索', '门口F提示')
_EXPLORE_AFTER_FIGHT: tuple[str, str] = ('差分宇宙-探索', '战后')
_EXPLORE_NO_DOOR: tuple[str, str] = ('差分宇宙-探索', '事件站')
_OTHER: tuple[str, str] = ('差分宇宙-选择下一站', '未选')


class _WatchedDivUniApproachDoor(WatchdogOperationMixin, DivUniApproachDoor):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 160

    def __init__(self, ctx: SrTestContext,
                 stop_check: Callable[[MatLike], str | None] | None = None) -> None:
        DivUniApproachDoor.__init__(self, ctx, stop_check=stop_check)
        self.need_check_game_win = False  # 测试无游戏窗口,execute 期才读


@pytest.fixture()
def fixture_controller(
    test_context: SrTestContext,
    monkeypatch: pytest.MonkeyPatch,
) -> FixtureController:
    ctrl = FixtureController(
        ctx=test_context,
        standard_width=test_context.project_config.screen_standard_width,
        standard_height=test_context.project_config.screen_standard_height,
    )
    monkeypatch.setattr(test_context, 'controller', ctrl)
    monkeypatch.setattr(ctrl, 'mouse_move', lambda pos: None, raising=False)
    return ctrl


def _require_screens(test_context: SrTestContext, frames: list[tuple[str, str]]) -> None:
    for frame in frames:
        if not test_context.has_screen(*frame):
            pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')


def _run_execute(test_context: SrTestContext, op) -> object:
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            return op.execute()
    finally:
        reset_running_state(test_context, op)


def _install_fixture_frames(
    test_context: SrTestContext,
    monkeypatch: pytest.MonkeyPatch,
    frames: dict[str, str],
) -> None:
    """让 ``load_screen`` 能按 state 名读 fixtures/div_uni 下的第六轮整帧。"""
    from pathlib import Path

    from one_dragon.utils import cv2_utils

    real_load = test_context.load_screen
    base = Path(__file__).resolve().parent
    fixtures_dir: Path | None = None
    for _ in range(8):
        cand = base / 'fixtures' / 'div_uni'
        if cand.is_dir():
            fixtures_dir = cand
            break
        base = base.parent
    if fixtures_dir is None:
        pytest.skip('未找到 fixtures/div_uni 目录')

    def fake_load(screen_name: str, state: str):
        if state in frames:
            path = fixtures_dir / frames[state]
            if not path.exists():
                pytest.skip(f'fixture 缺失:fixtures/div_uni/{frames[state]}')
            return cv2_utils.read_image(str(path))
        return real_load(screen_name, state)

    monkeypatch.setattr(test_context, 'load_screen', fake_load)
