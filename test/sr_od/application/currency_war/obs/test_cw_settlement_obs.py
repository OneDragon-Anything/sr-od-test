"""结算屏胜负标识解析(``parse_settlement_verdict`` 三态 + ``parse_settlement_won`` 委托等价)。

锁的设计约定(标定依据见 src cw_settlement_obs.py ``parse_settlement_verdict`` docstring):
- 标题词 → 三态:挑战成功→win / 挑战失败→failed / 挑战结束→ended;三词皆无→None(不冒认)。
- 判定走全等子串不走 LCS 相似:兄弟词(成功/结束/失败 两两共享「挑战」前缀)不得互串——
  这是画面档标题 area 曾因默认 lcs 0.5 放行兄弟词的同一缺陷,解析这一侧以子串全等锁死。

- ``parse_settlement_won`` 委托后行为等价:win→True、failed→False、ended→None(非 killed,
  交进度符号分支);标题词全缺时进度符号分支照常。

认一遍 ``read_settlement_frame`` 在归档帧上的读数(文件末尾);帧级真 OCR 三态复放住
``operations/cw_screen/test_cw_screen_settlement_observer.py``(area 命中组合 + 观察器给 agent 的胜负)。

结算屏金存量稳定门(``read_settle_gold_opt``)重读帧剧本测试(同值采信 / 首读失败补采 /
帧间在动取末帧):

锁的设计约定(契约正文 = src cw_settlement_obs.py ``read_settle_gold_opt`` /
``_read_settle_gold_gated`` docstring;docs/develop/sr_od/application/currency_war/screens/
battle_wait.md 结算金读链句):

- 首读失败(渲染未就绪形态)→ 隔 ``SETTLE_GOLD_INTERVAL_S`` 补采一帧;读到 → 继续走帧间
  稳定轮询;仍失败 → None,不再轮询;
- 帧间**同值** → 采信、零告警;帧间在动 → 补采到同值或 ``SETTLE_GOLD_MAX_POLLS`` 上限,
  取**末帧** + warning(不静默)——首读旧值不得被采信;
- **重读帧必须真送进读链,且每次睡都换来一次真读**:控制器截图口返回 ``(时刻, 帧)`` 元组,
  读链要收到帧本身——门把元组当帧传读链时,读链切片异常被门的 ``except Exception`` 吞成
  「补采不可得」:首读失败形态恒返 None(胜局金读数全灭),首读成功形态白睡且门失效。
  本文件用哨兵帧直证 + 睡眠计数对账;
- 重读不可得(截图口抛异常 / 帧为 None)→ 保留已读值,读链只被首读调用,零告警。

金门被测 = 纯逻辑门(经公开入口 ``read_settle_gold_opt``):读链 ``_read_settle_gold_once``
与截图口打桩成剧本,不读真图。
"""
from __future__ import annotations

import types

import numpy as np
import pytest
from test.conftest import SrTestContext

import sr_od.application.currency_war.obs.cw_settlement_obs as mod
from sr_od.application.currency_war.obs.cw_settlement_obs import (
    SETTLE_VERDICT_ENDED,
    SETTLE_VERDICT_FAILED,
    SETTLE_VERDICT_WIN,
    parse_settlement_verdict,
    parse_settlement_won,
    read_settle_gold_opt,
)


@pytest.mark.parametrize(('texts', 'expected'), [
    (['挑战成功', '1-3X点', '战斗', '继续挑战'], SETTLE_VERDICT_WIN),
    # 标题与节点类型粘连成一个 token(实跑形态)仍按子串命中
    (['挑战成功战斗', '小队生命值82i'], SETTLE_VERDICT_WIN),
    (['挑战失败', '小队生命值0', '下一步'], SETTLE_VERDICT_FAILED),
    (['挑战结束', '1-9', '首领', '小队生命值1i', '继续挑战'], SETTLE_VERDICT_ENDED),
    (['挑战结束', '2-2战斗', '挑战进度', '-22', '前往结算'], SETTLE_VERDICT_ENDED),
    # 标题词全缺 → None(不冒认任何一态)
    ([], None),
    (['小队生命值79i', '获得金币总览', '继续挑战'], None),
])
def test_verdict_three_states(texts: list[str], expected: str | None) -> None:
    """标题词 → 三态 / 全缺 → None。"""
    assert parse_settlement_verdict(texts) == expected


