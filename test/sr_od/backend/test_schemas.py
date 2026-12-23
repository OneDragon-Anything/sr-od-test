from dataclasses import asdict, fields

from sr_od.backend.schemas import (
    AnalyzeScreenOut,
    AnalyzeScreenResult,
    RunStatusResult,
    StateSync,
    StateSyncOut,
    WindowStatus,
)
from sr_od.backend.screen_match import (
    AreaMatchDetail,
    ScreenMatch,
)


def test_window_status_optional_rect() -> None:
    """校验 WindowStatus 的窗口矩形字段可选，缺省为 None。"""
    w = WindowStatus(win_title="星穹铁道", is_win_valid=True, is_win_active=True, is_win_scale=True)
    assert w.x is None
    assert w.width is None
    w2 = WindowStatus(win_title="t", is_win_valid=True, is_win_active=False, is_win_scale=True, x=1, y=2, width=3, height=4)
    assert (w2.x, w2.y, w2.width, w2.height) == (1, 2, 3, 4)


def test_analyze_result_asdict_nested_serializable() -> None:
    """asdict 递归嵌套 dataclass,可序列化;AreaMatchDetail 四字段进 JSON。"""
    detail = AreaMatchDetail(area_name='标题', pc_rect=[1, 1, 2, 2],
                             matched_text='菜单', match_target='菜单')
    match = ScreenMatch(screen_name='菜单', is_precise=True, areas=[detail])
    r = AnalyzeScreenResult(ocr_texts=[], screens=[match])
    d = asdict(r)
    assert d['screens'][0]['areas'][0]['area_name'] == '标题'
    assert d['screens'][0]['areas'][0]['match_target'] == '菜单'


def test_analyze_result_pc_alt_defaults_false() -> None:
    """pc_alt 字段默认 False:dataclass 与输出模型不传时均为 False(现有构造点兼容)。"""
    from sr_od.backend.schemas import AnalyzeScreenOut

    r = AnalyzeScreenResult(ocr_texts=[], screens=[])
    assert r.pc_alt is False
    assert AnalyzeScreenOut().pc_alt is False


def test_analyze_result_state_sync_converts_and_defaults_none() -> None:
    """state_sync:有值时嵌套的数据类跟着转成输出模型 StateSyncOut;unknown_slots 转模型后各键都在、
    值里的 None 原样保留——agent 靠 null 分清「这一排/这一帧名单没写进状态」和「没有未知格」;
    候选名单画面的 options 键(名单里认不出的卡位)原样透传;
    不传时数据类与输出模型都是 None(这一次不适用的形态)。"""
    usable = AnalyzeScreenResult(ocr_texts=[], state_sync=StateSync(written=True))
    assert AnalyzeScreenOut.from_backend(usable).state_sync == StateSyncOut(written=True)

    partly = AnalyzeScreenResult(ocr_texts=[], state_sync=StateSync(
        written=True, unknown_slots={'bench': [6], 'front': None, 'back': []}))
    converted = AnalyzeScreenOut.from_backend(partly).state_sync
    assert type(converted) is StateSyncOut
    assert converted.unknown_slots == {'bench': [6], 'front': None, 'back': []}

    options = AnalyzeScreenResult(ocr_texts=[], state_sync=StateSync(
        written=True, unknown_slots={'options': [2, 3]}))
    converted = AnalyzeScreenOut.from_backend(options).state_sync
    assert converted.unknown_slots == {'options': [2, 3]}

    blank = AnalyzeScreenResult(ocr_texts=[])
    assert blank.state_sync is None
    assert AnalyzeScreenOut.from_backend(blank).state_sync is None
    assert AnalyzeScreenOut().state_sync is None


def test_run_status_result_fields() -> None:
    """校验 RunStatusResult 的字段集合。"""
    names = {f.name for f in fields(RunStatusResult)}
    assert names == {
        'state', 'source', 'app', 'started_at', 'duration_seconds',
        'op_stack', 'current_op', 'current_node', 'retry_count',
        'current_screen', 'last_status', 'failed_node',
    }


# (2026-09-03 攻击性排查:test_run_status_result_defaults /
#  test_analyze_result_default_screenshot_path_none 删除——默认值透传。)
