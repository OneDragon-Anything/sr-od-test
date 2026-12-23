"""operation_registry 注解解析单元测试。

锁的设计约定(真实故障形态 2026-11-04/2026-11-07 两起):
- ``from __future__ import annotations`` 下 ``inspect.signature`` 拿到字符串注解,
  字符串裸名匹配认不得 ``list[str]`` 泛型写法 → 必须按定义模块命名空间求值还原;
- 求值必须**逐参数**:单个参数注解引用仅 TYPE_CHECKING 导入的前向引用名(如
  ``ctx: SrContext``)时,只该参数回退字符串注解,其余参数(list/dict 泛型)仍求值
  成功、可被 run_operation 接受——整体求值(get_type_hints)一败俱败,会拒收合法参数。
"""
import sys
import types
from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar

import pytest

from one_dragon.base.operation.operation import Operation
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionPickInvestEnvParam,
    CwActionPickInvestStrategyParam,
)
from sr_od.application.currency_war.operations.cw_op.cw_pick_invest_action import (
    CwActionPickInvestOp,
)
from sr_od.application.currency_war.operations.cw_op.cw_tool_use_action import (
    CwActionToolUseOp,
)
from sr_od.backend import operation_registry
from sr_od.backend.operation_registry import (
    _annotation_json_serializable,
    _coerce_value,
    _describe_single,
    _resolve_annotations,
    _value_matches_annotation,
    coerce_params,
    compact_operation_list,
    describe_operation,
    match_short_name,
    resolve_unique_op,
    validate_args,
)
from sr_od.backend.schemas import OperationInfo, OperationListResult

if TYPE_CHECKING:
    from sr_od.context.sr_context import SrContext


class _OpWithForwardRef(Operation):
    """__init__ 注解含仅 TYPE_CHECKING 可见的前向引用名(复现真实故障形态)。

    ctx 注解同样引用前向引用名,但 ctx 被 _resolve_annotations 设计性剔除,
    另设 ``helper`` 参数在前向引用位置锁「单参数回退不拖垮其余参数」。
    测试只做反射、不实例化,``__init__`` 体不执行。"""

    def __init__(self, ctx: 'SrContext', team_names: list[str],
                 helper: 'SrContext' = None):
        super().__init__(ctx, op_name='fake')


@dataclass
class _ProbeItem:
    """带 ``from_dict`` 的探针数据类(coercible 规整链路)。"""

    name: str
    num: int = 0

    @classmethod
    def from_dict(cls, d: dict) -> '_ProbeItem':
        return cls(name=d.get('name', ''), num=int(d.get('num', 0)))


class _PlainThing:
    """普通自定义类(非 dataclass):可序列化与规整均不成立,应明确拒。"""


class _CoerceProbeOp(Operation):
    """容器/分支规整探针(校验与 coerce_params 行为锁,纯反射不实例化)。"""

    def __init__(self, ctx: 'SrContext',
                 item: _ProbeItem,
                 opt_item: _ProbeItem | None = None,
                 item_list: list[_ProbeItem] | None = None,
                 item_map: dict[str, _ProbeItem] | None = None,
                 pair: tuple[str, str] = ('a', 'b'),
                 tag_set: set[str] | None = None,
                 opt_plain: _PlainThing | None = None,
                 plain_list: list[_PlainThing] | None = None):
        super().__init__(ctx, op_name='coerce probe')


class _FloatProbeOp(Operation):
    """float 标量参数探针(整数放宽行为锁,纯反射不实例化)。"""

    def __init__(self, ctx: 'SrContext',
                 angle: float = 90.0,
                 opt_angle: float | None = None,
                 count: int = 0):
        super().__init__(ctx, op_name='float probe')


# ===== 参数规整(单一源 _coerce_value:校验干跑与 coerce_params 同源)=====

