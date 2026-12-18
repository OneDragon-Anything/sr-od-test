"""deploy_diff 发出面 back_slot_count 填参测试(纯函数直测)。

锁的设计约定(统一拖动 + 卖上阵参数面迁移:发出点填参 =
back_capacity_of(gs) 生成期快照,读口单一源、None 退 6 基线;op 侧按
布局档静态解析拖点消费):
- 种子 back_layout=8 → 产出的 MoveUnit / SellDeployed 参数
  back_slot_count == 8;
- 未观察(None)→ 6 缺省。

被测单一源 = ``deploy_diff.deploy_diff_actions``(上场分支 / 换星直卖
分支)。
"""

from sr_od.application.currency_war.kernel.cw_game_state import (
    BENCH_CAPACITY_DEFAULT,
    GAME_STATE_SCHEMA_VERSION,
    BenchSlot,
    BenchView,
    ChannelSig,
    DeployedView,
    GameState,
    Unit,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionSellDeployedParam,
)
from sr_od.application.currency_war.strategies.impl.mandate_v1.deploy_diff import (
    deploy_diff_actions,
)

_OBS = ChannelSig(family='obs', actor='test')


def _bench_gs(bench_units: list[str], front_slots: list,
              back_slots: list, deploy_cap: int | None) -> GameState:
    """测试种子:备战席按名序放单位、板面两排按槽放单位;
    ``deploy_cap`` None = 不观察(读数未就绪形态)。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    slots = [BenchSlot(kind='unit', unit=Unit(char_id=n, star=1, equips=[]))
             for n in bench_units]
    slots += [BenchSlot(kind='empty')] * (9 - len(slots))
    gs.observe(gs.bench, BenchView(slots=slots,
                                   capacity=BENCH_CAPACITY_DEFAULT),
               sig=_OBS)
    gs.observe(gs.deployed, DeployedView(front_slots=front_slots,
                                         back_slots=back_slots), sig=_OBS)
    if deploy_cap is not None:
        gs.observe(gs.deploy_cap, deploy_cap, sig=_OBS)
    return gs


def _seed_gs(back_layout: int | None) -> GameState:
    """测试种子:bench 首槽有单位、板面全空 → place_missing 产一条
    bench→front 拖动(与观察链同写入口 gs.observe;back_layout None =
    字段不写 = 未观察)。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    slots = [BenchSlot(kind='unit',
                       unit=Unit(char_id='银狼', star=2, equips=[]))]
    slots += [BenchSlot(kind='empty')] * 8
    gs.observe(gs.bench, BenchView(slots=slots,
                                   capacity=BENCH_CAPACITY_DEFAULT),
               sig=_OBS)
    gs.observe(gs.deployed,
               DeployedView(front_slots=[None] * 4, back_slots=[None] * 6),
               sig=_OBS)
    if back_layout is not None:
        gs.observe(gs.back_layout, back_layout, sig=_OBS)
    return gs


def test_back_slot_count_filled_from_back_layout() -> None:
    """back_layout=8 → 产出动作载荷 back_slot_count == 8(生成期快照),
    且 bench src_slot 为 1 基。"""
    actions = deploy_diff_actions(_seed_gs(8), {'银狼': ('front', 2, None)})
    assert len(actions) == 1
    a = actions[0]
    assert a.src_domain == 'bench' and a.src_slot == 1
    assert a.dst_domain == 'front' and a.dst_slot == 1
    assert a.reason == 'deploy_diff_place'
    assert a.back_slot_count == 8


def test_back_slot_count_default_six_when_unobserved() -> None:
    """back_layout 未观察(None)→ back_slot_count == 6(读口基线缺省)。"""
    actions = deploy_diff_actions(_seed_gs(None), {'银狼': ('front', 2, None)})
    assert len(actions) == 1
    assert actions[0].back_slot_count == 6


# ===== 换星直卖发出点填参(SellDeployed back_slot_count)=====

