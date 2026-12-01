"""cw_invest_data / cw_spot_lights 数据不变量:效果文本无字面反斜杠 n 残留。

出处 = gen_plaza_invest.strip_rich / gen_plaza_spot_lights.strip_rich 的还原约定
(API 对换行的双转义形态要还原真换行;装备变现族 2 条、主角光环 14 条曾以字面
``\\n`` 落库)。
"""

from sr_od.application.currency_war.data.cw_invest_data import PLAZA_AUGMENTS, PLAZA_PORTALS
from sr_od.application.currency_war.data.cw_spot_lights import SPOT_LIGHTS


def test_effect_texts_have_no_literal_newline_escape() -> None:
    """策略/环境/主角光环全部效果文本不含字面 ``\\n`` 两字串(应为真换行或无换行)。"""
    literal = chr(92) + 'n'
    offenders = [a.name for a in PLAZA_AUGMENTS if literal in a.effect]
    offenders += [p.name for p in PLAZA_PORTALS if literal in p.effect]
    offenders += [s.name for s in SPOT_LIGHTS if literal in s.desc]
    assert offenders == []


def test_registry_counts_and_keys_stable() -> None:
    """298 策略 / 73 环境 / 82 光环;id 无重复(V4.7 基准;版本更新重跑后有变再更新)。"""
    assert len(PLAZA_AUGMENTS) == 298
    assert len(PLAZA_PORTALS) == 73
    assert len(SPOT_LIGHTS) == 82
    assert len({a.id for a in PLAZA_AUGMENTS}) == 298
    assert len({p.id for p in PLAZA_PORTALS}) == 73
    assert len({s.id for s in SPOT_LIGHTS}) == 82