def test_tuple_set_annotations_accept_list_value() -> None:
    """tuple/set 注解接受 JSON list 值(JSON 无此二型,校验放行 + 规整转换)。"""
    args = {'item': {'name': 'a'}, 'pair': ['x', 'y'], 'tag_set': ['t1', 't2']}
    assert validate_args(_CoerceProbeOp, args) is None
    coerced = coerce_params(_CoerceProbeOp, args)
    assert coerced['pair'] == ('x', 'y') and isinstance(coerced['pair'], tuple)
    assert coerced['tag_set'] == {'t1', 't2'} and isinstance(coerced['tag_set'], set)


def test_optional_dataclass_coerces_dict_and_keeps_none() -> None:
    """Optional[dataclass]:dict 值规整为实例;None 值保留(分支级规整)。"""
    assert validate_args(_CoerceProbeOp, {'item': {'name': 'a'}, 'opt_item': {'name': 'b'}}) is None
    coerced = coerce_params(_CoerceProbeOp, {'item': {'name': 'a'}, 'opt_item': {'name': 'b'}})
    assert isinstance(coerced['opt_item'], _ProbeItem) and coerced['opt_item'].name == 'b'

    assert validate_args(_CoerceProbeOp, {'item': {'name': 'a'}, 'opt_item': None}) is None
    coerced = coerce_params(_CoerceProbeOp, {'item': {'name': 'a'}, 'opt_item': None})
    assert coerced['opt_item'] is None


def test_bare_dataclass_rejects_none_with_expectation() -> None:
    """裸 dataclass 必填参数传 None → 拒,错误带期望形态(可自纠)。"""
    err = validate_args(_CoerceProbeOp, {'item': None})
    assert err is not None and 'dict(_ProbeItem' in err


def test_dataclass_list_and_map_coerce_elements() -> None:
    """list[dataclass] / dict[str, dataclass]:元素级规整;混合元素拒。"""
    args = {'item': {'name': 'a'}, 'item_list': [{'name': 'x'}, {'name': 'y', 'num': 2}]}
    assert validate_args(_CoerceProbeOp, args) is None
    coerced = coerce_params(_CoerceProbeOp, args)
    assert [i.name for i in coerced['item_list']] == ['x', 'y']

    map_args = {'item': {'name': 'a'}, 'item_map': {'k': {'name': 'v'}}}
    assert validate_args(_CoerceProbeOp, map_args) is None
    coerced = coerce_params(_CoerceProbeOp, map_args)
    assert isinstance(coerced['item_map']['k'], _ProbeItem)

    mixed = {'item': {'name': 'a'}, 'item_list': [{'name': 'x'}, 'not-a-dict']}
    err = validate_args(_CoerceProbeOp, mixed)
    assert err is not None and 'item_list' in err


def test_optional_plain_class_rejected_as_unsupported() -> None:
    """Optional[普通自定义类] 明确拒(非 None 分支混入判定的盲区已收紧)。"""
    err = validate_args(_CoerceProbeOp, {'item': {'name': 'a'}, 'opt_plain': {'x': 1}})
    assert err is not None and '不支持的数据类型' in err


def test_plain_class_container_rejected_as_unsupported() -> None:
    """list[普通自定义类] 明确拒(元素级判定,防 dict 元素借容器通道直达)。"""
    err = validate_args(_CoerceProbeOp, {'item': {'name': 'a'}, 'plain_list': [{'x': 1}]})
    assert err is not None and '不支持的数据类型' in err
    assert err is not None and 'plain_list' in err


def test_describe_flags_after_unified_coercing() -> None:
    """describe 判定与规整能力面一致:Optional 洗白修正、容器/分支 coercible。"""
    params = {p['name']: p for p in _describe_single(_CoerceProbeOp)['params']}
    # Optional 洗白修正:非 None 分支是 dataclass → 不可直传但可规整
    assert params['opt_item']['json_serializable'] is False
    assert params['opt_item']['coercible'] is True
    # 容器元素级 coercible
    assert params['item_list']['coercible'] is True
    assert params['item_map']['coercible'] is True
    # tuple/set 走可序列化通道(校验接受 list),不标 coercible
    assert params['pair']['json_serializable'] is True
    assert params['pair']['coercible'] is False
    # Optional[普通自定义类]:两旗皆 False(明确不可传)
    assert params['opt_plain']['json_serializable'] is False
    assert params['opt_plain']['coercible'] is False


