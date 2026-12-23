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

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import fast_sleep

from one_dragon.base.matcher.ocr.ocr_match_result import OcrMatchResult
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


class _ReadNameHost:
    """read_character_name 的宿主替身:只按画面名给不同 OCR 结果,截图空对象。"""

    def __init__(self, ctx: object, per_screen: dict[str, list[OcrMatchResult]]) -> None:
        self.ctx = ctx
        self.last_screenshot = object()
        self._per_screen = per_screen
        self.screens_read: list[str] = []

    def screenshot(self) -> object:
        return self.last_screenshot


def _ocr(text: str, x: int = 100, y: int = 60, w: int = 60, h: int = 24) -> OcrMatchResult:
    return OcrMatchResult(c=1.0, x=x, y=y, w=w, h=h, data=text)


class TestReadCharacterName:
    """读名区认名字:带斜杠(半角/全角)取后段;拆成两条时按角色名单拼认。"""

    def _read(self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
              per_screen: dict[str, list[OcrMatchResult]]) -> str | None:
        from sr_od.application.cultivation import upgrade_common as module

        host = _ReadNameHost(test_context, per_screen)
        real_get_area = test_context.screen_loader.get_area
        real_get_ocr = test_context.ocr_service.get_ocr_result_list

        def _get_area(screen_name: str, area_name: str):
            if area_name == '读名区-左上' and screen_name in per_screen:
                host.screens_read.append(screen_name)
                return SimpleNamespace(pc_rect=None)
            return real_get_area(screen_name, area_name)

        def _get_ocr(*, image=None, rect=None, crop_first=True, **kwargs):
            screen = per_screen[host.screens_read[-1]]
            return screen

        monkeypatch.setattr(test_context.screen_loader, 'get_area', _get_area)
        monkeypatch.setattr(test_context.ocr_service, 'get_ocr_result_list', _get_ocr)
        spec = UpgradeLineSpec(
            log_prefix=_SPEC.log_prefix, stop_status=_SPEC.stop_status,
            ascend_screen=_SPEC.ascend_screen,
            dungeon_title_areas=_SPEC.dungeon_title_areas,
            name_read_screens=tuple(per_screen.keys()),
            reentry_hint=_SPEC.reentry_hint,
            trailblaze_per=_SPEC.trailblaze_per, ticket_per=_SPEC.ticket_per)
        result = module.read_character_name(host, spec)
        assert real_get_ocr is not None
        return result

    def test_slash_variants_take_tail(self, test_context: SrTestContext,
                                     monkeypatch: pytest.MonkeyPatch) -> None:
        """半角「/」和全角「／」都取斜杠后的名字。"""
        for text in ('丰饶/藿藿', '丰饶／藿藿'):
            name = self._read(test_context, monkeypatch,
                              {'角色-详情': [_ocr('角色详情', y=41), _ocr(text, x=100, y=64)]})
            assert name == '藿藿'

    def test_split_tokens_recognized_by_roster(self, test_context: SrTestContext,
                                              monkeypatch: pytest.MonkeyPatch) -> None:
        """光锥 TAB 实测形态:OCR 把「丰饶」「藿藿」拆成两条,按名单认出藿藿。"""
        frames = {'角色-光锥': [_ocr('角色光锥', x=102, y=41),
                                  _ocr('丰饶', x=99, y=63, w=50),
                                  _ocr('藿藿', x=193, y=64, w=50)]}
        assert self._read(test_context, monkeypatch, frames) == '藿藿'

    def test_slash_wins_over_tail_token(self, test_context: SrTestContext,
                                        monkeypatch: pytest.MonkeyPatch) -> None:
        """带斜杠的那条优先,不会把命途词当成名字。"""
        frames = {'角色-光锥': [_ocr('角色光锥', x=102, y=41),
                                  _ocr('丰饶', x=99, y=63, w=50),
                                  _ocr('丰饶/藿藿', x=99, y=64, w=120)]}
        assert self._read(test_context, monkeypatch, frames) == '藿藿'

    def test_nothing_readable_returns_none(self, test_context: SrTestContext,
                                          monkeypatch: pytest.MonkeyPatch) -> None:
        frames = {'角色-光锥': [_ocr('角色光锥', x=102, y=41), _ocr('丰饶', x=99, y=63)]}
        assert self._read(test_context, monkeypatch, frames) is None
