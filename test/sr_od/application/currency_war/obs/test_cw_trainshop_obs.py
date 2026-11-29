"""开拓商店(银轨商店)面板读数层测试(纯函数解析 + 归档帧真读真值)。

锁的设计约定(obs/cw_trainshop_obs.py,读法标定证据帧 =
sr-od-test/screens/货币战争-备战-开拓商店/panel_*_r13、panel_slots_{d,e}_r15):

- 纯函数:名行「名字+行尾标价」拆分 / 属性卡档位后缀「|」→「Ⅰ」读音修复 /
  帕姆「N/500」解析(分母非 500 拒信)/「全部刷新」锚 lcs 判定 / 刷新钮名行
  数字条目标价提取(「1力/次」混合形态);
- 槽带帧真值:mode=slots,定长 4 槽(刷新钮轮转占位——r13 帧槽 1 刷新钮
  kind=refresh 标价 1;r15 两帧四槽全商品、refresh_slot=None),角色卡 SIFT
  身份(faction=注册表首阵营,Momojie 显示名读规范名「开拓者」= 换季改名归一表),
  属性卡 OCR 名(item_type=other),余额 / 帕姆进度实读;
- 展示卡帧真值(首开空池软锁 013105 与恢复态死锁 122630 画面同构):
  mode=showcase、四槽键 None、展示卡 {name 星穹列车,跃迁! cost 0} +
  解锁点击点 (1045,281)、帕姆块缺席 → None;
- 列车改件分型(图标族 TM,2026-11-28 3-6 备战两帧
  panel_slots_{f,g}_trainmod):槽 2 改件卡 item_type=train_mod
  (领航旗帜 / 注册表外超载能源模块同样分对),名行 OCR 照常读名标价;
  分型判据 = 图标族任一模板命中(家族 = 模板目录全集,负样本 = 全
  槽带帧非改件槽零误报)。

真帧测试走 test_context 真实 OCR + SIFT 立绘库(conftest 磁盘 memo 温缓存);
逐帧执行、断言共享(慢计算只算一次)。
"""

from __future__ import annotations

from test.conftest import SrTestContext

from one_dragon.utils import str_utils
from sr_od.application.currency_war.kernel.cw_obs_core import _area_rect
from sr_od.application.currency_war.obs.cw_trainshop_obs import (
    _refresh_cost_from_entries,
    is_refresh_anchor,
    match_train_mod_icon,
    normalize_attr_name,
    parse_pam_text,
    read_pam_progress,
    read_trainshop_balance,
    read_trainshop_frame,
    read_trainshop_panel,
    split_name_cost,
)

_SCREEN: str = '货币战争-备战-开拓商店'


def test_normalize_attr_name() -> None:
    """档位后缀读音修复:|/l/I/1 → Ⅰ(仅 CJK 结尾);英文名与干净名不碰。"""
    assert normalize_attr_name('后台强度|') == '后台强度Ⅰ'
    assert normalize_attr_name('幸运一击率l') == '幸运一击率Ⅰ'
    assert normalize_attr_name('速度增幅I') == '速度增幅Ⅰ'
    assert normalize_attr_name('速度增幅1') == '速度增幅Ⅰ'
    # 末尾重复的档位只留一个(整图识别偶尔把末尾的档位字符读重)
    assert normalize_attr_name('后台强度ⅢⅢ') == '后台强度Ⅲ'
    assert normalize_attr_name('Momojie') == 'Momojie'
    assert normalize_attr_name('三月七') == '三月七'
    assert normalize_attr_name(' 全部刷新 ') == '全部刷新'


def test_split_name_cost() -> None:
    """名行条目拆分:名字拼接(按 x 序)+ 行尾纯数字 = 标价;无数字 → None。"""
    assert split_name_cost([('Momojie', 746), ('50', 863)]) == ('Momojie', 50)
    assert split_name_cost([('三月七', 983), ('15', 1127)]) == ('三月七', 15)
    # 乱序输入按 x 重排(OCR 条目序不保证)
    assert split_name_cost([('15', 1127), ('三月七', 983)]) == ('三月七', 15)
    # 属性卡档位数字尾巴并入名字修复(「后台强度|」x 在标价左侧)
    assert split_name_cost([('后台强度|', 1248), ('15', 1360)]) == ('后台强度Ⅰ', 15)
    assert split_name_cost([('全部刷新', 496)]) == ('全部刷新', None)
    assert split_name_cost([]) == ('', None)