# ===== float 注解整数放宽(校验收整数、实例化前转小数;bool 排除;反方向不放宽)=====

def test_float_annotation_accepts_int_and_coerces_to_float() -> None:
    """float 注解收整数:校验通过,coerce_params 转成小数(30 → 30.0);
    浮点值不转换(2.5 进 2.5 出)。"""
    args = {'angle': 30}
    assert validate_args(_FloatProbeOp, args) is None
    coerced = coerce_params(_FloatProbeOp, args)
    assert type(coerced['angle']) is float
    assert coerced['angle'] == 30.0

    float_args = {'angle': 2.5}
    assert validate_args(_FloatProbeOp, float_args) is None
    assert coerce_params(_FloatProbeOp, float_args)['angle'] == 2.5


def test_optional_float_annotation_accepts_int() -> None:
    """Optional[float] 收整数:校验通过且转成小数(Union 按非 None 分支递归,随 float 分支自动覆盖)。"""
    args = {'opt_angle': 5}
    assert validate_args(_FloatProbeOp, args) is None
    coerced = coerce_params(_FloatProbeOp, args)
    assert type(coerced['opt_angle']) is float
    assert coerced['opt_angle'] == 5.0


def test_float_annotation_still_rejects_bool() -> None:
    """float 注解收 true:照旧拒(bool 是 int 子类,不得借整数通道混进)。"""
    err = validate_args(_FloatProbeOp, {'angle': True})
    assert err is not None and 'angle' in err


def test_int_annotation_still_rejects_float_value() -> None:
    """int 注解收 2.0:照旧拒(反方向不放宽)。"""
    err = validate_args(_FloatProbeOp, {'count': 2.0})
    assert err is not None and 'count' in err


def test_string_annotation_float_follows_same_rule() -> None:
    """字符串注解分支与类型对象分支同规则:裸名 'float' 对整数放行,规整转成小数。"""
    assert _value_matches_annotation(30, 'float') is True
    ok, coerced = _coerce_value('float', 30)
    assert ok is True
    assert type(coerced) is float and coerced == 30.0


def test_huge_int_passes_validation_and_passes_through() -> None:
    """float 注解收转不动的超大整数(10**400):校验通过;coerce_params 原样透传、
    不抛异常(OverflowError 由规整层接住,值到构造函数由它自己的范围校验拒)。"""
    huge = 10 ** 400
    args = {'angle': huge}
    assert validate_args(_FloatProbeOp, args) is None
    coerced = coerce_params(_FloatProbeOp, args)
    assert type(coerced['angle']) is int
    assert coerced['angle'] == huge


def test_describe_flags_for_float_scalar_param() -> None:
    """float 标量参数的 describe 两旗不变:json_serializable=True、coercible=False
    (整数放宽是值层接受与转换规则,不改通道判定)。"""
    params = {p['name']: p for p in _describe_single(_FloatProbeOp)['params']}
    assert params['angle']['json_serializable'] is True
    assert params['angle']['coercible'] is False


# ===== 多分支联合(两个及以上「数据类 + from_dict」分支)按 __type__ 选分支 =====

@dataclass
class _ProbeAlt:
    """与 ``_ProbeItem`` 必填字段相同、类不同的探针数据类:靠字典内容分不开选哪个。"""

    name: str
    #: 最近一次 ``from_dict`` 收到的字典(验 ``__type__`` 键没有传进去)。
    seen: ClassVar[dict] = {}

    @classmethod
    def from_dict(cls, d: dict) -> '_ProbeAlt':
        cls.seen = dict(d)
        return cls(name=d.get('name', ''))