def test_won_delegates_to_verdict_without_changing_killed_semantics() -> None:
    """``parse_settlement_won`` 委托后 killed 语义等价:win→True / failed→False /
    ended→None(非 killed)/ 标题词全缺走进度符号分支。"""
    assert parse_settlement_won(['挑战成功', '继续挑战']) is True
    assert parse_settlement_won(['挑战失败', '下一步']) is False
    # 「挑战结束」含平局式结束,不得判成输(ended → None)
    assert parse_settlement_won(['挑战结束', '继续挑战']) is None
    # 标题词全缺时进度符号分支照常:负 → 输,正 → 赢,无进度 → None
    assert parse_settlement_won(['挑战进度', '-22']) is False
    assert parse_settlement_won(['挑战进度', '+2']) is True
    assert parse_settlement_won(['小队生命值79i']) is None


# ===== 结算屏金存量稳定门 =====

#: 调用方传入的首帧(可切片即可;读链替身对首帧同样做切片)
_FRAME1: np.ndarray = np.ones((4, 4, 3), dtype=np.uint8)
#: 重读帧哨兵(可切片的帧数组):读链必须收到它本身,不是 ``(时刻, 帧)`` 元组。
_FRAME2: np.ndarray = np.zeros((4, 4, 3), dtype=np.uint8)


def _settle_gold_env(monkeypatch: pytest.MonkeyPatch, shot, readings: list[int | None],
                     ) -> tuple[types.SimpleNamespace, list, list, list[float], list]:
    """结算金稳定门夹具。``shot`` = 截图口剧本(截图返回值,或要抛的异常实例);
    ``readings`` = 读链替身按调用序返回的值(首读在内)。返回 (假 ctx, 读链收到的
    screen 列表〔首读在内〕, 睡眠时长列表, warning 捕获列表)。"""
    got: list = []
    sleeps: list[float] = []
    warnings: list = []
    it = iter(readings)

    def fake_screenshot():
        if isinstance(shot, Exception):
            raise shot
        return shot

    def fake_read_once(ctx, screen):
        screen[0:1, 0:1]   # 真读链第一步就是切片裁区域:元组在此抛 TypeError(与生产同形)
        got.append(screen)
        return next(it)

    monkeypatch.setattr(mod, '_read_settle_gold_once', fake_read_once)
    # log.warning(格式串, *插值) 是惰性格式化:替身收全部位置参数,不真格式化
    monkeypatch.setattr(mod, 'log', types.SimpleNamespace(warning=lambda *a: warnings.append(a)))
    # 模块级 ``time`` 引用即全局 time 模块:桩 sleep 为计数,测试零真睡
    monkeypatch.setattr(mod.time, 'sleep', lambda s: sleeps.append(s))
    ctrl = types.SimpleNamespace(screenshot=fake_screenshot)
    return types.SimpleNamespace(controller=ctrl), got, sleeps, warnings


@pytest.mark.parametrize(('readings', 'expected', 'reloads', 'warn_n'), [
    ([None, 11, 11], 11, 2, 0),   # 首读失败 → 补采一帧读到,再轮询同值 → 采信
    ([9, 9], 9, 1, 0),            # 帧间同值 → 采信,零告警
    ([9, 13, 13], 13, 2, 1),      # 帧间在动 → 不采信首读,取末帧 + warning
    ([9, 10, 11], 11, 2, 1),      # 一直在跳 → 补采到上限取末帧 + warning
    ([None, None], None, 1, 0),   # 首读失败补采仍失败 → None,不再轮询
])
def test_settle_gold_gate(monkeypatch: pytest.MonkeyPatch, readings: list,
                          expected: int | None, reloads: int, warn_n: int) -> None:
    """补采帧真送进读链:首读失败补采 / 同值采信 / 在动取末帧告警;每次睡都换来一次真读。"""
    ctx, got, sleeps, warnings = _settle_gold_env(monkeypatch, (0.0, _FRAME2), readings)
    assert read_settle_gold_opt(ctx, _FRAME1) == expected
    assert got[1:] == [_FRAME2] * reloads, '读链须收到截图口返回的帧本身,不是 (时刻, 帧) 元组'
    assert len(sleeps) == reloads, '零白睡:睡一次读链就须真读一次'
    assert len(warnings) == warn_n


@pytest.mark.parametrize('shot', [RuntimeError('截图链异常'), (0.0, None)],
                         ids=['raise', 'none-frame'])
def test_settle_gold_reload_unavailable(monkeypatch: pytest.MonkeyPatch, shot) -> None:
    """重读不可得(截图口抛异常 / 帧为 None)→ 首读可得时保留首读(读链只被首读调用),
    首读失败时维持读失败;均零告警。"""
    ctx, got, sleeps, warnings = _settle_gold_env(monkeypatch, shot, [9])
    assert read_settle_gold_opt(ctx, _FRAME1) == 9
    assert got == [_FRAME1] and warnings == []
    ctx, got, sleeps, warnings = _settle_gold_env(monkeypatch, shot, [None])
    assert read_settle_gold_opt(ctx, _FRAME1) is None
    assert got == [_FRAME1] and warnings == []


