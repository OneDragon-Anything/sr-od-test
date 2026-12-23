"""config_router 通用配置路由单测(trailblaze_power 体力计划 + echo_of_war 周本计划接入)。

锁的内容：

- 注册冒烟：trailblaze_power entry 存在，id_kind=idx（计划项无自动生成标识，
  按列表下标删）、item_kind=dataclass、全 ops；describe 的 add_example 含必填字段
  （智能体可照抄生成 add 调用的入口保障）。
- validate_item 数值边界：空 mission_id / 负数 plan_times / run_times 越界拒绝，合法通过；plan_times=0 = 该项不排产（合法）。
- add/delete/get_config 全链（经 entry 调用 = 注册后的最终行为）：
  - get_config 当前实例返回 ctx.power_config 同一对象 —— MCP 写穿与一条龙
    开拓力 app 共用实例、「改完即生效无需重启」的关键契约；
  - add：合法 mission_id 经 guide_data 关联 mission 对象、save 被触发；
    idx=None 尾部追加，指定 idx 插到该位（原位项后移 —— 一条龙按 plan_list
    顺序执行，插入位置即执行顺位）；不可解析 mission_id / idx 越界抛
    ValueError（新增是显式动作，失败必须可知）；
  - delete：按下标删除成功、越界 False、非数字 ValueError。
- echo_of_war（全量补齐型列表，与开拓力相反 —— 不支持增删、update 原位改次数）：
  - 注册形态：supported_ops 无 add/delete、有 update；id_kind=mission_id；
  - validate：数值边界同开拓力 + 分类加严（花萼等非周本关卡拒绝）；
  - update：mission_id 定位原位替换（顺序不变、mission 关联沿用既有条目）、
    列表外 mission_id 返回 False、item_dict 与定位 mission_id 不一致抛 ValueError；
  - get_config 当前实例返回 ctx.echo_of_war_config 同一对象（写穿契约同款）。
- trailblaze_power 的 set/describe 字段（经真实 MCP handler + 共享 ctx，save 置 no-op）：
  - describe 列出 quick_restore / use_fast_ticket / use_deep_immersifier 三个字段
    （quick_restore 为开关、use_fast_ticket 枚举带全部选项、use_deep_immersifier
    为开关且配置文件没写时读到缺省真）、loop 说明；plan_reset_dt 不在 set_fields
    （只由程序写，工具改不了）；
  - set_config 合法值写入后 get_config 读到（写穿同一实例），便捷属性跟着变；
  - 非法开关文字、plan_reset_dt 都被拒。

测试零真实副作用：save 经 monkeypatch 置为计数 no-op（仍断言落盘被触发），
不写任何实例的 yml；add/delete/update 后还原 plan_list 内存态，测试幂等。
"""

import asyncio
from unittest.mock import MagicMock

import pytest
from test.conftest import SrTestContext

from sr_od.application.trailblaze_power.trailblaze_power_config import (
    FastTicketEnum,
)
from sr_od.backend.config_router import _build_list_fields, get_entry
from sr_od.backend.mcp.config_app import (
    ConfigError,
    make_describe_config,
    make_set_config,
)


def _entry():
    """取 trailblaze_power 路由条目（未注册即失败，锁注册契约）。"""
    entry = get_entry('trailblaze_power')
    assert entry is not None, 'trailblaze_power 路由未注册'
    return entry


def _item_from(data: dict):
    """经 entry 反序列化构造计划项（与 MCP handler 同一入口）。"""
    return _entry().item_from_dict(data)