class _TaggedUnionProbeOp(Operation):
    """联合类型参数探针:两个数据类分支(要带 ``__type__``);带 None 的三分支同理。"""

    def __init__(self, ctx: 'SrContext', choice: '_ProbeItem | _ProbeAlt',
                 opt_choice: '_ProbeItem | _ProbeAlt | None' = None):
        super().__init__(ctx, op_name='tagged union probe')


def test_tagged_union_picks_branch_by_type_tag() -> None:
    """字典带 ``__type__`` → 做成它写明的那个类(写成第二个分支也做得对);``__type__`` 只是
    选分支用,不进 ``from_dict``;带 None 的三分支同样处理。"""
    args = {'choice': {'__type__': '_ProbeAlt', 'name': 'b'},
            'opt_choice': {'__type__': '_ProbeItem', 'name': 'c', 'num': 3}}
    assert validate_args(_TaggedUnionProbeOp, args) is None

    coerced = coerce_params(_TaggedUnionProbeOp, args)

    assert type(coerced['choice']) is _ProbeAlt and coerced['choice'].name == 'b'
    assert _ProbeAlt.seen == {'name': 'b'}
    assert type(coerced['opt_choice']) is _ProbeItem and coerced['opt_choice'].num == 3


def test_tagged_union_requires_type_tag() -> None:
    """不带 ``__type__`` → 校验拒,文案列出两个类名;写了不在分支里的类名 → 拒;None 值照旧放行。"""
    err = validate_args(_TaggedUnionProbeOp, {'choice': {'name': 'a'}})
    assert err is not None and '_ProbeItem' in err and '_ProbeAlt' in err and '__type__' in err

    err = validate_args(_TaggedUnionProbeOp,
                        {'choice': {'__type__': 'NotABranch', 'name': 'a'}})
    assert err is not None and '_ProbeAlt' in err

    assert validate_args(_TaggedUnionProbeOp,
                         {'choice': {'__type__': '_ProbeAlt', 'name': 'a'},
                          'opt_choice': None}) is None


def test_describe_lists_tagged_union_branches() -> None:
    """describe 的参数类型列出可选的参数类名与传法(不再只显示别名或第一个分支)。"""
    params = {p['name']: p for p in _describe_single(_TaggedUnionProbeOp)['params']}
    assert '_ProbeItem' in params['choice']['annotation']
    assert '_ProbeAlt' in params['choice']['annotation']
    assert params['choice']['coercible'] is True


# ===== 投资选择 op:两类联合的 param 经 run_operation 传得进来 =====

def test_invest_op_param_dict_coerces_by_type_tag() -> None:
    """投资 op 的 ``param`` 是投资策略 / 投资环境两类联合:字典带 ``__type__`` → 各规整成对应类
    (投资环境写在联合的后一个分支也做得对),``__type__`` 只是选分支用、不进 ``from_dict``。"""
    env = {'param': {'__type__': 'CwActionPickInvestEnvParam', 'slot': 2}}
    strat = {'param': {'__type__': 'CwActionPickInvestStrategyParam',
                       'slot': 1, 'reason': 'r'}}
    assert validate_args(CwActionPickInvestOp, env) is None
    assert validate_args(CwActionPickInvestOp, strat) is None

    c_env = coerce_params(CwActionPickInvestOp, env)['param']
    c_strat = coerce_params(CwActionPickInvestOp, strat)['param']

    assert type(c_env) is CwActionPickInvestEnvParam and c_env.slot == 2
    assert type(c_strat) is CwActionPickInvestStrategyParam
    assert c_strat.slot == 1 and c_strat.reason == 'r'