# ===== 认一遍(真帧;画面 op 和 MCP 的画面观察器读的都是这一段) =====


def _settle_frame(test_context: SrTestContext, screen: str, state: str):
    """加载一张结算存档图(每次给一份新拷贝,避开识别缓存);缺图 skip。"""
    if not test_context.has_screen(screen, state):
        pytest.skip(f'存档截图缺失:screens/{screen}/{state}.webp')
    return test_context.load_screen(screen, state).copy()


def test_read_settlement_frame_win_page(test_context: SrTestContext) -> None:
    """认一遍,带「继续挑战」的那一页(归档帧 win):生命值 20(置信度 1)、挑战成功、杀光了、连胜 0、
    头部「1-8 奖励」、等级 5、经验 4/20;拼出来的遥测行和读数一致,节点类型用头部的词。"""
    reading = mod.read_settlement_frame(
        test_context, _settle_frame(test_context, mod.SETTLEMENT_SCREEN, 'win'))

    assert (reading.hp_after, reading.hp_confidence, reading.verdict, reading.killed) == (
        20, 1.0, 'win', True)
    assert reading.streak == 0 and reading.progress_delta is None
    assert reading.plane_round == (1, 8) and reading.node_type == '奖励'
    assert reading.level == 5 and reading.xp == (4, 20)

    outcome = mod.round_outcome_from_reading(
        reading, plane=1, round_num=1, comp_tag='?', node_type='普通战斗')
    assert (outcome.hp_after, outcome.hp_confidence, outcome.killed, outcome.streak) == (
        20, 1.0, True, 0)
    assert outcome.node_type == '奖励'


def test_node_type_from_caller_wins_for_boss(test_context: SrTestContext) -> None:
    """首领战那一帧(归档帧 ended,头部「1-9 首领」):调用方说是首领战,画面上的词不覆盖它。"""
    reading = mod.read_settlement_frame(
        test_context, _settle_frame(test_context, mod.SETTLEMENT_SCREEN, 'ended'))
    assert reading.verdict == 'ended' and reading.killed is None and reading.node_type == 'boss'

    outcome = mod.round_outcome_from_reading(
        reading, plane=1, round_num=9, comp_tag='?', node_type='boss')
    assert outcome.node_type == 'boss'


def test_read_settlement_frame_ended_hex_level_xp(test_context: SrTestContext) -> None:
    """整帧识别漏「Lv.N」的形态(归档帧 ended):以前整图路径读不出等级经验,
    六边形定点读兜住——等级 5、经验 14/20(画面真值)。"""
    reading = mod.read_settlement_frame(
        test_context, _settle_frame(test_context, mod.SETTLEMENT_SCREEN, 'ended'))
    assert reading.level == 5 and reading.xp == (14, 20)


def test_read_settlement_frame_loss_and_defeat_pages(test_context: SrTestContext) -> None:
    """败局页(归档帧「轮败-前往结算按钮」):进度 -22、没杀光、生命值读不到(置信度 0);
    团灭页(归档帧 failed):挑战失败,读不到数字也按生命值 0 算。
    两页都没有等级六边形,定点读也不得产出等级/经验(空值,不冒认)。"""
    loss = mod.read_settlement_frame(
        test_context, _settle_frame(test_context, mod.SETTLEMENT_FINAL_SCREEN, '轮败-前往结算按钮'))
    assert loss.progress_delta == -22 and loss.killed is False
    assert loss.hp_after is None and loss.hp_confidence == 0.0
    assert loss.level is None and loss.xp is None

    defeat = mod.read_settlement_frame(
        test_context, _settle_frame(test_context, mod.CHALLENGE_FAILED_SCREEN, 'failed'))
    assert (defeat.verdict, defeat.hp_after, defeat.hp_confidence) == ('failed', 0, 1.0)
    assert defeat.level is None and defeat.xp is None


@pytest.mark.parametrize(('state', 'expected'), [
    pytest.param('连胜词和数字拆开-x5', 5, id='头部和面板行都拆开-x5'),
    pytest.param('连胜词和数字拆开-x0', 0, id='只有面板行拆开-x0'),
])
def test_read_settlement_frame_streak_split_tokens(
    test_context: SrTestContext, state: str, expected: int,
) -> None:
    """认一遍,「连胜」词和数字被 OCR 拆成两个识别框的帧(归档帧):跨框兜底补回读数。

    ``-x0`` 锁 0 是真值,不是没读到(只有面板行、没有头部横幅的形态)。
    帧级出处:实机局第 5 局的失读存档帧,画面上的数 = 实机 agent 记在来源帧文件名上的值。
    """
    reading = mod.read_settlement_frame(
        test_context, _settle_frame(test_context, mod.SETTLEMENT_SCREEN, state))
    assert reading.streak == expected, f'{state}:期望 {expected},实际 {reading.streak}'