class TestTrailblazePowerRoute:
    """trailblaze_power 路由 entry 行为。"""

    def test_route_registered(self) -> None:
        """注册冒烟 + describe add_example 含必填字段。"""
        entry = _entry()
        assert entry.id_kind == 'idx'
        assert entry.item_kind == 'dataclass'
        assert set(entry.supported_ops) == {'get', 'set', 'add', 'delete', 'describe'}

        fields = _build_list_fields(entry, [])
        example = fields[0]['add_example']
        assert 'mission_id' in example and 'plan_times' in example

    def test_validate_item_bounds(self) -> None:
        """数值边界拒绝/通过（validate 只做数值校验，不含 ctx 依赖）。"""
        entry = _entry()
        assert entry.validate_item(None, _item_from({'mission_id': '', 'plan_times': 1})) is not None
        assert entry.validate_item(None, _item_from({'mission_id': 'x', 'plan_times': -1})) is not None
        # plan_times=0 = 该项不排产（合法语义：周本急刷时其余项置 0 禁用）
        assert entry.validate_item(
            None, _item_from({'mission_id': 'x', 'plan_times': 0, 'run_times': 0})
        ) is None
        assert entry.validate_item(
            None, _item_from({'mission_id': 'x', 'plan_times': 2, 'run_times': 3})
        ) is not None
        assert entry.validate_item(
            None, _item_from({'mission_id': 'x', 'plan_times': 2, 'run_times': 1})
        ) is None

    def test_add_delete_roundtrip(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """写穿契约 + add/delete 全链，save 置 no-op 零落盘。"""
        entry = _entry()
        config = test_context.power_config
        assert entry.get_config(test_context, None) is config, (
            '当前实例 get_config 必须返回 ctx.power_config 同一对象（写穿即生效的契约）'
        )

        save_calls: list[int] = []
        monkeypatch.setattr(type(config), 'save', lambda self: save_calls.append(1))
        original_len = len(config.plan_list)
        try:
            # add：mission_id 从指南数据现取（真实可解析，不随数据更新失效）
            category = test_context.guide_data.get_category_list_in_power_plan()[0].value
            mission = test_context.guide_data.get_mission_list_in_power_plan(category)[0].value

            item_a = _item_from({'mission_id': mission.unique_id, 'plan_times': 1})
            entry.add(config, item_a)  # 默认尾部追加
            assert config.plan_list[-1] is item_a
            assert item_a.mission is not None, 'add 必须关联 mission（一条龙运行按它导航）'
            assert save_calls, 'add 后必须触发落盘'

            # 指定 idx 插头:插入位置即执行顺位,尾部项被顶到其后(不依赖原列表内容,空列表亦成立)
            head = _item_from({'mission_id': mission.unique_id, 'plan_times': 1})
            entry.add(config, head, 0)
            assert config.plan_list[0] is head
            assert config.plan_list[1] is item_a
            assert len(config.plan_list) == original_len + 2

            with pytest.raises(ValueError):
                entry.add(config, _item_from({'mission_id': '生存索引 不存在', 'plan_times': 1}))
            with pytest.raises(ValueError):
                entry.add(config, _item_from({'mission_id': mission.unique_id, 'plan_times': 1}), 999)

            assert entry.delete(config, 0) is True  # 删头部项
            assert entry.delete(config, str(original_len)) is True  # 删尾部项,还原
            assert len(config.plan_list) == original_len
            assert entry.delete(config, '999') is False
            with pytest.raises(ValueError):
                entry.delete(config, 'abc')
        finally:
            del config.plan_list[original_len:]  # 原地还原内存态，不触发共享对象赋值守卫


def _echo_entry():
    """取 echo_of_war 路由条目（未注册即失败，锁注册契约）。"""
    entry = get_entry('echo_of_war')
    assert entry is not None, 'echo_of_war 路由未注册'
    return entry


class TestEchoOfWarRoute:
    """echo_of_war 路由 entry 行为（全量补齐型列表：update 原位改次数）。"""

    def test_route_shape(self) -> None:
        """注册形态：不支持增删条目、支持 update，id 按 mission_id 定位。"""
        entry = _echo_entry()
        assert 'add' not in entry.supported_ops and 'delete' not in entry.supported_ops
        assert 'update' in entry.supported_ops and entry.update is not None
        assert entry.add is None and entry.delete is None
        assert entry.id_kind == 'mission_id'

    def test_validate_rejects_non_war_mission(self, test_context: SrTestContext) -> None:
        """分类加严校验：非周本关卡（取开拓力分类的关卡）拒绝；周本关卡通过。"""
        entry = _echo_entry()
        power_plan = test_context.power_config.plan_list
        non_war_id = power_plan[0].mission_id if power_plan else '生存索引 拟造花萼（赤） 虚无之蕾 丹鼎司'
        bad = entry.item_from_dict({'mission_id': non_war_id, 'plan_times': 1})
        err = entry.validate_item(test_context, bad)
        assert err is not None and '历战余响' in err, f'非周本关卡应被拒并指明原因,实际 {err}'

        war_list = test_context.echo_of_war_config.plan_list
        assert war_list, '历战余响计划列表应被全量补齐'
        good = entry.item_from_dict({
            'mission_id': war_list[0].mission_id,
            'plan_times': 2,
            'run_times': 1,
        })
        assert entry.validate_item(test_context, good) is None

    def test_update_in_place(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """update：mission_id 原位替换（顺序不变、mission 关联沿用）、未定位返回 False、
        mission_id 不一致抛 ValueError；save 触发；写穿契约同款。"""
        entry = _echo_entry()
        config = test_context.echo_of_war_config
        assert entry.get_config(test_context, None) is config

        save_calls: list[int] = []
        monkeypatch.setattr(type(config), 'save', lambda self: save_calls.append(1))
        original_len = len(config.plan_list)
        original_first = config.plan_list[0]
        try:
            replacement = entry.item_from_dict({
                'mission_id': original_first.mission_id,
                'plan_times': 5,
            })
            assert entry.update(config, original_first.mission_id, replacement) is True
            assert len(config.plan_list) == original_len  # 原位替换,长度不变
            assert config.plan_list[0] is replacement
            assert replacement.mission is original_first.mission  # mission 关联沿用既有条目
            assert save_calls

            # 未定位:定位 id 与 item_dict 一致但列表中不存在 → False(handler 报未找到)
            bogus = entry.item_from_dict({'mission_id': '生存索引 历战余响 不存在', 'plan_times': 1})
            assert entry.update(config, '生存索引 历战余响 不存在', bogus) is False

            mismatched = entry.item_from_dict({'mission_id': '另一个', 'plan_times': 1})
            with pytest.raises(ValueError):
                entry.update(config, original_first.mission_id, mismatched)
        finally:
            config.plan_list[0] = original_first  # 原位还原首项内存态

    def test_prefer_cultivation_target_field(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """「优先养成目标」开关字段(真实 MCP handler,save 置 no-op 零落盘):
        describe 的 set_fields 只有这一个字段、类型 bool、当前值真、说明带开关语义;
        set_config 写假后便捷属性跟着变。"""
        backend = MagicMock()
        backend.ctx = test_context
        backend.align_active_instance.return_value = None
        describe, set_config = make_describe_config(backend), make_set_config(backend)

        config = test_context.echo_of_war_config
        monkeypatch.setattr(type(config), 'save', lambda self: None)
        try:
            config.update('prefer_cultivation_target', True, save=False)  # 归位缺省态
            out = asyncio.run(describe(app_id='echo_of_war'))

            assert [(f['name'], f['type']) for f in out.set_fields] == [
                ('prefer_cultivation_target', 'bool'),
            ], f'set_fields 应只有这一个字段:{out.set_fields}'
            assert out.set_fields[0]['value'] is True, f'当前值应为真:{out.set_fields[0]}'
            assert '优先养成目标' in out.set_fields[0]['desc'], f'说明应带开关语义:{out.set_fields[0]}'
            assert '优先养成目标' in out.description, f'条目说明应点名这个开关:{out.description}'

            asyncio.run(set_config(
                app_id='echo_of_war', key='prefer_cultivation_target', value=False,
            ))
            assert config.prefer_cultivation_target is False, 'set 写假后便捷属性应为假'
        finally:
            config.update('prefer_cultivation_target', True, save=False)


def _enum_values(enum_cls) -> list[str]:
    """枚举成员的存储值顺序(describe 的 options 与 set_config 校验共用这一口径)。"""
    return [m.value.value for m in enum_cls]


class TestTrailblazePowerSettableFields:
    """trailblaze_power 的 set/describe 字段(真实 MCP handler + 共享 ctx,save 置 no-op 零落盘)。"""

    @pytest.fixture()
    def handlers(self, test_context: SrTestContext):
        backend = MagicMock()
        backend.ctx = test_context
        backend.align_active_instance.return_value = None
        return make_describe_config(backend), make_set_config(backend)

    def test_describe_lists_new_fields(
        self, handlers, test_context: SrTestContext,
    ) -> None:
        """describe 列出三个开关字段(quick_restore 布尔、use_fast_ticket 枚举带全部选项、
        use_deep_immersifier 布尔)与 loop;plan_reset_dt 不在 set_fields。"""
        describe, _ = handlers
        out = asyncio.run(describe(app_id='trailblaze_power'))

        by_name = {f['name']: f for f in out.set_fields}
        assert set(by_name) == {'quick_restore', 'use_fast_ticket', 'use_deep_immersifier', 'loop'}
        assert by_name['quick_restore']['type'] == 'bool'
        assert by_name['use_fast_ticket']['type'] == 'enum'
        assert [o['value'] for o in by_name['use_fast_ticket']['options']] == _enum_values(FastTicketEnum)
        assert [o['label'] for o in by_name['use_fast_ticket']['options']] == ['不使用', '有券就用']
        assert '从头再来' in by_name['loop']['desc'] and '游戏刷新日' in by_name['loop']['desc']
        assert 'plan_reset_dt' not in by_name, 'plan_reset_dt 只由程序写,不能出现在可改字段里'
        assert 'plan_reset_dt' in out.description, 'description 要说清 plan_reset_dt 在这里改不了'

    def test_describe_use_deep_immersifier_defaults_true(
        self, handlers, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """describe 列出 use_deep_immersifier,类型布尔;配置文件没写这个键时读到缺省真
        (内存值临时摘键取 describe 读数,monkeypatch 自动还原,不落盘)。"""
        describe, _ = handlers
        config = test_context.power_config
        monkeypatch.delitem(config.data, 'use_deep_immersifier', raising=False)

        out = asyncio.run(describe(app_id='trailblaze_power'))

        by_name = {f['name']: f for f in out.set_fields}
        assert by_name['use_deep_immersifier']['type'] == 'bool'
        assert by_name['use_deep_immersifier']['value'] is True

    def test_set_config_switches_roundtrip(
        self, handlers, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """合法值写入后 get_config 读到(写穿共享实例),便捷属性跟着变。"""
        config = test_context.power_config
        monkeypatch.setattr(type(config), 'save', lambda self: None)
        _, set_config = handlers
        original_quick_restore = config.quick_restore
        original_ticket = config.use_fast_ticket
        try:
            asyncio.run(set_config(
                app_id='trailblaze_power', key='quick_restore',
                value=False,
            ))
            asyncio.run(set_config(
                app_id='trailblaze_power', key='use_fast_ticket',
                value=FastTicketEnum.ON.value.value,
            ))

            assert config.quick_restore is False
            assert config.use_fast_ticket == FastTicketEnum.ON.value.value
            assert config.use_fast_ticket_enabled is True
        finally:
            config.update('quick_restore', original_quick_restore, save=False)
            config.update('use_fast_ticket', original_ticket, save=False)

    def test_set_config_rejects(
        self, handlers, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """非法开关文字、plan_reset_dt 都被拒,配置值不动。"""
        config = test_context.power_config
        monkeypatch.setattr(type(config), 'save', lambda self: None)
        _, set_config = handlers
        original_quick_restore = config.quick_restore
        original_reset_dt = config.plan_reset_dt
        try:
            with pytest.raises(ConfigError):
                asyncio.run(set_config(
                    app_id='trailblaze_power', key='quick_restore', value='用星琼补',
                ))
            with pytest.raises(ConfigError):
                asyncio.run(set_config(
                    app_id='trailblaze_power', key='plan_reset_dt', value='2026-12-14',
                ))
            assert config.quick_restore == original_quick_restore
            assert config.plan_reset_dt == original_reset_dt
        finally:
            config.update('quick_restore', original_quick_restore, save=False)
