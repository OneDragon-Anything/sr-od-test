"""cw_plaza_posts / cw_plaza_comps 名字对齐不变量:逐帖语料全部名字命中各自注册表。

出处 = gen_plaza_comps.post_record 的归一约定(投资名/环境名经 gen_plaza_invest.canon
与 cw_invest_data 注册表键同一套归一;曾以未归一形态落库:更快，更幸运等 3 策略名、
银•金•彩 环境 46 帖)。角色/装备/羁绊名同锁(生成器只做圆点替换,漏归一会在此显形)。
"""

from sr_od.application.currency_war.data.cw_chars import CHARACTERS
from sr_od.application.currency_war.data.cw_equipment_data import EQUIPMENTS
from sr_od.application.currency_war.data.cw_invest_data import PLAZA_AUGMENTS, PLAZA_PORTALS
from sr_od.application.currency_war.data.cw_plaza_posts import PLAZA_POSTS
from sr_od.application.currency_war.data.cw_traits_data import TRAITS


def test_corpus_names_hit_registries() -> None:
    """逐帖语料的策略/环境/角色/装备/羁绊名全部命中各自注册表键集。"""
    augs = {a.name for a in PLAZA_AUGMENTS}
    portals = {p.name for p in PLAZA_PORTALS}
    roster = {c.name for c in CHARACTERS}
    equips = set(EQUIPMENTS) | {a for eq in EQUIPMENTS.values() for a in eq.aliases}
    traits = {t.trait_name for t in TRAITS.values()}
    miss_augs = {a for p in PLAZA_POSTS for a in p.augs if a and a not in augs}
    miss_portals = {pt for p in PLAZA_POSTS for pt in p.portals if pt and pt not in portals}
    miss_units = {u[0] for p in PLAZA_POSTS for u in p.units if u[0] and u[0] not in roster}
    miss_equips = {e for p in PLAZA_POSTS for _who, es in p.equips for e in es if e and e not in equips}
    miss_traits = {t for p in PLAZA_POSTS for t in p.traits if t and t not in traits}
    assert not miss_augs, f'投资策略名未命中注册表: {sorted(miss_augs)}'
    assert not miss_portals, f'投资环境名未命中注册表: {sorted(miss_portals)}'
    assert not miss_units, f'角色名未命中注册表: {sorted(miss_units)}'
    assert not miss_equips, f'装备名未命中注册表: {sorted(miss_equips)}'
    assert not miss_traits, f'羁绊名未命中注册表: {sorted(miss_traits)}'