def _seed_swap_gs(back_layout: int | None) -> GameState:
    """测试种子:板 front 首槽银狼 1 星(target 2 星)+ bench 银狼 2 星
    → 换星直卖分支产 SellDeployed(row='front', slot=1);
    back_layout None = 字段不写 = 未观察。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    slots = [BenchSlot(kind='unit',
                       unit=Unit(char_id='银狼', star=2, equips=[]))]
    slots += [BenchSlot(kind='empty')] * 8
    gs.observe(gs.bench, BenchView(slots=slots,
                                   capacity=BENCH_CAPACITY_DEFAULT),
               sig=_OBS)
    gs.observe(gs.deployed,
               DeployedView(front_slots=[Unit(char_id='银狼', star=1,
                                              equips=[])]
                           + [None] * 3,
                            back_slots=[None] * 6),
               sig=_OBS)
    if back_layout is not None:
        gs.observe(gs.back_layout, back_layout, sig=_OBS)
    return gs


def test_sell_deployed_back_slot_count_filled_from_back_layout() -> None:
    """换星直卖:back_layout=8 → SellDeployed back_slot_count == 8
    (生成期快照,与 MoveUnit 同一读口同一快照)。"""
    actions = deploy_diff_actions(_seed_swap_gs(8),
                                  {'银狼': ('front', 2, None)})
    assert isinstance(actions[0], CwActionSellDeployedParam)
    a = actions[0]
    assert a.row == 'front' and a.slot == 1 and a.reason == 'deploy_star_swap'
    assert a.back_slot_count == 8


def test_sell_deployed_back_slot_count_default_six_when_unobserved() -> None:
    """换星直卖:back_layout 未观察(None)→ back_slot_count == 6
    (读口基线缺省)。"""
    actions = deploy_diff_actions(_seed_swap_gs(None),
                                  {'银狼': ('front', 2, None)})
    assert isinstance(actions[0], CwActionSellDeployedParam)
    assert actions[0].back_slot_count == 6


def test_disembark_extra_emits_1based_bench_dst_slot() -> None:
    """多余者下场(_disembark_extra):bench 首槽占用、第 2 槽空 → 产出
    MoveUnit(dst_domain='bench', dst_slot=2) 1 基槽号。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    slots = [BenchSlot(kind='unit',
                       unit=Unit(char_id='刃', star=1, equips=[]))]
    slots += [BenchSlot(kind='empty')] * 8
    gs.observe(gs.bench, BenchView(slots=slots,
                                   capacity=BENCH_CAPACITY_DEFAULT),
               sig=_OBS)
    gs.observe(gs.deployed,
               DeployedView(front_slots=[Unit(char_id='银狼', star=1,
                                              equips=[]),
                                         Unit(char_id='卡芙卡', star=1,
                                              equips=[]),
                                         None, None],
                            back_slots=[None] * 6),
               sig=_OBS)
    actions = deploy_diff_actions(gs, {'银狼': ('front', 1, None)})
    assert len(actions) == 1
    a = actions[0]
    assert a.src_domain == 'front' and a.src_slot == 2
    assert a.dst_domain == 'bench' and a.dst_slot == 2
    assert a.reason == 'deploy_diff_disembark'


def test_sell_deployed_back_row_emits_row_and_1based_slot() -> None:
    """后排换星直卖:后排第 2 槽 1 星银狼 + bench 2 星银狼 → 产出
    SellDeployed(row='back', slot=2) 排内 1 基槽号。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    slots = [BenchSlot(kind='unit',
                       unit=Unit(char_id='银狼', star=2, equips=[]))]
    slots += [BenchSlot(kind='empty')] * 8
    gs.observe(gs.bench, BenchView(slots=slots,
                                   capacity=BENCH_CAPACITY_DEFAULT),
               sig=_OBS)
    gs.observe(gs.deployed,
               DeployedView(front_slots=[None] * 4,
                            back_slots=[None,
                                        Unit(char_id='银狼', star=1,
                                             equips=[]),
                                        None, None, None, None]),
               sig=_OBS)
    actions = deploy_diff_actions(gs, {'银狼': ('back', 2, None)})
    assert isinstance(actions[0], CwActionSellDeployedParam)
    assert actions[0].row == 'back' and actions[0].slot == 2
    assert actions[0].reason == 'deploy_star_swap'


# ===== 站位守卫(角色只能站一排而目标排是另一排 → 该步不产)=====

def _seed_luanpo_gs(front_slots: list, back_slots: list) -> GameState:
    """测试种子:备战席首槽乱破(注册站位 = 只能站后排)。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    slots = [BenchSlot(kind='unit',
                       unit=Unit(char_id='乱破', star=1, equips=[]))]
    slots += [BenchSlot(kind='empty')] * 8
    gs.observe(gs.bench, BenchView(slots=slots,
                                   capacity=BENCH_CAPACITY_DEFAULT),
               sig=_OBS)
    gs.observe(gs.deployed, DeployedView(front_slots=front_slots,
                                         back_slots=back_slots), sig=_OBS)
    return gs


