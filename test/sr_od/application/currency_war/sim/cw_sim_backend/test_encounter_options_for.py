"""模拟后端遭遇呈现集:恒两张卡(与实机遭遇画面中央左右各一张一致)。

锁的设计约定:
- 不持卡:两张卡档位不同、按难度升序摆左右,槽位 1–2;档位由传入的随机流定,
  同一条随机流结果可复现;不带随机流 = 取档位全集前两档;
- 持「二极管」:两张卡固定是全集的最低档与最高档。
"""

import random

from sr_od.application.currency_war.sim.cw_sim_backend import (
    encounter_options_for,
)


def test_encounter_presentation_is_two_cards() -> None:
    plain = encounter_options_for([], rng=random.Random(7))
    assert [o.slot for o in plain] == [1, 2]
    assert plain[0].difficulty < plain[1].difficulty
    assert [o.difficulty for o in plain] == [
        o.difficulty for o in encounter_options_for([], rng=random.Random(7))]

    no_rng = encounter_options_for([])
    assert [o.difficulty for o in no_rng] == [1, 2]

    diode = encounter_options_for(['二极管'], rng=random.Random(7))
    assert [o.slot for o in diode] == [1, 2]
    assert [o.difficulty for o in diode] == [1, 4]
