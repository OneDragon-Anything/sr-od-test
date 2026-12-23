"""买牌动作 op 的行为测试(文件镜像 cw_op/cw_buy_card_action.py)。

锁的设计约定:
- 参数只带槽位:被买的牌 = 对局状态商店牌面里第 slot 槽的那张,点击点 = 执行环境点表里
  第 slot 槽的点;牌对象自带的 slot 属性(0 或过期)不影响定位;
- 点牌之前的检查:空槽 / 越界 → 构造 op 时抛 ValueError,零点击、不写回执、不上报;提案的 expect 与
  槽里现在的牌不一致 → 守卫断言(分派前拦下);牌面没读进对局状态时,直接调用带原因失败、bot 路径照旧断言;
- 点牌之前还查金币(只读对局状态):金币不够买下这一下要买的牌(备战席满时按总张数算总价)→ 构造 op 时
  抛 ValueError,零点击、不写回执、不上报;牌价没读到(费用记 0 / 徽章失读退回基准价)或金币读数没读到 →
  构造 op 不报、入口带原因失败,零点击、不写回执、不上报;
- 上报清槽:先清被点的那一槽(店里同名牌〔试用版与普通版〕点第 N 槽清第 N 槽);
- 回执自己写:执行完恰一条,店内形态(op = 参数类名、reason = ''、无 detail、
  screen = 开商店),载荷带被买的整张牌——上报已经清掉那一槽,回执里仍有完整的牌、
  费用、注册表名;载荷键集冻结(slot / expect 不进输出);来源名 = op 类名;
- 没有对局上下文 → 入口第一句失败、零点击、不写回执。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.cw_fixture_controller import CwFixtureController
from test.harness.fixture_controller import fast_sleep

from one_dragon.base.geometry.point import Point
from sr_od.application.currency_war.kernel import cw_game_state
from sr_od.application.currency_war.kernel.cw_game_state import (
    BenchSlot,
    BenchView,
    ChannelSig,
    Field,
    ShopCard,
    ShopPayload,
    ShopSlot,
    Unit,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_obs_core import (
    SHOP_SCREEN_NAME,
    area_center,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionBuyCardParam,
)
from sr_od.application.currency_war.obs.cw_observation import (
    COST_SOURCE_ROSTER_FALLBACK,
)
from sr_od.application.currency_war.operations.cw_op import cw_buy_card_action as mod
from sr_od.application.currency_war.operations.cw_op.cw_shop_action_ops import (
    ShopExecEnv,
    ShopVisitLedger,
    guard_proposal_vs_expected,
)
from sr_od.application.currency_war.telemetry.journal_query import row_sig
from sr_od.application.currency_war.telemetry.schema import serialize_action
from sr_od.backend.operation_registry import coerce_params

_OBS = ChannelSig(family='obs', actor='test')
#: 商店牌行五个槽的点击点(执行环境给的点表;第 N 槽 = 第 N 个点)。
_CLICK_PTS: list[Point] = [Point(100 + 50 * i, 200) for i in range(5)]
#: 改前(参数带牌对象时)买牌载荷的键集——读端按键取值,键集不许变。
_PAYLOAD_KEYS: set[str] = {'__type__', 'reason', 'route_tag', 'card', 'cost', 'char_id'}
#: 金币闸用例的两张牌:花火 2 费(判不够)、桂乃芬 1 费(判恰好够)。
_GUI_NAI_FEN: ShopCard = ShopCard(name='桂乃芬', faction='仙舟舰队', cost=1)
_HUA_HUO: ShopCard = ShopCard(name='花火', faction='天才俱乐部', cost=2)
_OTHERS: tuple[str, ...] = ('灵砂', '三月七', '忘归人', '波提欧',
                            '那刻夏', '刻律德菈', '长夜月', '火花')
#: 席满合成买的摆法:备战席 = 1 张桂乃芬一星 + 8 个各不相同的角色;店里槽 1、槽 2 同名 → 一下买 2 张。
_FULL_BENCH: list[BenchSlot] = (
    [BenchSlot(kind='unit', unit=Unit(char_id='桂乃芬', star=1))]
    + [BenchSlot(kind='unit', unit=Unit(char_id=n, star=1)) for n in _OTHERS])


def _make(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
          *, with_match: bool = True, shop_cards: list | None = None,
          ) -> tuple[CwFixtureController, object, object, list]:
    """挂记录控制器与带状态容器的对局对象;商店牌面按 ``shop_cards``(定长五槽)写入。

    返回(控制器, 对局状态, 对局对象, 流水)。``with_match`` 为假时不挂对局(无局)。
    """
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    match = SimpleNamespace(session=SimpleNamespace())
    monkeypatch.setattr(test_context, 'cw_match', match if with_match else None,
                        raising=False)
    gs = game_state_of(match.session) if with_match else None
    if gs is not None:
        gs.observe(gs.bench, BenchView(slots=[BenchSlot()] * 9), sig=_OBS)
        if shop_cards is not None:
            gs.observe(gs.shop, ShopPayload(cards=list(shop_cards)), sig=_OBS)
    journal: list = []
    monkeypatch.setattr(cw_game_state, '_STATE_JOURNAL_SINK', journal.append)
    monkeypatch.setattr(cw_game_state, '_RUN_ID_PROVIDER', lambda: 'run_test_buy_card')
    return ctrl, gs, match, journal


def _env(test_context: SrTestContext, match: object, gs: object) -> ShopExecEnv:
    """商店执行环境:宿主只要能拿到控制器(动作 op 经 ``env.op.ctx`` 点)。"""
    return ShopExecEnv(op=SimpleNamespace(ctx=test_context), match=match, config=None,
                       click_pts=list(_CLICK_PTS), level_btn=Point(300, 900),
                       refresh_btn=Point(1500, 900), ledger=ShopVisitLedger(),
                       state=gs, executor=None)


def _op(test_context: SrTestContext, match: object, gs: object,
        param: CwActionBuyCardParam) -> mod.CwActionBuyCardOp:
    return mod.CwActionBuyCardOp(test_context, param, _env(test_context, match, gs))


def test_buys_by_slot_and_writes_one_receipt_with_full_card(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """买第 2 槽:点第 2 槽的点击点;上报清掉第 2 槽;回执恰一条、仍带完整的牌、费用、
    注册表名,键集冻结;来源名 = op 类名。"""
    card = ShopCard(name='桂乃芬', faction='仙舟舰队', cost=1)
    ctrl, gs, match, journal = _make(
        test_context, monkeypatch,
        shop_cards=[ShopSlot(kind='empty'), ShopSlot(kind='content', card=card)])
    param = CwActionBuyCardParam(slot=2, reason='p2_core', expect='桂乃芬')
    op = _op(test_context, match, gs, param)
    journal.clear()   # 种子观察行不算动作 op 的写入

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    assert [(int(p.x), int(p.y)) for p in ctrl.recorded_clicks] == [(150, 200)]
    assert gs.shop.value.cards[1].kind == 'empty', '被点的那一槽清掉'
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1, receipts
    row = receipts[0]
    assert (row['op'], row['reason'], row['screen']) == (
        'CwActionBuyCardParam', '', SHOP_SCREEN_NAME)
    assert 'detail' not in row
    payload = row['action']
    assert set(payload) == _PAYLOAD_KEYS, payload
    assert payload['card']['name'] == '桂乃芬' and payload['cost'] == 1
    assert payload['char_id'], '注册表名读得到'
    assert payload == serialize_action(param, card=card)
    assert [row_sig(r)['actor'] for r in journal
            if r.get('field') == 'receipts'] == ['CwActionBuyCardOp']


@pytest.mark.parametrize(('slot', 'word'), [
    (3, '是空槽,没有可买的牌'),
    (0, '槽位越界:slot=0'),
    (6, '槽位越界:slot=6'),
], ids=['空槽3', '越界0', '越界6'])
def test_empty_or_out_of_range_slot_rejected_at_construction(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        slot: int, word: str) -> None:
    """空槽(3)、越界(0、6):构造 op 时抛 ValueError(拒绝文案按原因分句),零点击、
    不写回执、不上报。"""
    ctrl, gs, match, journal = _make(
        test_context, monkeypatch,
        shop_cards=[ShopSlot(kind='content',
                             card=ShopCard(name='桂乃芬', cost=1))]
        + [ShopSlot(kind='empty')] * 4)
    journal.clear()
    with pytest.raises(ValueError, match=word):
        _op(test_context, match, gs, CwActionBuyCardParam(slot=slot))
    assert ctrl.recorded_clicks == []
    assert list(gs.receipts.value or []) == []
    assert [r for r in journal if r.get('row') == 'write'] == []


def test_unknown_slot_rejected_at_construction_without_force_param(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """认不出的槽(2):构造 op 时抛 ValueError,文案写明买牌没有强制参数;零点击、
    不写回执、不上报。"""
    ctrl, gs, match, journal = _make(
        test_context, monkeypatch,
        shop_cards=[ShopSlot(kind='content',
                             card=ShopCard(name='桂乃芬', cost=1)),
                    ShopSlot(kind='unknown'), ShopSlot(kind='empty'),
                    ShopSlot(kind='empty'), ShopSlot(kind='empty')])
    journal.clear()
    with pytest.raises(ValueError, match='的牌认不出.*买牌没有强制参数'):
        _op(test_context, match, gs, CwActionBuyCardParam(slot=2))
    assert ctrl.recorded_clicks == []
    assert list(gs.receipts.value or []) == []
    assert [r for r in journal if r.get('row') == 'write'] == []


def test_shop_cards_not_loaded_fails_with_reason_only_on_direct_call(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """牌面没读进对局状态就调买牌 op:直接调用(不传执行环境)时构造不报错、run 回带原因的失败,
    零点击零回执;带执行环境(bot 的商店循环那一路)时 run 照旧抛 AssertionError
    (出处:skills/sr-od-dev-currency-war/references/flow/action-op.md §1「校验落点契约」)。"""
    ctrl, gs, match, journal = _make(test_context, monkeypatch)
    op = mod.CwActionBuyCardOp(test_context, CwActionBuyCardParam(slot=1))
    journal.clear()

    with fast_sleep(op):
        result = op.run()

    assert not result.is_success and '商店牌面没读到' in (result.status or '')
    assert ctrl.recorded_clicks == []
    assert list(gs.receipts.value or []) == []
    assert [r for r in journal if r.get('row') == 'write'] == []

    bot_op = _op(test_context, match, gs, CwActionBuyCardParam(slot=1))
    with fast_sleep(bot_op), pytest.raises(AssertionError, match='没有可买的牌'):
        bot_op.run()


def test_expect_mismatch_is_blocked_before_dispatch(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """提案的 expect 与槽里现在的牌不一致(刷新后仍按旧帧买):分派前守卫断言;
    expect 为空 = 不校验;expect 与槽里的牌一致 = 放行。"""
    _ctrl, gs, _match, _journal = _make(
        test_context, monkeypatch,
        shop_cards=[ShopSlot(kind='content', card=ShopCard(name='桂乃芬', cost=1))])
    with pytest.raises(AssertionError, match='过期提案'):
        guard_proposal_vs_expected(
            CwActionBuyCardParam(slot=1, expect='灵砂'), gs)
    guard_proposal_vs_expected(CwActionBuyCardParam(slot=1), gs)
    guard_proposal_vs_expected(
        CwActionBuyCardParam(slot=1, expect='桂乃芬'), gs)


def test_position_wins_over_stale_card_slot_attribute(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """容器牌自带的 slot 属性是 0 或过期值:定位仍按位置——买第 2 槽就点第 2 槽、清第 2 槽。"""
    stale = ShopCard(name='桂乃芬', cost=1, slot=5)
    other = ShopCard(name='灵砂', cost=1, slot=0)
    ctrl, gs, match, _journal = _make(
        test_context, monkeypatch,
        shop_cards=[ShopSlot(kind='content', card=other),
                    ShopSlot(kind='content', card=stale)])
    op = _op(test_context, match, gs, CwActionBuyCardParam(slot=2))

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    assert [(int(p.x), int(p.y)) for p in ctrl.recorded_clicks] == [(150, 200)]
    cards = gs.shop.value.cards
    assert cards[0].card is other and cards[1].kind == 'empty'


def test_same_name_cards_clear_the_clicked_slot(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """店里同名牌(普通版与试用版):点第 5 槽就清第 5 槽,第 2 槽的同名牌留着。"""
    normal = ShopCard(name='黑天鹅', faction='仙舟舰队', cost=1)
    trial = ShopCard(name='黑天鹅', faction='仙舟舰队', cost=1, trial=True)
    ctrl, gs, match, _journal = _make(
        test_context, monkeypatch,
        shop_cards=[ShopSlot(kind='empty'),
                    ShopSlot(kind='content', card=normal),
                    ShopSlot(kind='empty'), ShopSlot(kind='empty'),
                    ShopSlot(kind='content', card=trial)])
    op = _op(test_context, match, gs, CwActionBuyCardParam(slot=5))

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    assert [(int(p.x), int(p.y)) for p in ctrl.recorded_clicks] == [(300, 200)]
    cards = gs.shop.value.cards
    assert cards[4].kind == 'empty'
    assert cards[1].kind == 'content' and cards[1].card is normal


def test_no_match_context_fails_before_clicking(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文(无局):入口第一句失败,零点击、不写回执。"""
    ctrl, _gs, match, _journal = _make(test_context, monkeypatch, with_match=False)
    op = _op(test_context, match, None, CwActionBuyCardParam(slot=1))

    with fast_sleep(op):
        result = op.run()

    assert not result.is_success
    assert '没有对局上下文' in (result.status or '')
    assert ctrl.recorded_clicks == []