def test_position_conflict_place_and_misrow_skipped() -> None:
    """乱破只能站后排:目标排是前排时不产上场拖动(留在备战席)、已经在后排时
    不产换排拖动(动作 op 对这种拖动是守卫断言,发出去 = 每次访问失败、连败
    停机);目标排是后排时照常上场。"""
    empty = ([None] * 4, [None] * 6)
    assert deploy_diff_actions(_seed_luanpo_gs(*empty),
                               {'乱破': ('front', 1, None)}) == []

    actions = deploy_diff_actions(_seed_luanpo_gs(*empty),
                                  {'乱破': ('back', 1, None)})
    assert len(actions) == 1 and actions[0].dst_domain == 'back'

    on_back = ([None] * 4, [Unit(char_id='乱破', star=1, equips=[])]
               + [None] * 5)
    assert deploy_diff_actions(_seed_luanpo_gs(*on_back),
                               {'乱破': ('front', 1, None)}) == []


# ===== 上阵已满前置(板满时不产「满员往空格拖」,留多余者下场腾位)=====

def test_place_defers_to_disembark_when_deploy_full() -> None:
    """板满(占用 = 上限,有观察读数)∧ 缺位者在备战席 ∧ 目标排有空格:
    不产「满员往空格拖」(统一拖动 op 构造期拒绝,发出去 = 每次访问失败、
    连败停机);先产多余者下场腾位再上场——动作序 = 下场 → 上场。"""
    gs = _bench_gs(['克拉拉'],
                   [Unit(char_id='银狼', star=1, equips=[]),
                    Unit(char_id='刃', star=1, equips=[]), None, None],
                   [Unit(char_id='卡芙卡', star=1, equips=[])] + [None] * 5,
                   deploy_cap=3)
    actions = deploy_diff_actions(gs, {'银狼': ('front', 1, None),
                                       '刃': ('front', 1, None),
                                       '克拉拉': ('front', 1, None)})
    assert [a.reason for a in actions] == ['deploy_diff_disembark',
                                           'deploy_diff_place']
    assert actions[0].src_domain == 'back' and actions[0].src_slot == 1
    assert actions[0].dst_domain == 'bench' and actions[0].dst_slot == 2
    assert actions[1].src_domain == 'bench' and actions[1].src_slot == 1
    assert actions[1].dst_domain == 'front' and actions[1].dst_slot == 3


def test_place_swap_still_emitted_when_deploy_full() -> None:
    """板满且目标排无空格:与场上角色的对调不受前置影响,照常产出
    (对调不改变上阵人数,统一拖动 op 对它不拦);随后多余者下场。"""
    gs = _bench_gs(['克拉拉'],
                   [Unit(char_id='银狼', star=1, equips=[]),
                    Unit(char_id='刃', star=1, equips=[]),
                    Unit(char_id='卡芙卡', star=1, equips=[]),
                    Unit(char_id='花火', star=1, equips=[])],
                   [None] * 6,
                   deploy_cap=3)
    actions = deploy_diff_actions(gs, {'银狼': ('front', 1, None),
                                       '刃': ('front', 1, None),
                                       '克拉拉': ('front', 1, None)})
    assert [a.reason for a in actions] == ['deploy_diff_place',
                                           'deploy_diff_disembark']
    assert actions[0].src_domain == 'bench' and actions[0].src_slot == 1
    assert actions[0].dst_domain == 'front' and actions[0].dst_slot == 3