# ===== 连胜连败跨框兜底(parse_streak_items 纯函数) =====


def _box(data: str, x: int, y: int, w: int, h: int) -> types.SimpleNamespace:
    """手搭的识别框;坐标 = 实机帧量到的位置。"""
    return types.SimpleNamespace(data=data, x=x, y=y, w=w, h=h)


@pytest.mark.parametrize(('boxes', 'expected'), [
    # 词框、×框坐标都是连胜面板行的实测值;连败无真帧样本,位置借用连胜行实测
    pytest.param([_box('连败', 528, 704, 64, 30), _box('×2', 579, 705, 61, 29)],
                 -2, id='连败给负号'),
    # 裸数字「5」(乘号丢了)和行尾金币数「2」都不算
    pytest.param([_box('连胜', 528, 704, 64, 30), _box('5', 579, 705, 30, 29),
                  _box('2', 790, 704, 20, 28)], None, id='裸数字不取'),
    # ×框在词框上一行(竖直中心差 52 像素,超出同行窗 30)
    pytest.param([_box('连胜', 528, 704, 64, 30), _box('×5', 579, 652, 61, 29)],
                 None, id='不同行不取'),
    # ×框在词框右侧太远(词框右缘到 ×框左缘缝隙 208 像素,超窗 150)
    pytest.param([_box('连胜', 528, 704, 64, 30), _box('×5', 800, 705, 61, 29)],
                 None, id='太远不取'),
    # 全帧没有词框就不冒认(×框单独出现不给数)
    pytest.param([_box('挑战结束', 800, 200, 200, 60), _box('×5', 579, 705, 61, 29)],
                 None, id='没有词框给空值'),
    # 头部横幅形态:乘号被读成 x、中间夹空白也认(实机帧量到的位置)
    pytest.param([_box('火热连胜', 962, 271, 102, 25), _box('x 3', 1090, 272, 38, 24)],
                 3, id='乘号变体也认'),
])
def test_parse_streak_items_cross_token(boxes: list, expected: int | None) -> None:
    """跨框兜底的判定规则(纯函数):符号随词、裸数字不取、同行 + 右侧 150 像素窗、
    没有词框给空值、乘号的别种写法也认。同框粘连形态由归档帧 win 与上面的认一遍用例锁。"""
    assert mod.parse_streak_items(boxes) == expected


@pytest.mark.parametrize(('texts', 'expected'), [
    # 轮次和类型词粘成一条(「1-8奖励」)也认
    (['挑战成功', '1-8奖励', 'Lv.5'], '奖励'),
    (['挑战结束', '2-1战斗', '挑战进度'], '普通战斗'),
    # 带修饰词的类型词不算:前缀不是轮次、也不在白名单里
    (['挑战成功', '基础奖励'], None),
    # 只认头部后面 5 条以内的类型词,再往后的不算
    (['挑战成功', 'a', 'b', 'c', 'd', 'e', '奖励'], None),
], ids=['轮次粘着', '轮次粘着-战斗', '修饰词前缀不算', '窗口外不算'])
def test_node_type_glued_round_prefix(texts: list[str], expected: str | None) -> None:
    """结算屏节点类型:类型词前面粘着「位面-轮次」时也认;修饰词前缀(「基础」「火热」)照旧不算。"""
    assert mod.parse_settlement_node_type(texts) == expected


@pytest.mark.parametrize(('texts', 'expected'), [
    (['挑战进度', '-22①'], -22),      # 数字后粘着带圈数字
    (['-22①', '挑战进度'], -22),      # 前置形态同理
    (['挑战进度+2'], 2),
    (['挑战进度', '46'], None),       # 裸数字是累计值,不取
], ids=['后随带圈数字', '前置带圈数字', '同条粘连', '裸数字不取'])
def test_progress_signed_number_with_circled_digit(texts: list[str], expected: int | None) -> None:
    """结算屏挑战进度:带符号数后面粘着一个带圈数字(读到「-22①」)时,圈号不算进数值。"""
    assert mod.parse_settlement_progress(texts) == expected


def test_parse_assets_xp_not_gated_by_level() -> None:
    """整帧识别读出了经验分数但漏「Lv.N」时,分数独立解析不再连坐
    (修复前经验被「先有等级才有经验」的门丢掉;texts = 归档帧 ended 的整图 token 形态)。"""
    out = mod.parse_settlement_assets(
        ['挑战结束', '1-9', '首领', '14/20', '小队生命值1', '继续挑战'])
    assert out == {'gold': None, 'level': None, 'xp_cur': 14, 'xp_next': 20}