def test_refresh_cost_from_entries() -> None:
    """刷新钮名行标价提取:纯数字条目与「1力/次」混合条目同判;纯文字跳过。"""
    assert _refresh_cost_from_entries([('全部刷新', 496), ('1', 610)]) == 1
    assert _refresh_cost_from_entries([('全部刷新', 496), ('1力/次', 610)]) == 1
    assert _refresh_cost_from_entries([('全部刷新', 496)]) is None
    assert _refresh_cost_from_entries([]) is None


def test_parse_pam_text_guards() -> None:
    """帕姆解析防线:N/500 采信;分母非 500 / 倒挂 / 无斜杠形态拒信不猜。"""
    assert parse_pam_text(['0/500']) == (0, 500)
    assert parse_pam_text(['136/500']) == (136, 500)
    assert parse_pam_text(['帕姆王', '累计消耗解锁', '60/500']) == (60, 500)
    assert parse_pam_text(['60/508']) is None   # 分母误读
    assert parse_pam_text(['600/500']) is None  # 进度越分母
    assert parse_pam_text(['0']) is None        # 无斜杠形态
    assert parse_pam_text([]) is None


def test_refresh_anchor_lcs() -> None:
    """「全部刷新」锚 lcs 判定:全等与轻度误读命中;异词与空不命中。"""
    assert is_refresh_anchor(['全部刷新'])
    assert is_refresh_anchor(['全部刷断'])       # 轻度误读 lcs 3/4 = 0.75
    assert not is_refresh_anchor(['三月七'])
    assert not is_refresh_anchor([''])
    assert not is_refresh_anchor([])


def test_slots_frames_truth(test_context: SrTestContext) -> None:
    """槽带帧真值(三帧):mode=slots + 四槽结构 + 余额 + 帕姆进度实读。

    经认一遍 ``read_trainshop_frame`` 读(它把面板、余额、帕姆王进度三样拼成一份读数,
    给 agent 的整份结果都从它出来);三样的值逐一和真值对。
    帧真值 = 2026-11-21 第十一局归档(013815/015114/021858,人工读数对拍:
    槽 3 三月七→幸运一击率Ⅰ = 一笔 15 价购买后的买一补一,帕姆 0→15;
    帧帕姆 60 对齐玩家卡五档采样 0→15→…→60→110 的第三档)。
    """
    expected = {
        'panel_slots_a_r13': {
            'balance': 20, 'pam': (0, 500),
            'slots': [('refresh', '全部刷新', '?', 1),
                      ('content', '开拓者', '开拓银轨', 50),
                      ('content', '三月七', '开拓银轨', 15),
                      ('content', '后台强度Ⅰ', '?', 15)],
        },
        'panel_slots_b_r13': {
            'balance': 45, 'pam': (15, 500),
            'slots': [('refresh', '全部刷新', '?', 1),
                      ('content', '开拓者', '开拓银轨', 50),
                      ('content', '幸运一击率Ⅰ', '?', 15),
                      ('content', '后台强度Ⅰ', '?', 15)],
        },
        'panel_slots_c_r13': {
            'balance': 80, 'pam': (60, 500),
            'slots': [('refresh', '全部刷新', '?', 1),
                      ('content', '开拓者', '开拓银轨', 50),
                      ('content', '三月七', '开拓银轨', 15),
                      ('content', '后台强度Ⅰ', '?', 15)],
        },
    }
    for frame_name, want in expected.items():
        frame = test_context.load_screen(_SCREEN, frame_name)
        reading = read_trainshop_frame(test_context, frame)
        panel, balance, pam = reading.panel, reading.balance, reading.pam_progress
        assert panel['mode'] == 'slots', frame_name
        assert panel['showcase_card'] is None, frame_name
        assert panel['refresh_slot'] == 1, frame_name
        assert balance == want['balance'], frame_name
        assert pam == want['pam'], frame_name
        cards = panel['shop_cards']
        assert cards is not None and len(cards) == 4, frame_name
        for i, (kind, name, faction, cost) in enumerate(want['slots']):
            entry = cards[i]
            assert entry['kind'] == kind, (frame_name, i)
            card = entry['card']
            assert card is not None, (frame_name, i)
            assert (card['name'], card['faction'], card['cost']) == \
                (name, faction, cost), (frame_name, i)
            assert card['slot'] == i + 1, (frame_name, i)
            assert card['star'] is None, (frame_name, i)
            assert card['trial'] is False, (frame_name, i)
        # 槽位身份双源结构性断言:角色卡 item_type=char,属性/刷新钮 = other
        assert cards[0]['card']['item_type'] == 'other'
        assert cards[1]['card']['item_type'] == 'char'
        assert cards[2]['card']['item_type'] == (
            'char' if cards[2]['card']['name'] == '三月七' else 'other')


