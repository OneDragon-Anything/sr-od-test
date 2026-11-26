"""穿戴装备小图标读链（``cw_equipment.read_equipped_below``）回归。

锁的设计约定（流程与判据见 src ``cw_equipment.py``「穿戴装备识别」块注释）。一张样本一测：整帧按排各识别一次、
逐槽断言，没列出的槽位都必须不在返回里（读空）。

- 干净图标：第一读直接读出名字——前排 1 件与 2 件（``equipped_front_one_and_two_badge`` 的 F1、F4 左件）、
  后排 1 件两个位置（``equipped_back_one``）。
- 数字旁补读：图标左下角叠着数量数字时，把数字框排除后重比，读出名字（``…two_badge`` 的 F4 右件）。
- 低分名字：第一读峰分不到可信线的位置报 ``EQUIP_UNKNOWN``（``equipped_low_score_unknown`` 的 F4，卡片带高亮框）。
- 看不清：认出火光却读不全的格子整格报 ``EQUIP_UNKNOWN``（``equipped_flame_unclear`` 的后排 3 号位）。

真值来源：四个实机对局的备战画面（截图文件名时间 ``20261118_035012`` / ``20261123_131741`` / ``20261123_155407`` /
``20261125_200121``），逐槽看图核对。

模板从主仓 ``assets/template/currency_war/equip_plaza`` 现读并按下方写死的已入库名单过滤——目录里可能有他批在飞件，
否定断言（没列出的槽位不在返回里）对每张模板都敏感。缺样本 / 缺模板 → skip。
"""
from __future__ import annotations

from functools import cache
from pathlib import Path

import pytest
import yaml

from one_dragon.base.geometry.rectangle import Rect
from one_dragon.utils import cv2_utils
from one_dragon.utils.file_utils import get_project_root
from sr_od.application.currency_war.obs import cw_equipment as ce
from sr_od.application.currency_war.obs.cw_identity_obs import avatar_to_below

_SCREEN_NAME = '货币战争-备战'
_SCREEN_DIR = '货币战争-备战'

#: 已入库模板名单 = ``git -c core.quotepath=false ls-files assets/template/currency_war/equip_plaza``。
#: 后续入库的模板要补进来。
_TRACKED_TMPL: tuple[str, ...] = (
    '以太钻头', '信心注入器', '光能电池', '光能盾牌', '光速螺旋桨', '冷笑话引擎', '击破星徽', '动能激发剑',
    '反卫星狙击枪', '反重力皮靴', '和平手枪', '垃圾袋', '天基轨道炮', '幸运星', '很硬的甲', '战场进化手册',
    '折叠小刀', '持续伤害星徽', '掩体生成枪', '斩首行动', '星间旅人星徽', '杀红眼', '欢愉星徽', '武器大师',
    '永动机', '治疗星徽', '流星飞翼', '火力风暴潮', '热血沸腾拳', '物质分解液', '生命之环', '生命之花',
    '电磁弹射器', '痛觉阻断芯片', '碎星斩舰刀', '红钻', '绝对热量', '群攻星徽', '胜利之旗', '能量星徽',
    '蓄能帆', '蓝钻', '虫洞掘进钻头', '行星钻地弹', '财富宝钻', '轮滑鞋', '追击星徽', '追逐星辰',
    '量产型装甲', '闪光手榴弹', '随便骰子', '高周波电锯',
)

#: 样本 → (后排槽数, 期望读数, 是否把整帧全部槽位都读一遍)。槽位键:``F2`` = 前排 2 号位,``B3`` = 后排 3 号位。
#: 整帧全读的样本同时断言「没列出的槽位都不在返回里」(读空);其余样本只读断言到的槽位——整帧模板匹配贵,
#: 读空的断言由一张样本承担就够。
_EXPECT: dict[str, tuple[int, dict[str, list[str]], bool]] = {
    'equipped_front_one_and_two_badge': (6, {'F1': ['和平手枪'], 'F4': ['幸运星', '火力风暴潮']}, True),
    'equipped_back_one': (6, {'B2': ['光能电池'], 'B3': ['量产型装甲']}, False),
    'equipped_low_score_unknown': (7, {'F1': ['折叠小刀'], 'F4': [ce.EQUIP_UNKNOWN]}, False),
    'equipped_flame_unclear': (6, {'F4': ['火力风暴潮'], 'B3': [ce.EQUIP_UNKNOWN]}, False),
}


def _screens_dir() -> Path:
    return get_project_root() / 'sr-od-test' / 'screens' / _SCREEN_DIR


def _load(name: str) -> object | None:
    for suffix in ('.webp', '.png'):
        f = _screens_dir() / f'{name}{suffix}'
        if f.is_file():
            return cv2_utils.read_image(str(f))
    return None


@pytest.fixture(scope='module')
def tmpl_grays() -> dict[str, object]:
    """模板的解码 + 灰度转换整模块只做一次,全部样本共用。"""
    base = get_project_root() / 'assets' / 'template' / 'currency_war' / 'equip_plaza'
    if not base.is_dir():
        pytest.skip('装备模板目录缺失')
    grays = ce.load_equip_tm_grays(base)
    return {n: g for n, g in grays.items() if n in _TRACKED_TMPL}


@pytest.fixture(autouse=True)
def _stub_cw_io(monkeypatch: pytest.MonkeyPatch) -> None:
    """读链只记日志 / 截图名;打桩保证测试零真实副作用。"""
    monkeypatch.setattr(ce, 'cw_log', lambda *args, **kwargs: None)
    monkeypatch.setattr(ce, 'cw_shot', lambda image, name: name)


@cache
def _avatar_rects() -> dict[str, Rect]:
    """画面档里备战画面全部槽位头像的 rect(合并缓存整份只解析一次)。"""
    merged = get_project_root() / 'assets' / 'game_data' / 'screen_info' / '_od_merged.yml'
    data = yaml.safe_load(merged.read_text(encoding='utf-8'))
    screen = next(s for s in data if s.get('screen_name') == _SCREEN_NAME)
    return {a['area_name']: Rect(*a['pc_rect']) for a in screen['area_list'] if 'pc_rect' in a}


def _row_of(prefix: str, count: int) -> tuple[str, dict[int, Rect]]:
    """一排的槽位键前缀(F / B)与各槽位的 below-avatar 搜索区(头像 rect → ``avatar_to_below``),后者键 = 槽位序号。"""
    areas = _avatar_rects()
    row_key = 'F' if prefix == '前排' else 'B'
    return row_key, {i: avatar_to_below(areas[f'{prefix}-{i}']) for i in range(1, count + 1)}


@pytest.mark.parametrize('name', sorted(_EXPECT))
def test_read_equipped_below(name: str, tmpl_grays: dict[str, object]) -> None:
    img = _load(name)
    if img is None:
        pytest.skip(f'样本缺失 {name}')
    back_n, expect, read_all = _EXPECT[name]
    rows = (('前排', 4), ('后排' if back_n == 6 else f'后排{back_n}槽', back_n))
    out: dict[str, list[str]] = {}
    for prefix, count in rows:
        row_key, rects = _row_of(prefix, count)
        if not read_all:
            rects = {i: rect for i, rect in rects.items() if f'{row_key}{i}' in expect}
        equipped = ce.read_equipped_below(img, tmpl_grays, list(rects.items()), icon_top_y=ce.equip_icon_top_y(prefix))
        out.update({f'{row_key}{idx}': equips for idx, equips in equipped.items()})
    assert out == expect, name