def test_invest_op_rejects_untagged_or_foreign_param() -> None:
    """不带 ``__type__`` → 拒(两类必填字段都只有 slot,靠字典内容分不开);写了分支外的参数类名 → 拒。
    ``validate_args`` 与 ``coerce_params`` 两处同一结果:一处回列类名的报错文案,一处抛同文案的
    TypeError。"""
    untagged = {'param': {'slot': 1}}
    foreign = {'param': {'__type__': 'CwActionPickSupplyParam', 'slot': 1}}
    for bad in (untagged, foreign):
        err = validate_args(CwActionPickInvestOp, bad)
        assert err is not None, bad
        assert '__type__' in err
        assert 'CwActionPickInvestEnvParam' in err
        assert 'CwActionPickInvestStrategyParam' in err
        with pytest.raises(TypeError, match='__type__'):
            coerce_params(CwActionPickInvestOp, bad)


# ===== 用工具 op:七个工具参数类联合的 param 经 run_operation 传得进来 =====

#: 七个工具参数类各一份字段样本(必填字段按各类的字段表;两类必填组合相同的参数类靠字段分不开)。
_TOOL_USE_SAMPLES: tuple[tuple[str, dict], ...] = (
    ('CwActionFurnaceUseParam',
     {'target_kind': 'equip', 'src_slot': 4, 'slot': 7}),
    ('CwActionPrivilegeCardUseParam',
     {'target_kind': 'char', 'src_slot': 4,
      'row': 'front', 'slot': 2}),
    ('CwActionWrenchUseParam', {'src_slot': 4, 'row': 'front', 'slot': 2}),
    ('CwActionPrecisionWrenchUseParam',
     {'src_slot': 4, 'row': 'back', 'slot': 3}),
    ('CwActionStaffProjectorUseParam',
     {'src_slot': 4, 'row': 'front', 'slot': 1}),
    ('CwActionPerfectProjectorUseParam',
     {'src_slot': 4, 'row': 'back', 'slot': 1}),
    ('CwActionLuckyTokenUseParam', {'src_slot': 4, 'row': 'front', 'slot': 3}),
)


@pytest.mark.parametrize(('type_name', 'fields'), _TOOL_USE_SAMPLES,
                         ids=[s[0] for s in _TOOL_USE_SAMPLES])
def test_tool_use_op_param_dict_coerces_by_type_tag(type_name: str, fields: dict) -> None:
    """用工具 op 的 ``param`` 字典带 ``__type__`` → 规整成它写明的那个工具参数类,
    ``__type__`` 只是选分支用、不进字段。"""
    args = {'param': {'__type__': type_name, **fields}}
    assert validate_args(CwActionToolUseOp, args) is None

    coerced = coerce_params(CwActionToolUseOp, args)['param']

    assert type(coerced).__name__ == type_name
    assert not hasattr(coerced, '__type__')
    assert {f: getattr(coerced, f) for f in fields} == fields


def test_tool_use_op_rejects_untagged_or_foreign_param() -> None:
    """不带 ``__type__`` → 拒(七类必填字段只有两种组合,靠字典内容分不开是哪个工具);写了七类
    以外的参数类名 → 拒。``validate_args`` 与 ``coerce_params`` 两处同一结果。"""
    untagged = {'param': {'src_slot': 4, 'row': 'front', 'slot': 2}}
    foreign = {'param': {'__type__': 'CwActionSellBenchParam', 'slot': 1}}
    for bad in (untagged, foreign):
        err = validate_args(CwActionToolUseOp, bad)
        assert err is not None, bad
        assert '__type__' in err
        for type_name, _ in _TOOL_USE_SAMPLES:
            assert type_name in err
        with pytest.raises(TypeError, match='__type__'):
            coerce_params(CwActionToolUseOp, bad)


def test_tool_use_op_describe_lists_seven_tool_classes() -> None:
    """describe 的 ``param`` 类型列出七个工具参数类名,不列词表里别的参数类
    (注解收窄到七类联合以后才列得全、也才拒得了别的类名)。"""
    params = {p['name']: p for p in _describe_single(CwActionToolUseOp)['params']}
    annotation = params['param']['annotation']
    for type_name, _ in _TOOL_USE_SAMPLES:
        assert type_name in annotation
    assert 'CwActionSellBenchParam' not in annotation