def test_full4_slots_frames_truth(test_context: SrTestContext) -> None:
    """四槽全商品帧真值(r15 两帧,第二十四局 1-6 实拍):刷新钮不在场形态。

    mode=slots + refresh_slot=None + 四槽全 content(槽 1 = 角色卡「星期日」,
    槽 2 = 开拓者变体,槽 3/4 = 属性卡)+ 余额/帕姆实读(25→10 / 15→30,
    首购前台强度Ⅰ一笔的对账实录)。锁「槽 1 = 刷新钮」旧锚作废后的槽带
    判定与四商品读卡。
    """
    expected = {
        'panel_slots_d_r15': {
            'balance': 25, 'pam': (15, 500),
            'slots': [('星期日', 35), ('开拓者', 50),
                      ('速度增幅Ⅰ', 15), ('前台强度Ⅰ', 15)],
        },
        'panel_slots_e_r15': {
            'balance': 10, 'pam': (30, 500),
            'slots': [('星期日', 35), ('开拓者', 50),
                      ('速度增幅Ⅰ', 15), ('幸运一击率Ⅰ', 15)],
        },
    }
    for frame_name, want in expected.items():
        frame = test_context.load_screen(_SCREEN, frame_name)
        panel = read_trainshop_panel(test_context, frame)
        assert panel['mode'] == 'slots', frame_name
        assert panel['showcase_card'] is None, frame_name
        assert panel['refresh_slot'] is None, frame_name
        assert read_trainshop_balance(test_context, frame) == want['balance'], \
            frame_name
        assert read_pam_progress(test_context, frame) == want['pam'], frame_name
        cards = panel['shop_cards']
        assert cards is not None and len(cards) == 4, frame_name
        for i, (name, cost) in enumerate(want['slots']):
            entry = cards[i]
            assert entry['kind'] == 'content', (frame_name, i)
            card = entry['card']
            assert card is not None, (frame_name, i)
            assert (card['name'], card['cost']) == (name, cost), \
                (frame_name, i)
            assert card['slot'] == i + 1, (frame_name, i)
        # 槽 2 开拓者变体 = SIFT 角色卡身份(与 r13 同源口径)
        assert cards[1]['card']['item_type'] == 'char', frame_name


def test_showcase_frames_truth(test_context: SrTestContext) -> None:
    """展示卡帧真值(软锁 013105 + 恢复态死锁 122630,画面同构双帧):
    mode=showcase + 四槽键 None + 展示卡读数与解锁点击点 + 帕姆块缺席。"""
    for frame_name in ('panel_showcase_r13', 'panel_showcase_deadlock_r13'):
        frame = test_context.load_screen(_SCREEN, frame_name)
        panel = read_trainshop_panel(test_context, frame)
        assert panel['mode'] == 'showcase', frame_name
        assert panel['shop_cards'] is None, frame_name
        card = panel['showcase_card']
        assert card is not None, frame_name
        assert card['name'] == '星穹列车，跃迁！', frame_name
        assert card['cost'] == 0, frame_name
        assert (card['cx'], card['cy']) == (1045, 281), frame_name
        assert read_trainshop_balance(test_context, frame) == 0, frame_name
        assert read_pam_progress(test_context, frame) is None, frame_name


def test_train_mod_icon_matcher(test_context: SrTestContext) -> None:
    """列车改件图标族分型(纯 CV):模板族在场 + 真值卡命中 + 非改件卡全不命中。

    真值 = 2026-11-28 3-6 备战两帧(fixture panel_slots_{f,g}_trainmod)
    槽 2 改件卡;负样本 = 既有槽带帧全部非改件槽(角色/属性/刷新钮,经
    「商品卡-N」area 取卡 rect,与读层同源不另抄坐标)。
    """
    from sr_od.application.currency_war.obs.cw_trainshop_obs import (
        _get_train_mod_templates,
    )

    templates = _get_train_mod_templates()
    assert templates, '列车改件模板族目录缺失/为空(分型会静默关闭)'

    # 真值:两帧槽 2(领航旗帜 / 超载能源模块,后者为注册表外成员)
    for frame_name in ('panel_slots_f_trainmod', 'panel_slots_g_trainmod'):
        frame = test_context.load_screen(_SCREEN, frame_name)
        rect = _area_rect(test_context, '商品卡-2', _SCREEN)
        assert rect is not None, frame_name
        crop = frame[rect.y1:rect.y2, rect.x1:rect.x2]
        assert match_train_mod_icon(crop), frame_name

    # 负样本:槽带帧全槽(7 帧 ×4 槽,含真值帧的槽 1/3/4)
    negatives = [f'panel_slots_{c}_r13' for c in 'abc'] \
        + ['panel_slots_d_r15', 'panel_slots_e_r15',
           'panel_slots_f_trainmod', 'panel_slots_g_trainmod']
    for frame_name in negatives:
        frame = test_context.load_screen(_SCREEN, frame_name)
        for idx in range(1, 5):
            rect = _area_rect(test_context, f'商品卡-{idx}', _SCREEN)
            assert rect is not None, (frame_name, idx)
            crop = frame[rect.y1:rect.y2, rect.x1:rect.x2]
            is_truth = (frame_name.endswith('trainmod') and idx == 2)
            assert match_train_mod_icon(crop) is is_truth, (frame_name, idx)


