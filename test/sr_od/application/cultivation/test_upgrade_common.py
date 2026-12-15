"""farm_in_dungeon_step(进副本面板共用步骤)剧本测试。

锁定的设计约定(docs/develop/sr_od/application/cultivation/README.md §6
「进副本面板的共用步骤先调开关」+ upgrade_common.farm_in_dungeon_step):
- 画面在副本面板上时,先经宿主 op.set_quick_restore_switch() 调开关再分流
  (券路、手动路都如此);
- 调开关失败照失败转出,既不点「快速刷取」也不点「挑战」;
- 编队、战斗画面不调开关:手动路照旧交手动战斗节点,券路照旧点券刷按钮。

测试手法:宿主替身按剧本应答(helper 的识别/回合/开关依赖面全部经首参 op
访问——替身只实现 UpgradeFarmHost 的调用面,helper 若直连模块级依赖会在此
暴露);点击与开关调用按发生序记入 events 锁「先调开关再分流」的次序。
"""

from __future__ import annotations

from types import SimpleNamespace

from test.harness.fixture_controller import fast_sleep

from sr_od.application.cultivation.upgrade_common import (
    CHALLENGE_SCREEN,
    UpgradeFarmHost,
    UpgradeLineSpec,
    farm_in_dungeon_step,
)

_SPEC: UpgradeLineSpec = UpgradeLineSpec(
    log_prefix='共用步骤测试',
    stop_status='MATERIAL_CAPPED',
    ascend_screen='角色-等级提升',
    dungeon_title_areas=('标题-拟造花萼',),
    name_read_screens=('角色-详情',),
    reentry_hint='测试',
    trailblaze_per=30,
    ticket_per=3,
)

_FAST_FARM_BTN: str = '按钮-快速刷取副本'
_CHALLENGE_BTN: str = '挑战按钮'
_SQUAD_ANCHOR: str = '队伍标题'


class _ScriptedHost:
    """farm_in_dungeon_step 的剧本宿主:副本态判定与识别命中表可控,
    开关应答可设失败;点击与开关调用按发生序记入 events。"""

    def __init__(self, use_fast_ticket: bool, in_dungeon_state: bool,
                 switch_fail_status: str | None = None,
                 find_area_hits: set[tuple[str, str]] | None = None) -> None:
        self.last_screenshot: object = None
        self.use_fast_ticket: bool = use_fast_ticket
        self._farm_dialog_wait_rounds: int = 0
        self._in_dungeon_result: bool = in_dungeon_state
        self._switch_fail_status: str | None = switch_fail_status
        self._find_area_hits: set[tuple[str, str]] = (
            find_area_hits if find_area_hits is not None else set())
        self.events: list[str] = []

    def _in_dungeon_state(self, screen: object) -> bool:
        return self._in_dungeon_result

    def set_quick_restore_switch(self) -> object:
        self.events.append('switch')
        if self._switch_fail_status is not None:
            return self.round_fail(self._switch_fail_status)
        return self.round_success(status='本来就一致')

    def round_by_find_area(self, screen: object, screen_name: str,
                           area_name: str) -> object:
        return SimpleNamespace(
            is_success=(screen_name, area_name) in self._find_area_hits)

    def round_by_find_and_click_area(self, screen: object, screen_name: str,
                                     area_name: str, **kwargs) -> object:
        self.events.append(f'click:{area_name}')
        return SimpleNamespace(is_success=True)

    def round_success(self, status: str | None = None,
                      wait: float | None = None) -> object:
        return SimpleNamespace(is_success=True, is_fail=False, status=status)

    def round_wait(self, status: str | None = None,
                   wait: float | None = None) -> object:
        return SimpleNamespace(is_success=False, is_fail=False, status=status)

    def round_retry(self, status: str | None = None,
                    wait: float | None = None) -> object:
        return SimpleNamespace(is_success=False, is_fail=False, status=status)

    def round_fail(self, status: str | None = None) -> object:
        return SimpleNamespace(is_success=False, is_fail=True, status=status)

    def save_screenshot(self, prefix: str | None = None) -> str:
        return ''


def _run_step(host: UpgradeFarmHost) -> object:
    with fast_sleep():
        return farm_in_dungeon_step(host, _SPEC)


class TestFarmInDungeonSwitchGate:
    """副本面板态先调开关再分流;失败转出不点击;非面板态不调。"""

    def test_panel_toggles_switch_before_ticket_split(self) -> None:
        host = _ScriptedHost(use_fast_ticket=True, in_dungeon_state=True)
        result = _run_step(host)
        assert host.events == ['switch', f'click:{_FAST_FARM_BTN}']
        assert result.is_success
        assert result.status == 'USE_TICKET'

    def test_panel_toggles_switch_before_manual_split(self) -> None:
        host = _ScriptedHost(use_fast_ticket=False, in_dungeon_state=True)
        result = _run_step(host)
        assert host.events == ['switch', f'click:{_CHALLENGE_BTN}']
        assert result.is_success
        assert result.status == 'MANUAL_FIGHT'

    def test_switch_fail_fails_out_without_clicks(self) -> None:
        """开关失败照失败转出(带单元失败状态),券路、手动路都不点。"""
        for use_ticket in (True, False):
            host = _ScriptedHost(use_fast_ticket=use_ticket,
                                 in_dungeon_state=True,
                                 switch_fail_status='开关调不动')
            result = _run_step(host)
            assert not result.is_success
            assert result.status == '开关调不动'
            assert host.events == ['switch'], (
                f'调开关失败后不得再点(use_fast_ticket={use_ticket})')

    def test_squad_state_skips_toggle_hands_off_manual(self) -> None:
        host = _ScriptedHost(
            use_fast_ticket=False, in_dungeon_state=False,
            find_area_hits={(CHALLENGE_SCREEN, _SQUAD_ANCHOR)})
        result = _run_step(host)
        assert host.events == []
        assert result.is_success
        assert result.status == 'MANUAL_FIGHT'

    def test_battle_state_skips_toggle_hands_off_manual(self) -> None:
        host = _ScriptedHost(use_fast_ticket=False, in_dungeon_state=False)
        result = _run_step(host)
        assert host.events == []
        assert result.is_success
        assert result.status == 'MANUAL_FIGHT'

    def test_ticket_route_off_panel_skips_toggle(self) -> None:
        """带券的路只在面板上先调开关;别的画面行为不变(照旧点券刷按钮)。"""
        host = _ScriptedHost(use_fast_ticket=True, in_dungeon_state=False)
        result = _run_step(host)
        assert host.events == [f'click:{_FAST_FARM_BTN}']
        assert result.is_success
        assert result.status == 'USE_TICKET'