def test_forward_ref_only_falls_back_self_param() -> None:
    """前向引用参数回退字符串,泛型参数仍求值为真实类型。"""
    hints = _resolve_annotations(_OpWithForwardRef)
    # SrContext 仅 TYPE_CHECKING 导入,运行时命名空间不可求值 → 该参数回退字符串
    assert hints['helper'] == 'SrContext'
    # list[str] 求值成功(不因同签名内其他前向引用失败而整体回退)
    assert str(hints['team_names']) == 'list[str]'


def test_generic_list_param_json_serializable() -> None:
    """泛型列表参数判定为 JSON 可序列化(run_operation 可传 list[str])。"""
    hints = _resolve_annotations(_OpWithForwardRef)
    assert _annotation_json_serializable(hints['team_names']) is True


def test_validate_args_accepts_list_value() -> None:
    """list 值通过校验(故障形态:曾被误判为不支持的数据类型)。"""
    err = validate_args(_OpWithForwardRef, {'team_names': ['黑天鹅', '卡芙卡']})
    assert err is None


def test_validate_args_rejects_missing_required() -> None:
    """缺必填参数报错误描述。"""
    err = validate_args(_OpWithForwardRef, {})
    assert err is not None
    assert 'team_names' in err


# ===== 短名匹配(describe/run 支持「只传类名」,短名多命中分流)=====

_REAL_UNIQUE = 'GetRidOfStuck'
_REAL_FULL = 'sr_od.operations.move.get_rid_of_stuck.GetRidOfStuck'
# 同名假类的两个承载模块(动态注册进 sys.modules,收尾必须移除——进程级全局)
_FAKE_MODS = ('test_registry_fake_pkg.a', 'test_registry_fake_pkg.b')
_AMBIGUOUS_NAME = 'FakeAmbiguousRegistryOp'


def _install_ambiguous_scan(monkeypatch) -> list[str]:
    """注册同名假类到两个假模块并 patch 扫描结果,返回两个假 op_id。

    resolve_op_class 经 importlib 解析,假模块须注册进 sys.modules;
    调用方必须在 finally 里移除(进程级全局,泄漏会污染其他测试)。
    """
    operations = []
    for mod_name in _FAKE_MODS:
        mod = types.ModuleType(mod_name)
        cls = type(_AMBIGUOUS_NAME, (Operation,), {'__module__': mod_name})
        setattr(mod, _AMBIGUOUS_NAME, cls)
        sys.modules[mod_name] = mod
        operations.append(OperationInfo(
            op_id=f'{mod_name}.{_AMBIGUOUS_NAME}',
            class_name=_AMBIGUOUS_NAME,
            module=mod_name,
        ))
    fake = OperationListResult(operations=operations, failures=[])
    monkeypatch.setattr(
        operation_registry, 'scan_operations',
        lambda _ctx, refresh=False: fake)
    return [o.op_id for o in operations]


def test_match_short_name_returns_none_for_op_id() -> None:
    """含 ``.`` 是完整 op_id 形态 → None(调用方走实时解析路径)。"""
    assert match_short_name(_REAL_FULL) is None


def test_match_short_name_unique_hit() -> None:
    """真实项目类名唯一 → 短名命中 1 条。"""
    hits = match_short_name(_REAL_UNIQUE)
    assert len(hits) == 1
    assert hits[0].op_id == _REAL_FULL


def test_match_short_name_no_hit_returns_empty() -> None:
    """短名形态无命中 → 空列表(与 None 的「非短名形态」语义区分)。"""
    assert match_short_name('NoSuchOpXyz') == []


def test_resolve_unique_op_accepts_short_name() -> None:
    """短名唯一命中 → 解析出真类。"""
    from sr_od.operations.move.get_rid_of_stuck import GetRidOfStuck

    assert resolve_unique_op(_REAL_UNIQUE) is GetRidOfStuck