def test_trainmod_slots_frames_truth(test_context: SrTestContext) -> None:
    """列车改件卡帧真值(两帧,2026-11-28 3-6 备战实拍):mode=slots +
    槽 2 列车改件卡分型 item_type=train_mod(图标族 TM,不按名字清单——
    槽 2 = 注册表内领航旗帜,后帧同槽换注册表外超载能源模块同样分对)+
    名行 OCR 读名标价;余额 148→48 = 两帧之间买走旗帜(100 一笔)的对账
    实录;槽 3/4 属性卡与刷新钮维持 other。"""
    expected = {
        'panel_slots_f_trainmod': {
            'balance': 148,
            'slots': [None, ('领航旗帜', 100, 'train_mod'),
                      ('后台强度Ⅲ', 50, 'other'), ('后台强度Ⅱ', 30, 'other')],
        },
        'panel_slots_g_trainmod': {
            'balance': 48,
            # 槽 4 的档位后缀是文字识别的盲区:卡面上的「Ⅱ」会被读成「Ⅰ」(一个字符之差)。
            # 真值写卡面上的字,名字按相似度判(见下面的断言);真值还可以由价档表反推
            # (Ⅰ 档恒 15,本槽 30),属决策层交叉核对,不进读层。
            'slots': [None, ('超载能源模块', 160, 'train_mod'),
                      ('后台强度Ⅲ', 50, 'other'), ('后台强度Ⅱ', 30, 'other')],
        },
    }
    for frame_name, want in expected.items():
        frame = test_context.load_screen(_SCREEN, frame_name)
        panel = read_trainshop_panel(test_context, frame)
        assert panel['mode'] == 'slots', frame_name
        assert panel['showcase_card'] is None, frame_name
        assert panel['refresh_slot'] == 1, frame_name
        assert read_trainshop_balance(test_context, frame) == want['balance'], \
            frame_name
        cards = panel['shop_cards']
        assert cards is not None and len(cards) == 4, frame_name
        # 槽 1 = 刷新钮(kind/item_type/cost 结构断言,名行「全部刷新」+ 1 力)
        entry = cards[0]
        assert entry['kind'] == 'refresh', frame_name
        assert entry['card'] is not None and entry['card']['cost'] == 1, \
            frame_name
        for i, want_slot in enumerate(want['slots']):
            entry = cards[i]
            card = entry['card']
            assert card is not None, (frame_name, i)
            if want_slot is None:   # 刷新钮槽已在上方断言
                assert entry['kind'] == 'refresh', (frame_name, i)
                continue
            name, cost, item_type = want_slot
            assert entry['kind'] == 'content', (frame_name, i)
            # 价钱和类型逐字比;名字按和卡面真值的相似度判——档位后缀「Ⅱ」「Ⅰ」
            # 是识别盲区,读差一个字符不算读错。
            assert (card['cost'], card['item_type']) == (cost, item_type), (frame_name, i)
            assert str_utils.find_by_lcs(name, card['name'], percent=0.75), \
                (frame_name, i, card['name'])
            assert card['faction'] == '?', (frame_name, i)


def test_balance_three_digit_frame_truth(test_context: SrTestContext) -> None:
    """三位数余额帧真值(刷新钮在槽 4 的实拍帧):余额 = 330。

    这张帧的余额框里,货币图标紧挨着数字;余额读成别的数(比如把图标读成一个数字)
    时这条会红。
    """
    frame = test_context.load_screen(_SCREEN, 'rail_badge_shop_open_r4')
    assert read_trainshop_balance(test_context, frame) == 330