def test_place_full_guard_skipped_when_cap_unread() -> None:
    """上限读数没就绪(deploy_cap 无观察读数):板满前置不拦,照常产上场帧
    ——判据与统一拖动 op 的上阵已满闸一致,没读数留给运行那一步。"""
    gs = _bench_gs(['克拉拉'],
                   [Unit(char_id='银狼', star=1, equips=[]),
                    Unit(char_id='刃', star=1, equips=[]), None, None],
                   [Unit(char_id='卡芙卡', star=1, equips=[])] + [None] * 5,
                   deploy_cap=None)
    actions = deploy_diff_actions(gs, {'银狼': ('front', 1, None),
                                       '刃': ('front', 1, None),
                                       '克拉拉': ('front', 1, None)})
    assert actions[0].reason == 'deploy_diff_place'


def test_second_place_waits_for_disembark_when_cap_reached() -> None:
    """同一动作序内占用逐动作推进:第一缺位者占掉最后一个空位后,第二缺位者
    不再产「满员往空格拖」,先等多余者下场腾位再上场——动作序 =
    上场 → 下场 → 上场。"""
    gs = _bench_gs(['佩拉', '三月七'],
                   [Unit(char_id='银狼', star=1, equips=[]),
                    Unit(char_id='刃', star=1, equips=[]),
                    Unit(char_id='卡芙卡', star=1, equips=[]), None],
                   [Unit(char_id='克拉拉', star=1, equips=[]),
                    Unit(char_id='停云', star=1, equips=[]),
                    Unit(char_id='花火', star=1, equips=[]),
                    None, None, None],
                   deploy_cap=7)
    actions = deploy_diff_actions(gs, {'银狼': ('front', 1, None),
                                       '刃': ('front', 1, None),
                                       '卡芙卡': ('front', 1, None),
                                       '克拉拉': ('back', 1, None),
                                       '停云': ('back', 1, None),
                                       '佩拉': ('front', 1, None),
                                       '三月七': ('back', 1, None)})
    assert [a.reason for a in actions] == ['deploy_diff_place',
                                           'deploy_diff_disembark',
                                           'deploy_diff_place']


def test_place_skipped_when_aura_occupancy_full() -> None:
    """光环形态(板面人数未到物理格数,但持有者额外占用使规模占用 = 上限):
    缺位者不产「满员往空格拖」,整帧零动作(解限/腾位归其他步)。"""
    gs = _bench_gs(['佩拉'],
                   [Unit(char_id='银狼', star=1, equips=[]),
                    Unit(char_id='刃', star=1, equips=[]),
                    Unit(char_id='卡芙卡', star=1, equips=[]), None],
                   [Unit(char_id='克拉拉', star=1, equips=[]),
                    Unit(char_id='停云', star=1, equips=[]),
                    None, None, None, None],
                   deploy_cap=6)
    gs.observe(gs.chosen_aura, '高傲巨人', sig=_OBS)
    gs.observe(gs.aura_slot, 1, sig=_OBS)
    actions = deploy_diff_actions(gs, {'银狼': ('front', 1, None),
                                       '刃': ('front', 1, None),
                                       '卡芙卡': ('front', 1, None),
                                       '克拉拉': ('back', 1, None),
                                       '停云': ('back', 1, None),
                                       '佩拉': ('front', 1, None)})
    assert actions == []


def test_disembark_skips_unknown_bench_slot() -> None:
    """备战席占席但身份未知的格(未知格/占位件)不算空位:多余者下场只落
    真空槽,不指到未知格上(动作 op 对未知格是构造期拒绝)。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    slots = [BenchSlot(kind='unknown')] + [BenchSlot(kind='empty')] * 8
    gs.observe(gs.bench, BenchView(slots=slots,
                                   capacity=BENCH_CAPACITY_DEFAULT),
               sig=_OBS)
    gs.observe(gs.deployed,
               DeployedView(front_slots=[Unit(char_id='银狼', star=1,
                                              equips=[]),
                                         Unit(char_id='卡芙卡', star=1,
                                              equips=[]),
                                         None, None],
                            back_slots=[None] * 6),
               sig=_OBS)
    actions = deploy_diff_actions(gs, {'银狼': ('front', 1, None)})
    assert len(actions) == 1
    assert actions[0].src_domain == 'front' and actions[0].src_slot == 2
    assert actions[0].dst_domain == 'bench' and actions[0].dst_slot == 2