def test_resolve_unique_op_rejects_ambiguous(monkeypatch) -> None:
    """短名多命中 → ValueError 列出全部候选 op_id(防误运行)。"""
    fake_ids = _install_ambiguous_scan(monkeypatch)
    try:
        with pytest.raises(ValueError) as exc_info:
            resolve_unique_op(_AMBIGUOUS_NAME)
        for fake_id in fake_ids:
            assert fake_id in str(exc_info.value)
    finally:
        for mod_name in _FAKE_MODS:
            sys.modules.pop(mod_name, None)


def test_resolve_unique_op_not_found_suggests_similar() -> None:
    """短名未找到 → 报错附 difflib 相似类名建议。"""
    with pytest.raises(ValueError) as exc_info:
        resolve_unique_op('GetRidOfStuckkk')
    assert '未找到' in str(exc_info.value)
    assert _REAL_UNIQUE in str(exc_info.value)


def test_describe_operation_short_name_returns_full_op_id() -> None:
    """短名 describe → 返回单条 schema 且 op_id 回填完整形态。"""
    info = describe_operation(None, _REAL_UNIQUE)
    assert info['op_id'] == _REAL_FULL
    assert info['class_name'] == _REAL_UNIQUE


def test_describe_single_own_docstring() -> None:
    """describe 透传本类 docstring(语义唯一来源);未写的类为 None,不继承基类。

    ``cls.__doc__`` 沿 MRO 继承——若实现误用其取值,未写 docstring 的 op 会
    统一显示基类描述,比不透传更误导。
    """
    info = _describe_single(_OpWithForwardRef)
    assert info['docstring'] is not None
    assert '前向引用' in info['docstring']

    class _NoDocOp(Operation):
        def __init__(self, ctx):
            super().__init__(ctx, op_name='x')

    assert _describe_single(_NoDocOp)['docstring'] is None


def test_describe_operation_ambiguous_returns_all_matches(monkeypatch) -> None:
    """短名多命中 → {ambiguous, count, matches[]} 全部候选。"""
    fake_ids = _install_ambiguous_scan(monkeypatch)
    try:
        info = describe_operation(None, _AMBIGUOUS_NAME)
    finally:
        for mod_name in _FAKE_MODS:
            sys.modules.pop(mod_name, None)
    assert info['ambiguous'] is True
    assert info['count'] == 2
    assert sorted(m['op_id'] for m in info['matches']) == sorted(fake_ids)


# ===== compact_operation_list(list 返回元素:无冲突短名 / 冲突完整 op_id)=====

def test_compact_operation_list_short_names_and_conflict() -> None:
    """无同名类 → 元素为类名短名;同名冲突类 → 保留完整 op_id。"""
    result = OperationListResult(operations=[
        OperationInfo(op_id='pkg.a.UniqueA', class_name='UniqueA', module='pkg.a'),
        OperationInfo(op_id='pkg.b.Dup', class_name='Dup', module='pkg.b'),
        OperationInfo(op_id='pkg.c.Dup', class_name='Dup', module='pkg.c'),
    ], failures=[])
    payload = compact_operation_list(result)
    assert payload['operations'] == ['UniqueA', 'pkg.b.Dup', 'pkg.c.Dup']
    assert payload['total'] == payload['count'] == 3


def test_compact_operation_list_query_filters_by_op_id() -> None:
    """query 按完整 op_id 匹配(模块路径词可用);命中冲突类返回完整 op_id。"""
    result = OperationListResult(operations=[
        OperationInfo(op_id='pkg.a.UniqueA', class_name='UniqueA', module='pkg.a'),
        OperationInfo(op_id='pkg.b.Dup', class_name='Dup', module='pkg.b'),
        OperationInfo(op_id='pkg.c.Dup', class_name='Dup', module='pkg.c'),
    ], failures=[])
    filtered = compact_operation_list(result, 'pkg.c')
    assert filtered['operations'] == ['pkg.c.Dup']
    assert filtered['total'] == 3
    assert filtered['count'] == 1
