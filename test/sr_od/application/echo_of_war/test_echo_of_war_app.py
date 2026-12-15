"""EchoOfWarApp 历战余响节点测试(节点级,mock + 调节点 + 断言,对齐 email_app)。

覆盖:
- ``check_task``(纯配置逻辑,不读截图):
  - 有计划 + 周限次数>0 → ``STATUS_WITH_PLAN``。
  - 无计划(``next_plan_item`` 为 None)→ ``STATUS_NO_PLAN``。

注:
- ``check_task`` 是纯配置逻辑节点(``is_start_node``),不读截图 —— 用 ``monkeypatch`` 替换
  ``EchoOfWarConfig.next_plan_item`` / ``EchoOfWarRunRecord.left_times`` 控制分支,
  不写 config 文件(类级 property,测试后自动还原)。
- ``check_task`` 首行 ``ctx.power_config.check_plan_run_times()`` 走真实代码路径(不再
  monkeypatch):该函数曾对空 plan_list 死循环(``while True`` 不 break),已在
  ``TrailblazePowerConfig.check_plan_run_times`` / ``EchoOfWarConfig.check_plan_finished``
  加空 list 守卫修复;本测试用空计划的 test 实例(99)跑,兼作该修复的回归守卫。
- ``check_power`` 读开拓力 / 沉浸器的用例在 ``test/sr_od/interastral_peace_guide/`` 下(真图走识别)。
- ``_use_power``(挑战,含战斗/结果/弹框)待条件(消耗周限,难 mock)。
"""

import pytest
from test.conftest import SrTestContext

from sr_od.application.echo_of_war.echo_of_war_app import EchoOfWarApp
from sr_od.application.echo_of_war.echo_of_war_config import EchoOfWarConfig
from sr_od.application.echo_of_war.echo_of_war_run_record import EchoOfWarRunRecord
from sr_od.application.trailblaze_power.trailblaze_power_app import TrailblazePowerApp


class TestEchoOfWarApp:
    """EchoOfWarApp 历战余响节点测试。"""

    def _make_op(self, test_context: SrTestContext) -> EchoOfWarApp:
        """返回已就绪的 EchoOfWarApp(check_task 不读图,无需 mock_screen)。"""
        return EchoOfWarApp(test_context)

    def test_check_task_with_plan(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """有计划 + 周限次数>0 → STATUS_WITH_PLAN。"""
        # check_task 只判 next_plan_item 是否 None(不取其属性),任意非 None 即「有计划」。
        monkeypatch.setattr(
            EchoOfWarConfig, 'next_plan_item', property(lambda self: object())
        )
        monkeypatch.setattr(EchoOfWarRunRecord, 'left_times', property(lambda self: 3))
        op = self._make_op(test_context)
        result = op.check_task()
        assert result.status == TrailblazePowerApp.STATUS_WITH_PLAN, (
            f'有计划+有次数应为 WITH_PLAN,实际 status={result.status}'
        )

    def test_check_task_no_plan(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """无计划(next_plan_item=None)→ STATUS_NO_PLAN。"""
        monkeypatch.setattr(
            EchoOfWarConfig, 'next_plan_item', property(lambda self: None)
        )
        op = self._make_op(test_context)
        result = op.check_task()
        assert result.status == TrailblazePowerApp.STATUS_NO_PLAN, (
            f'无计划应为 NO_PLAN,实际 status={result.status}'
        )