def test_direct_call_without_env_takes_point_from_screen_archive(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """直调(不传执行环境):点击点 = 画面档「商店牌-2」中心(开商店画面档);参数经规整入口
    从字典构造;回执恰一条、带完整的牌;不记访问账。"""
    param = coerce_params(mod.CwActionBuyCardOp, {'param': {'slot': 2}})['param']
    assert isinstance(param, CwActionBuyCardParam) and param.slot == 2
    card = ShopCard(name='桂乃芬', faction='仙舟舰队', cost=1)
    ctrl, gs, _match, _journal = _make(
        test_context, monkeypatch,
        shop_cards=[ShopSlot(kind='empty'), ShopSlot(kind='content', card=card)])
    op = mod.CwActionBuyCardOp(test_context, param)

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    pt = area_center(test_context, '商店牌-2', SHOP_SCREEN_NAME)
    assert [(int(p.x), int(p.y)) for p in ctrl.recorded_clicks] == [(int(pt.x), int(pt.y))]
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1 and receipts[0]['action']['card']['name'] == '桂乃芬'


def _seed(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch, *,
          cards: list[ShopSlot], gold: int | None = None, gold_unread: bool = False,
          bench: list[BenchSlot] | None = None
          ) -> tuple[CwFixtureController, object, object, list]:
    """摆好金币闸要读的对局状态再清流水:金币按 ``gold``(整字段置失读用 ``gold_unread``,
    ``observe`` 不收空值,失读走裸替换),备战席按 ``bench``(不摆 = 九空槽)。"""
    ctrl, gs, match, journal = _make(test_context, monkeypatch, shop_cards=cards)
    if bench is not None:
        gs.observe(gs.bench, BenchView(slots=list(bench)), sig=_OBS)
    if gold is not None:
        gs.observe(gs.gold, gold, sig=_OBS)
    if gold_unread:
        gs.gold = Field()
    journal.clear()   # 种子观察行不算动作 op 的写入
    return ctrl, gs, match, journal


def _write_fields(journal: list) -> list:
    """流水里的写入行字段名(空 = 动作 op 零状态写)。"""
    return [r.get('field') for r in journal if r.get('row') == 'write']


def _one_card(card: ShopCard) -> list[ShopSlot]:
    """单牌牌面:槽 1 = 这张牌,其余四槽空。"""
    return [ShopSlot(kind='content', card=card)] + [ShopSlot(kind='empty')] * 4


def _bench_occ(gs: object) -> int:
    """备战席占用数(BenchView 槽 kind ≠ empty 的槽数)。"""
    view = gs.bench.value
    return sum(1 for s in view.slots if s.kind != 'empty') if view is not None else 0


@pytest.mark.parametrize('gold', [1, 0])
def test_buy_without_enough_gold_rejected_at_construction(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch, gold: int) -> None:
    """对局状态里的金币不到牌价:构造 op 时抛 ValueError,话里带金币数和牌价;零点击、不写回执、
    金币不变(不写负数)、流水零写入行(不落位、不清槽)。"""
    ctrl, gs, match, journal = _seed(test_context, monkeypatch, gold=gold,
                                     cards=_one_card(_HUA_HUO))

    with pytest.raises(ValueError, match=f'金币 {gold} 不足以支付牌价 2'):
        _op(test_context, match, gs, CwActionBuyCardParam(slot=1))

    assert ctrl.recorded_clicks == []
    assert list(gs.receipts.value or []) == []
    assert gs.gold.value == gold
    assert _write_fields(journal) == []
    assert _bench_occ(gs) == 0 and gs.shop.value.cards[0].kind == 'content'


@pytest.mark.parametrize(('gold', 'card'), [(2, _HUA_HUO), (1, _GUI_NAI_FEN)],
                         ids=['2金币买2费', '1金币买1费'])
def test_buy_with_enough_gold_passes(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        gold: int, card: ShopCard) -> None:
    """金币不少于牌价(恰好够):放行;点 1 下,金币扣到 0,回执 1 条。"""
    ctrl, gs, match, _journal = _seed(test_context, monkeypatch, gold=gold,
                                      cards=_one_card(card))
    op = _op(test_context, match, gs, CwActionBuyCardParam(slot=1))

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    assert len(ctrl.recorded_clicks) == 1 and gs.gold.value == 0
    assert len(list(gs.receipts.value or [])) == 1


@pytest.mark.parametrize(('gold', 'rejected'), [(1, True), (2, False)],
                         ids=['金币1不够2张', '金币2够2张'])
def test_buy_on_full_bench_charged_by_count(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        gold: int, rejected: bool) -> None:
    """备战席满、这一下要买 2 张:金币按 2 张的总价判。手里 1(单看单价够)= 构造 op 时抛 ValueError,
    话里带总价和「× 2 张」;手里 2 = 放行,点 1 下,金币扣到 0,回执写买进 2 张。"""
    ctrl, gs, match, _journal = _seed(
        test_context, monkeypatch, gold=gold, bench=_FULL_BENCH,
        cards=[ShopSlot(kind='content', card=ShopCard(name='桂乃芬', cost=1)),
               ShopSlot(kind='content', card=ShopCard(name='桂乃芬', cost=1))]
        + [ShopSlot(kind='empty')] * 3)
    param = CwActionBuyCardParam(slot=1)

    if rejected:
        with pytest.raises(ValueError,
                           match='金币 1 不足以支付牌价 2.*单价 1 × 2 张'):
            _op(test_context, match, gs, param)
        assert ctrl.recorded_clicks == [] and gs.gold.value == 1
        return
    op = _op(test_context, match, gs, param)
    with fast_sleep(op):
        result = op.run()
    assert result.is_success and '×2' in result.status
    assert len(ctrl.recorded_clicks) == 1 and gs.gold.value == 0


@pytest.mark.parametrize(('card', 'gold'), [
    (ShopCard(name='', faction='?', cost=0,
              cost_source=COST_SOURCE_ROSTER_FALLBACK), 2),
    (ShopCard(name='桂乃芬', faction='仙舟舰队', cost=1,
              cost_source=COST_SOURCE_ROSTER_FALLBACK), 2),
    (ShopCard(name='桂乃芬', faction='仙舟舰队', cost=0, cost_source='roster'), 2),
    (ShopCard(name='桂乃芬', faction='仙舟舰队', cost=1,
              cost_source=COST_SOURCE_ROSTER_FALLBACK), 0),
], ids=['费用记0且徽章失读', '徽章失读退基准价', '费用记0且信源查表', '徽章失读退基准价手里0'])
def test_buy_with_unread_cost_fails_before_clicking(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        card: ShopCard, gold: int) -> None:
    """牌价没读到(对局状态里的两种形态):构造 op 不报;跑完带原因失败,零点击、流水零写入行、不写回执。
    末项手里 0、基准价 1:构造期对「徽章失读退基准价」这一形态让开,不靠手里金币够的巧合。"""
    ctrl, gs, match, journal = _seed(test_context, monkeypatch, gold=gold,
                                     cards=_one_card(card))
    op = _op(test_context, match, gs, CwActionBuyCardParam(slot=1))   # 构造期不报

    with fast_sleep(op):
        result = op.run()

    assert not result.is_success and '牌价没读到' in (result.status or '')
    assert ctrl.recorded_clicks == [] and _write_fields(journal) == []
    assert list(gs.receipts.value or []) == []


def test_buy_with_unread_gold_fails_before_clicking(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """金币读数没读到:构造 op 不报;跑完带原因失败,零点击、流水零写入行、不写回执。"""
    ctrl, gs, match, journal = _seed(test_context, monkeypatch, gold_unread=True,
                                     cards=_one_card(_GUI_NAI_FEN))
    op = _op(test_context, match, gs, CwActionBuyCardParam(slot=1))   # 构造期不报

    with fast_sleep(op):
        result = op.run()

    assert not result.is_success and '金币读数没读到' in (result.status or '')
    assert ctrl.recorded_clicks == [] and _write_fields(journal) == []
    assert list(gs.receipts.value or []) == []


@pytest.mark.parametrize('card', [
    ShopCard(name='黑天鹅', faction='梦境交织', cost=1, trial=True),
    ShopCard(name='桂乃芬', faction='仙舟舰队', cost=1, cost_source='roster'),
], ids=['试用牌照常按标价', '模拟局发的牌'])
def test_buy_passes_when_cost_is_not_unread(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        card: ShopCard) -> None:
    """试用牌的牌价就是标价,不是 0;模拟局发的牌信源是 roster。两种都不算牌价没读到,
    手里金币恰好等于牌价时放行:点 1 下,金币扣到 0。"""
    ctrl, gs, match, _journal = _seed(test_context, monkeypatch, gold=1,
                                      cards=_one_card(card))
    op = _op(test_context, match, gs, CwActionBuyCardParam(slot=1))

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    assert len(ctrl.recorded_clicks) == 1 and gs.gold.value == 0
