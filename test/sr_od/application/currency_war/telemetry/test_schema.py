"""动作序列化测试(文件镜像 telemetry/schema.py 的 ``serialize_action``)。

锁的设计约定:
- 买牌参数只带槽位:带牌快照时,输出的键集与参数槽位化之前一致
  (``card`` / ``cost`` / ``char_id`` / ``reason`` / ``route_tag`` / ``__type__``),
  ``slot``、``expect`` 不进输出——读端按键取值,多一个键就是一处可见差异;
- 没给牌快照时 ``card`` 留空字典、``cost`` 记 0、``char_id`` 记空串(诚实留空,不猜)。
"""

from __future__ import annotations

from sr_od.application.currency_war.kernel.cw_game_state import ShopCard
from sr_od.application.currency_war.kernel.cw_vocab import CwActionBuyCardParam
from sr_od.application.currency_war.telemetry.schema import serialize_action

_BUY_KEYS: set[str] = {'__type__', 'reason', 'route_tag', 'card', 'cost', 'char_id'}


def test_buy_card_with_snapshot_keeps_the_old_key_set() -> None:
    """带牌快照:键集不变,牌、费用、注册表名都在;slot 与 expect 不进输出。"""
    card = ShopCard(name='桂乃芬', faction='仙舟舰队', cost=1)
    d = serialize_action(
        CwActionBuyCardParam(slot=2, reason='p2_core', expect='桂乃芬'), card=card)
    assert set(d) == _BUY_KEYS, d
    assert d['__type__'] == 'CwActionBuyCardParam' and d['reason'] == 'p2_core'
    assert d['card']['name'] == '桂乃芬' and d['cost'] == 1
    assert d['char_id'], '注册表名读得到'


def test_buy_card_without_snapshot_leaves_card_empty() -> None:
    """没给牌快照:card 空字典、cost 0、char_id 空串,键集不变。"""
    d = serialize_action(CwActionBuyCardParam(slot=2))
    assert set(d) == _BUY_KEYS, d
    assert d['card'] == {} and d['cost'] == 0 and d['char_id'] == ''
