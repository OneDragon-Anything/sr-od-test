"""SrBackendContext 生命周期与就绪校验的单元测试。

测试使用 MagicMock 伪造 SrContext，避免触发真实的 onnx 模型加载。
"""

from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from sr_od.backend.backend_context import (
    AnalyzeScreenError,
    BackendNotReadyError,
    InstanceSwitchError,
    ScreenInfoError,
    ScreenWriteBusyError,
    SrBackendContext,
)


def _backend(ready: bool = True, controller: MagicMock | None = None) -> SrBackendContext:
    """构造一个使用伪造 ctx 的 SrBackendContext。

    Args:
        ready: ctx.ready_for_application 的取值，默认 True。
        controller: ctx.controller 的取值，默认 None。

    Returns:
        绑定了伪造 ctx 的 SrBackendContext 实例。
    """
    ctx = MagicMock()
    ctx.ready_for_application = ready
    ctx.controller = controller
    return SrBackendContext(ctx)


@pytest.mark.asyncio
async def test_start_runs_init_in_thread() -> None:
    """start() 应当在线程池中调用 ctx.init() 完成初始化。"""
    ctx = MagicMock()
    backend = SrBackendContext(ctx)
    await backend.start()
    ctx.init.assert_called_once()


@pytest.mark.asyncio
async def test_shutdown_runs_after_app_shutdown_in_thread() -> None:
    """shutdown() 应当在线程池中调用 ctx.after_app_shutdown() 释放资源。"""
    ctx = MagicMock()
    backend = SrBackendContext(ctx)
    await backend.shutdown()
    ctx.after_app_shutdown.assert_called_once()


def test_ensure_ready_raises_when_not_ready() -> None:
    """ctx 未就绪时，_ensure_ready() 应抛出 BackendNotReadyError。"""
    backend = _backend(ready=False)
    with pytest.raises(BackendNotReadyError):
        backend._ensure_ready()


def test_check_window_returns_status_no_rect() -> None:
    game_win = MagicMock(
        win_title="星穹铁道", is_win_valid=True, is_win_active=False, is_win_scale=True, win_rect=None
    )
    backend = _backend(ready=True, controller=MagicMock(game_win=game_win))
    status = backend.check_window()
    assert status.win_title == "星穹铁道"
    assert status.is_win_valid is True
    assert status.x is None


def test_check_window_with_rect() -> None:
    rect = MagicMock(x1=1, y1=2, width=3, height=4)
    game_win = MagicMock(win_title="t", is_win_valid=True, is_win_active=True, is_win_scale=True, win_rect=rect)
    backend = _backend(ready=True, controller=MagicMock(game_win=game_win))
    status = backend.check_window()
    assert (status.x, status.y, status.width, status.height) == (1, 2, 3, 4)


def test_analyze_maps_ocr_results() -> None:
    r1 = MagicMock(data="体力", x=1, y=2, w=3, h=4)
    r2 = MagicMock(data="设定", x=5, y=6, w=7, h=8)
    controller = MagicMock()
    controller.is_game_window_ready = True
    controller.get_screenshot.return_value = object()
    ctx = MagicMock()
    ctx.ready_for_application = True
    ctx.controller = controller
    ctx.ocr_service.get_ocr_result_list.return_value = [r1, r2]
    backend = SrBackendContext(ctx)
    result = backend.analyze(include_ocr=True)
    assert [t.text for t in result.ocr_texts] == ["体力", "设定"]
    assert result.ocr_texts[0].pc_rect == [1, 2, 4, 6]   # [x1,y1,x2,y2] = 引擎框(x=1,y=2,w=3,h=4)换算


def test_analyze_raises_when_screenshot_none() -> None:
    controller = MagicMock()
    controller.is_game_window_ready = True
    controller.get_screenshot.return_value = None
    backend = _backend(ready=True, controller=controller)
    with pytest.raises(AnalyzeScreenError, match='截图失败'):
        backend.analyze()


def test_analyze_returns_screens_and_writes_back_on_precise(monkeypatch) -> None:
    """analyze 精准命中 → 返回 screens[0].is_precise=True,并回写 current_screen_name。"""
    import sr_od.backend.backend_context as bc
    from sr_od.backend.screen_match import ScreenMatch

    controller = MagicMock()
    controller.is_game_window_ready = True
    controller.get_screenshot.return_value = MagicMock()
    backend = _backend(ready=True, controller=controller)

    # mock find_screen_matches 返精准
    precise = ScreenMatch(screen_name='菜单', is_precise=True, areas=[])
    monkeypatch.setattr(bc, 'find_screen_matches', lambda ctx, screen, top_n=5: [precise])
    # mock ocr_service 返空(ocr_texts 走全图 OCR)
    backend.ctx.ocr_service.get_ocr_result_list.return_value = []
    # 建档:菜单画面锁光标(pc_alt=true)
    backend.ctx.screen_loader.screen_info_map = {'菜单': MagicMock(pc_alt=True)}

    result = backend.analyze()
    assert len(result.screens) == 1
    assert result.screens[0].is_precise is True
    assert result.pc_alt is True   # 精准命中建档锁光标画面 → True
    # 回写
    backend.ctx.screen_loader.update_current_screen_name.assert_called_once_with('菜单')


def test_analyze_pc_alt_false_on_precise_unlocked_screen(monkeypatch) -> None:
    """analyze 精准命中建档 pc_alt=false 的画面 → pc_alt=False(自由光标画面)。"""
    import sr_od.backend.backend_context as bc
    from sr_od.backend.screen_match import ScreenMatch

    controller = MagicMock()
    controller.is_game_window_ready = True
    controller.get_screenshot.return_value = MagicMock()
    backend = _backend(ready=True, controller=controller)

    precise = ScreenMatch(screen_name='邮件', is_precise=True, areas=[])
    monkeypatch.setattr(bc, 'find_screen_matches', lambda ctx, screen, top_n=5: [precise])
    backend.ctx.ocr_service.get_ocr_result_list.return_value = []
    backend.ctx.screen_loader.screen_info_map = {'邮件': MagicMock(pc_alt=False)}

    result = backend.analyze()
    assert result.screens[0].is_precise is True
    assert result.pc_alt is False


def test_analyze_offline_pc_alt_follows_archive(monkeypatch, tmp_path) -> None:
    """离线模式锁光标标记同规则:锁光标是画面建档属性,与实时/离线无关。

    离线精准命中建档 pc_alt=true 的画面 → pc_alt=True。
    """
    import cv2
    import numpy as np

    import sr_od.backend.backend_context as bc
    from sr_od.backend.screen_match import ScreenMatch

    img_path = tmp_path / 'shot.png'
    cv2.imwrite(str(img_path), np.zeros((4, 4, 3), dtype=np.uint8))
    ctx = MagicMock()
    ctx.ready_for_application = True
    ctx.screen_loader.screen_info_map = {'邮件': MagicMock(pc_alt=True)}
    backend = SrBackendContext(ctx)

    precise = ScreenMatch(screen_name='邮件', is_precise=True, areas=[])
    monkeypatch.setattr(bc, 'find_screen_matches', lambda ctx, screen, top_n=5: [precise])

    result = backend.analyze(screenshot=str(img_path))
    assert result.pc_alt is True


def _patch_image_dirs(monkeypatch, work_dir, debug_dir) -> None:
    """把工作目录与 .debug/images 目录指到测试临时目录,隔离真实项目目录。"""
    from one_dragon.utils import debug_utils, os_utils

    monkeypatch.setattr(os_utils, 'get_work_dir', lambda: str(work_dir))
    monkeypatch.setattr(debug_utils, 'get_debug_image_dir_path', lambda: str(debug_dir))


def test_resolve_screenshot_relative_webp_path(monkeypatch, tmp_path) -> None:
    """webp 归档图按相对路径直读——不用先转 png。"""
    import numpy as np

    from one_dragon.utils import cv2_utils

    _patch_image_dirs(monkeypatch, tmp_path, tmp_path / 'dbg')
    (tmp_path / 'sub').mkdir()  # save_image 对目录缺失静默跳过,先建目录
    cv2_utils.save_image(np.zeros((4, 4, 3), dtype=np.uint8), str(tmp_path / 'sub' / 'img.webp'))

    image, resolved = SrBackendContext._resolve_screenshot('sub/img.webp')
    assert image is not None
    # os.path.join 不归一分隔符,用 Path 比较(大小写/分隔符不敏感)
    assert Path(resolved) == tmp_path / 'sub' / 'img.webp'


def test_resolve_screenshot_bare_name_png_then_webp(monkeypatch, tmp_path) -> None:
    """短名字按 .png、.webp 依次找:png 存在读 png,只有 webp 时读 webp。"""
    import numpy as np

    from one_dragon.utils import cv2_utils

    dbg = tmp_path / 'dbg'
    dbg.mkdir()  # save_image 对目录缺失静默跳过,先建目录
    _patch_image_dirs(monkeypatch, tmp_path, dbg)
    cv2_utils.save_image(np.zeros((4, 4, 3), dtype=np.uint8), str(dbg / 'a.png'))
    cv2_utils.save_image(np.zeros((4, 4, 3), dtype=np.uint8), str(dbg / 'b.webp'))

    image, resolved = SrBackendContext._resolve_screenshot('a')
    assert image is not None
    assert resolved == str(dbg / 'a.png')

    image, resolved = SrBackendContext._resolve_screenshot('b')
    assert image is not None
    assert resolved == str(dbg / 'b.webp')


def test_resolve_screenshot_missing_reports_first_candidate(monkeypatch, tmp_path) -> None:
    """全部候选都不存在 → (None, 首个候选),由 analyze 报错。"""
    _patch_image_dirs(monkeypatch, tmp_path, tmp_path / 'dbg')

    image, resolved = SrBackendContext._resolve_screenshot('nope')
    assert image is None
    assert resolved == str(tmp_path / 'dbg' / 'nope.png')


def test_analyze_no_precise_does_not_write_back(monkeypatch) -> None:
    """analyze 无精准(模糊 top_n)→ 不回写 current_screen_name。"""
    import sr_od.backend.backend_context as bc
    from sr_od.backend.screen_match import ScreenMatch

    controller = MagicMock()
    controller.is_game_window_ready = True
    controller.get_screenshot.return_value = MagicMock()
    backend = _backend(ready=True, controller=controller)

    fuzzy = ScreenMatch(screen_name='某画面', is_precise=False, areas=[])
    monkeypatch.setattr(bc, 'find_screen_matches', lambda ctx, screen, top_n=5: [fuzzy])
    backend.ctx.ocr_service.get_ocr_result_list.return_value = []

    result = backend.analyze()
    assert result.screens[0].is_precise is False
    assert result.pc_alt is False   # 模糊候选未确认画面 → 恒 False
    backend.ctx.screen_loader.update_current_screen_name.assert_not_called()


def test_analyze_exception_no_writeback(monkeypatch) -> None:
    """匹配中途异常 → 抛 AnalyzeScreenError,不回写。"""
    import sr_od.backend.backend_context as bc

    controller = MagicMock()
    controller.is_game_window_ready = True
    controller.get_screenshot.return_value = MagicMock()
    backend = _backend(ready=True, controller=controller)

    def boom(ctx, screen, top_n=5):
        raise RuntimeError('ocr boom')
    monkeypatch.setattr(bc, 'find_screen_matches', boom)

    with pytest.raises(AnalyzeScreenError, match='ocr boom'):
        backend.analyze()
    backend.ctx.screen_loader.update_current_screen_name.assert_not_called()


# (2026-09-14 瘦身:原 start_run/query_status/stop 三条 mock 委托测试删除——
#  与 test_run_slot.py 的 SrBackendContext 委托族逐条重复(纪律 7 跨文件择一);
#  后者用真 run_slot 走全链,行为层覆盖转发事实。)


def test_list_applications_no_refresh(monkeypatch) -> None:
    """list_applications 是只读路径,不应调用 _refresh_runtime_config。"""
    ctx = MagicMock()
    ctx.ready_for_application = True
    ctx.standalone_app_config.active_app_id = ''
    ctx.standalone_app_config.app_list = []
    group_config = MagicMock()
    group_config.app_list = []
    ctx.app_group_manager.get_one_dragon_group_config.return_value = group_config
    ctx.run_context.is_app_registered.return_value = False
    ctx.run_context.default_group_apps = []
    ctx.current_instance_idx = 0
    backend = SrBackendContext(ctx)

    called: list = []
    monkeypatch.setattr(backend, '_refresh_runtime_config', lambda: called.append(True))

    result = backend.list_applications()
    assert result.applications == []
    assert called == []                          # 只读路径不刷新配置


# (2026-09-03 攻击性排查:原 test_close_game_delegates 删除——与
#  test_close_game.py::test_close_game_delegates_and_returns_text 逐字重复
#  (纪律 7 跨文件择一;独立文件另有 not-ready 异常门更全)。)


def test_analyze_save_image_persists_and_returns_path(monkeypatch) -> None:
    """analyze(save_image=True) 实时模式:存盘 + screenshot_path 回传路径。"""
    import numpy as np

    import sr_od.backend.backend_context as bc

    saved_args: list = []

    def fake_save(image):
        saved_args.append(image)
        return '/tmp/fake_screenshot.png'

    monkeypatch.setattr(bc, '_save_screenshot', fake_save)
    controller = MagicMock()
    controller.is_game_window_ready = True
    controller.get_screenshot.return_value = np.zeros((4, 4, 3), dtype=np.uint8)
    ctx = MagicMock()
    ctx.ready_for_application = True
    ctx.controller = controller
    ctx.ocr_service.get_ocr_result_list.return_value = []
    backend = SrBackendContext(ctx)
    result = backend.analyze(save_image=True)
    assert result.screenshot_path == '/tmp/fake_screenshot.png'
    assert len(saved_args) == 1


def test_analyze_save_image_false_does_not_persist(monkeypatch) -> None:
    """analyze() 默认 save_image=False:不存盘,screenshot_path=None。"""
    import sr_od.backend.backend_context as bc

    called: list = []
    monkeypatch.setattr(bc, '_save_screenshot', lambda img: called.append(img) or '/tmp/x.png')
    controller = MagicMock()
    controller.is_game_window_ready = True
    controller.get_screenshot.return_value = object()
    ctx = MagicMock()
    ctx.ready_for_application = True
    ctx.controller = controller
    ctx.ocr_service.get_ocr_result_list.return_value = []
    backend = SrBackendContext(ctx)
    result = backend.analyze()
    assert result.screenshot_path is None
    assert called == []


def test_analyze_offline_ignores_save_image(monkeypatch, tmp_path) -> None:
    """analyze(screenshot=path) 离线模式:save_image 被忽略,screenshot_path=None。"""
    import cv2
    import numpy as np

    import sr_od.backend.backend_context as bc

    called: list = []
    monkeypatch.setattr(bc, '_save_screenshot', lambda img: called.append(img) or '/tmp/x.png')
    img_path = tmp_path / 'shot.png'
    cv2.imwrite(str(img_path), np.zeros((4, 4, 3), dtype=np.uint8))
    ctx = MagicMock()
    ctx.ready_for_application = True
    ctx.ocr_service.get_ocr_result_list.return_value = []
    backend = SrBackendContext(ctx)
    result = backend.analyze(screenshot=str(img_path), save_image=True)
    assert result.screenshot_path is None
    assert called == []


def test_analyze_save_image_capture_fails_no_path() -> None:
    """实时捕获失败(get_screenshot None)→ 抛 AnalyzeScreenError。"""
    controller = MagicMock()
    controller.is_game_window_ready = True
    controller.get_screenshot.return_value = None
    backend = _backend(ready=True, controller=controller)
    with pytest.raises(AnalyzeScreenError, match='截图失败'):
        backend.analyze(save_image=True)


def test_analyze_save_image_then_ocr_fail_raises_with_path(monkeypatch) -> None:
    """存盘成功但后续异常 → 抛 AnalyzeScreenError,已存路径带进消息(排障不丢)。

    include_ocr=True 才走散落 OCR 回传(include_ocr=False 时散落 OCR 不回传,
    OCR 异常只可能来自画面匹配链路,同样兜成异常)。
    """
    import numpy as np

    import sr_od.backend.backend_context as bc

    monkeypatch.setattr(bc, '_save_screenshot', lambda img: '/tmp/fake.png')
    controller = MagicMock()
    controller.is_game_window_ready = True
    controller.get_screenshot.return_value = np.zeros((4, 4, 3), dtype=np.uint8)
    ctx = MagicMock()
    ctx.ready_for_application = True
    ctx.controller = controller
    ctx.ocr_service.get_ocr_result_list.side_effect = RuntimeError('ocr boom')
    backend = SrBackendContext(ctx)
    with pytest.raises(AnalyzeScreenError, match=r'ocr boom.*fake\.png'):
        backend.analyze(save_image=True, include_ocr=True)


def test_analyze_include_ocr_default_off(monkeypatch) -> None:
    """include_ocr=False(默认)→ 散落 OCR 不回传(ocr_texts 恒空)。"""
    import numpy as np

    import sr_od.backend.backend_context as bc

    monkeypatch.setattr(bc, '_save_screenshot', lambda img: '/tmp/fake.png')
    controller = MagicMock()
    controller.is_game_window_ready = True
    controller.get_screenshot.return_value = np.zeros((4, 4, 3), dtype=np.uint8)
    ctx = MagicMock()
    ctx.ready_for_application = True
    ctx.controller = controller
    ctx.ocr_service.get_ocr_result_list.return_value = []
    backend = SrBackendContext(ctx)
    result = backend.analyze()
    assert result.ocr_texts == []


# ---------- analyze extras(画面额外识别器)----------

#: 这几条用例的画面名:没登记画面观察器(登记了的画面走观察器那一路,读数不取识别器;
#: 那一路在 test_analyze.py 测)。识别器用桩,所以名字不必是真实画面。
_RECOGNIZER_ONLY_SCREEN = '某有识别器的画面'


def _precise_analyze_backend(monkeypatch, screen_name: str) -> SrBackendContext:
    """构造一个 analyze 精准命中 ``screen_name`` 的 backend(mock find_screen_matches + OCR)。"""
    from sr_od.backend.screen_match import ScreenMatch

    controller = MagicMock()
    controller.is_game_window_ready = True
    controller.get_screenshot.return_value = MagicMock()
    backend = _backend(ready=True, controller=controller)

    precise = ScreenMatch(screen_name=screen_name, is_precise=True, areas=[])
    monkeypatch.setattr(
        'sr_od.backend.backend_context.find_screen_matches',
        lambda ctx, screen, top_n=5: [precise],
    )
    backend.ctx.ocr_service.get_ocr_result_list.return_value = []
    return backend


def test_analyze_extras_filled_on_precise_with_recognizer(monkeypatch) -> None:
    """精准命中 + 该画面有 recognizer → extras 填 recognizer 返回的 dict。"""
    import sr_od.backend.backend_context as bc

    backend = _precise_analyze_backend(monkeypatch, _RECOGNIZER_ONLY_SCREEN)

    fake_recognizer = MagicMock()
    fake_recognizer.recognize.return_value = {'gold': 50, 'phase': [1, 3]}
    monkeypatch.setattr(bc, 'get_recognizer', lambda ctx, name: fake_recognizer)

    result = backend.analyze()
    assert result.extras == {'gold': 50, 'phase': [1, 3]}
    fake_recognizer.recognize.assert_called_once()


def test_analyze_extras_none_when_recognizer_raises(monkeypatch) -> None:
    """recognizer 抛异常 → extras=None,analyze 仍正常返回主结果(错误隔离)。"""
    import sr_od.backend.backend_context as bc

    backend = _precise_analyze_backend(monkeypatch, _RECOGNIZER_ONLY_SCREEN)

    fake_recognizer = MagicMock()
    fake_recognizer.recognize.side_effect = RuntimeError('recognizer boom')
    monkeypatch.setattr(bc, 'get_recognizer', lambda ctx, name: fake_recognizer)

    result = backend.analyze()
    assert result.screens[0].is_precise is True   # 主结果(OCR + 匹配)照常
    assert result.extras is None             # recognizer 异常被兜成 None


def test_analyze_extras_none_when_no_recognizer(monkeypatch) -> None:
    """精准命中但该画面无注册 recognizer → extras=None(get_recognizer 返 None)。"""
    import sr_od.backend.backend_context as bc

    backend = _precise_analyze_backend(monkeypatch, '某无识别器画面')
    monkeypatch.setattr(bc, 'get_recognizer', lambda ctx, name: None)

    result = backend.analyze()
    assert result.extras is None


def test_analyze_extras_none_when_no_precise(monkeypatch) -> None:
    """无精准命中(模糊 top_n)→ 不跑 recognizer,extras=None。"""
    from sr_od.backend.screen_match import ScreenMatch

    controller = MagicMock()
    controller.is_game_window_ready = True
    controller.get_screenshot.return_value = MagicMock()
    backend = _backend(ready=True, controller=controller)

    fuzzy = ScreenMatch(screen_name='某画面', is_precise=False, areas=[])
    monkeypatch.setattr(
        'sr_od.backend.backend_context.find_screen_matches',
        lambda ctx, screen, top_n=5: [fuzzy],
    )
    backend.ctx.ocr_service.get_ocr_result_list.return_value = []

    result = backend.analyze()
    assert result.extras is None


def test_analyze_extras_none_when_recognizer_returns_non_serializable(monkeypatch) -> None:
    """recognizer 返回非 JSON 可序列化值 → json.dumps 校验拦下 → extras=None(json 守卫)。"""
    import sr_od.backend.backend_context as bc

    backend = _precise_analyze_backend(monkeypatch, _RECOGNIZER_ONLY_SCREEN)

    class _NotJson:
        pass

    fake_recognizer = MagicMock()
    fake_recognizer.recognize.return_value = {'bad': _NotJson()}   # 不可 JSON 序列化
    monkeypatch.setattr(bc, 'get_recognizer', lambda ctx, name: fake_recognizer)

    result = backend.analyze()
    assert result.extras is None             # json.dumps 抛 → 兜成 None


def _frame_source_probe_backend(monkeypatch, tmp_path):
    """构造精准命中且有识别器的 backend;识别器返回它读到的帧来源。返回
    (backend, tmp 图片路径供读图分支用)。"""
    import cv2
    import numpy as np

    import sr_od.backend.backend_context as bc
    from sr_od.context.frame_source import frame_is_live

    def probe_recognize(ctx, image, screen_info):
        return {'live': frame_is_live()}

    fake_recognizer = MagicMock()
    fake_recognizer.recognize.side_effect = probe_recognize
    monkeypatch.setattr(bc, 'get_recognizer', lambda ctx, name: fake_recognizer)
    backend = _precise_analyze_backend(monkeypatch, _RECOGNIZER_ONLY_SCREEN)
    img_path = tmp_path / 'shot.png'
    cv2.imwrite(str(img_path), np.zeros((4, 4, 3), dtype=np.uint8))
    return backend, img_path


def test_analyze_offline_branch_marks_frame_offline(monkeypatch, tmp_path) -> None:
    """读图分支:识别器读到 frame_is_live()==False(下游停机/补采/留证/写账据此早退)。"""
    backend, img_path = _frame_source_probe_backend(monkeypatch, tmp_path)
    result = backend.analyze(screenshot=str(img_path))
    assert result.extras == {'live': False}


def test_analyze_live_branch_keeps_frame_live(monkeypatch, tmp_path) -> None:
    """实时分支:识别器读到 frame_is_live()==True(在线行为不变);调用结束后信号已复位。"""
    from sr_od.context.frame_source import frame_is_live

    backend, _img_path = _frame_source_probe_backend(monkeypatch, tmp_path)
    result = backend.analyze()
    assert result.extras == {'live': True}
    assert frame_is_live() is True



def test_get_screen_detail_wraps_not_found_with_guidance() -> None:
    """画面名未找到统一包装:ScreenInfoError 文案含示例名单 + list_screen_names 指路。

    backend 层包装文案拼装(示例名单 sorted[:10] / 指路句 / 原始错误)的哨兵:
    MCP 层测试 mock 了 backend 方法,拼装逻辑在此直测。
    """
    from sr_od.backend.backend_context import ScreenInfoError

    ctx = MagicMock()
    ctx.ready_for_application = True
    ctx.screen_loader.get_screen.side_effect = Exception('未找到画面: 不存在的画面')
    ctx.screen_loader.screen_info_list = [MagicMock(screen_name='主界面'),
                                          MagicMock(screen_name='邮件')]
    backend = SrBackendContext(ctx)
    with pytest.raises(ScreenInfoError) as exc_info:
        backend.get_screen_detail('不存在的画面')
    msg = str(exc_info.value)
    assert '画面名未找到: 不存在的画面' in msg
    assert '主界面' in msg and '邮件' in msg  # 示例名单进文案
    assert 'list_screen_names' in msg  # 指路句进文案
    assert '未找到画面: 不存在的画面' in msg  # 原始错误保留


def test_goto_screen_stop_interrupted_returns_scene(monkeypatch):
    """停机守卫拦截(goto_screen 未豁免,真实可达主路径)转 arrived=False 中断结果,带现场。

    goto_screen 连点可达 max_steps=30 次,不做 stop_guard_exemption——停机后
    「零游戏输入」不变式优先。拦截转结构化结果而非异常:agent 拿
    current_screen/steps 仍可排障(锁 stop_guard 幽灵输入事故同族的故障形态)。
    """
    from one_dragon.base.controller.stop_guard import StopRunInterrupted
    from sr_od.backend.backend_context import SrBackendContext
    from sr_od.backend.schemas import GotoScreenResult

    ctx = MagicMock()
    ctx.ready_for_application = True
    ctx.controller.is_game_window_ready = True
    ctx.controller.get_screenshot.return_value = MagicMock(name='image')
    ctx.controller.click.side_effect = StopRunInterrupted('停机')
    ctx.screen_loader.screen_info_list = [MagicMock(screen_name='邮件')]
    ctx.screen_loader.get_screen_route.return_value.can_go = True
    ctx.screen_loader.get_screen_route.return_value.node_list = [MagicMock(from_area='邮件按钮', to_screen='邮件')]
    ctx.screen_loader.get_screen.return_value.pc_alt = False
    ctx.screen_loader.get_area.return_value.pc_alt = False
    backend = SrBackendContext(ctx)
    monkeypatch.setattr('sr_od.backend.backend_context.screen_utils',
                        MagicMock(get_match_screen_name=lambda c, i, **kwargs: '主界面'))
    monkeypatch.setattr(backend, '_find_area_click_point',
                        lambda image, screen_info, area: MagicMock(name='point'))

    result = backend.goto_screen('邮件')
    assert isinstance(result, GotoScreenResult)
    assert result.arrived is False
    assert '停机中断' in result.reason
    assert result.current_screen == '主界面'  # 识别确认的所在画面(现场)
    assert result.steps == []  # 首次点击即被拦,尚无完成步骤


# ---------- 画面档案写档互斥(fail-fast,防 merged 缓存并发重写互相覆盖)----------

def _screen_write_backend() -> tuple[SrBackendContext, MagicMock, MagicMock]:
    """构造写档互斥测试用 backend:mock ctx + 可配置的 screen_info。

    screen_info.area_list 为真实 list(len() 可用),upsert_area 默认返 'inserted'。
    """
    ctx = MagicMock()
    ctx.ready_for_application = True
    ctx.screen_loader.screen_info_list = []
    backend = SrBackendContext(ctx)
    screen_info = MagicMock()
    screen_info.area_list = [MagicMock()]
    screen_info.upsert_area.return_value = 'inserted'
    ctx.screen_loader.get_screen.return_value = screen_info
    return backend, ctx, screen_info


def test_screen_write_mutex_concurrent_fail_fast() -> None:
    """并发写档 fail-fast:一路写档进行中时,其余写档请求立即失败并提示等待重试。

    用户裁定(2026-11-24):写档互斥语义=快速失败非排队。进行中的
    upsert_screen_area(卡在 save_screen 模拟 merged 重写耗时)须拦住并发到达的
    upsert / delete_screen_area / create_screen / delete_screen(四工具全覆盖),拒绝即返回、
    不等待持锁方完成;文案含「正在被修改」「等待重试」。锁释放后(正常完成)
    后续写档恢复正常。
    """
    import threading

    backend, ctx, screen_info = _screen_write_backend()
    entered_save = threading.Event()
    release_save = threading.Event()

    def slow_save(_screen_info):
        entered_save.set()          # 持锁方已进锁内、卡在 merged 重写处
        release_save.wait(timeout=5)
    ctx.screen_loader.save_screen.side_effect = slow_save

    winner_results: list = []

    def winner() -> None:
        winner_results.append(
            backend.upsert_screen_area('邮件', '标题', [1, 1, 2, 2]))

    t_winner = threading.Thread(target=winner)
    t_winner.start()
    assert entered_save.wait(timeout=5), '持锁方未进入 save_screen'

    # —— 并发 upsert(另线程):立即失败,不排队等持锁方 ——
    busy_errors: list[Exception] = []

    def concurrent_upsert() -> None:
        try:
            backend.upsert_screen_area('邮件', '标题', [3, 3, 4, 4])
            busy_errors.append(AssertionError('并发写档不应成功'))
        except Exception as e:  # noqa: BLE001 线程内捕获转断言
            busy_errors.append(e)

    t_loser = threading.Thread(target=concurrent_upsert)
    t_loser.start()
    t_loser.join(timeout=5)
    assert not t_loser.is_alive(), '并发写档被排队阻塞(应为快速失败)'
    assert len(busy_errors) == 1
    assert isinstance(busy_errors[0], ScreenWriteBusyError)
    assert '正在被修改' in str(busy_errors[0])
    assert '等待重试' in str(busy_errors[0])

    # —— 并发 delete / create(主线程):同受互斥拦下(跨工具互斥面) ——
    with pytest.raises(ScreenWriteBusyError, match='正在被修改'):
        backend.delete_screen_area('邮件', '标题')
    with pytest.raises(ScreenWriteBusyError, match='正在被修改'):
        backend.delete_screen('邮件')
    with pytest.raises(ScreenWriteBusyError, match='正在被修改'):
        backend.create_screen('mail', '邮件')

    # —— 持锁方正常完成后锁已释放:后续写档恢复正常 ——
    release_save.set()
    t_winner.join(timeout=5)
    assert not t_winner.is_alive(), '持锁方未完成'
    assert len(winner_results) == 1
    assert winner_results[0].action == 'inserted'

    ctx.screen_loader.save_screen.side_effect = None
    result = backend.upsert_screen_area('邮件', '标题', [1, 1, 2, 2])
    assert result.action == 'inserted'


def test_delete_screen_removes_and_reports() -> None:
    """delete_screen 成功:调加载器删画面,回执带画面 ID 与一并删除的 area 数。"""
    backend, ctx, screen_info = _screen_write_backend()
    screen_info.screen_id = 'mail'
    screen_info.screen_name = '邮件'
    screen_info.area_list = [MagicMock(), MagicMock(), MagicMock()]
    ctx.screen_loader.screen_info_list = [screen_info]

    result = backend.delete_screen('邮件')

    assert (result.screen_id, result.screen_name, result.removed_area_count) == ('mail', '邮件', 3)
    ctx.screen_loader.delete_screen.assert_called_once_with('mail')


def test_delete_screen_rejects_when_referenced_by_goto() -> None:
    """画面仍被别的画面的跳转边指向 → 拒绝删除并列出引用方(画面名.区域名),未动加载器。"""
    backend, ctx, target = _screen_write_backend()
    target.screen_id = 'currency_war_prep_synthesis_confirm'
    target.screen_name = '货币战争-备战-合成确认'
    other = MagicMock()
    other.screen_name = '货币战争-备战'
    other.area_list = [
        MagicMock(area_name='按钮-合成', goto_list=['货币战争-备战-合成确认']),
        MagicMock(area_name='按钮-其他', goto_list=[]),
    ]
    ctx.screen_loader.screen_info_list = [target, other]

    with pytest.raises(ScreenInfoError, match=r'货币战争-备战\.按钮-合成'):
        backend.delete_screen('货币战争-备战-合成确认')

    ctx.screen_loader.delete_screen.assert_not_called()


def test_delete_screen_raises_when_not_found() -> None:
    """画面名未找到 → 转成 ScreenInfoError,未动加载器。"""
    backend, ctx, _screen_info = _screen_write_backend()
    ctx.screen_loader.get_screen.side_effect = Exception('未找到')

    with pytest.raises(ScreenInfoError, match='画面名未找到'):
        backend.delete_screen('不存在的画面')

    ctx.screen_loader.delete_screen.assert_not_called()


def test_screen_write_mutex_released_on_error() -> None:
    """持锁方写档中途抛异常 → 锁必释放(finally 兜底),后续写档不误报 busy。

    防死锁不变式:校验 / IO / 内存操作任何环节异常都不留死锁。
    """
    backend, _ctx, screen_info = _screen_write_backend()
    screen_info.upsert_area.side_effect = RuntimeError('写档中途爆炸')

    with pytest.raises(RuntimeError, match='写档中途爆炸'):
        backend.upsert_screen_area('邮件', '标题', [1, 1, 2, 2])

    # 异常后锁已释放:下次写档正常走完,不被误判 busy
    screen_info.upsert_area.side_effect = None
    result = backend.upsert_screen_area('邮件', '标题', [1, 1, 2, 2])
    assert result.action == 'inserted'


# ===== 账号实例对齐(align_active_instance / list_instances / switch_instance)=====


def _instance(idx: int, name: str, active: bool):
    """账号实例信息替身(与 OneDragonInstance 同形字段)。"""
    return SimpleNamespace(idx=idx, name=name, active=active)


def _align_backend(current: int, active: int, instances: list[tuple[int, str, bool]]) -> SrBackendContext:
    """构造带账号实例信息的 backend:进程内当前实例 current、配置启用实例 active。

    MagicMock 的属性挂在 _mock_children 不在 __dict__,``_reload_global_config``
    的 del-重建段对 mock 是 no-op,不影响对齐语义的验证。
    """
    ctx = MagicMock()
    ctx.ready_for_application = True
    ctx.current_instance_idx = current
    ctx.one_dragon_config.current_active_instance.idx = active
    ctx.one_dragon_config.instance_list = [
        _instance(idx=i, name=n, active=a) for (i, n, a) in instances
    ]
    return SrBackendContext(ctx)


def test_align_switches_to_active_instance() -> None:
    """对齐:配置启用的实例与进程内不同 → 切过去(重载实例配置 + 切换回调)。"""
    backend = _align_backend(
        current=1, active=2,
        instances=[(1, '账号01', False), (2, '账号02', True)])
    backend.align_active_instance()
    assert backend.ctx.current_instance_idx == 2
    backend.ctx.reload_instance_config.assert_called_once()
    backend.ctx.on_switch_instance.assert_called_once()


def test_align_noop_when_instance_same() -> None:
    """对齐:实例没变 → 什么都不动(不重载、不派回调)。"""
    backend = _align_backend(
        current=2, active=2,
        instances=[(1, '账号01', False), (2, '账号02', True)])
    backend.align_active_instance()
    backend.ctx.reload_instance_config.assert_not_called()
    backend.ctx.on_switch_instance.assert_not_called()


def test_align_skipped_while_running() -> None:
    """运行中实例不变:有未完成运行时对齐跳过(继续用在跑的实例)。"""
    backend = _align_backend(
        current=1, active=2,
        instances=[(1, '账号01', False), (2, '账号02', True)])
    backend.run_slot.future = Future()  # 未完成 future = 视为有运行
    backend.align_active_instance()
    assert backend.ctx.current_instance_idx == 1
    backend.ctx.on_switch_instance.assert_not_called()


def test_list_instances_aligns_then_returns_all() -> None:
    """列实例:入口先对齐(返回的 current 是对齐后的),instances 全量带启用标记。"""
    backend = _align_backend(
        current=1, active=2,
        instances=[(1, '账号01', False), (2, '账号02', True)])
    result = backend.list_instances()
    assert result.current_instance_idx == 2
    assert [(i.idx, i.name, i.active) for i in result.instances] == [
        (1, '账号01', False), (2, '账号02', True)]


def test_switch_instance_activates_inactive_target() -> None:
    """切到未启用实例:经框架 switch_instance 写回启用标记,返回切后信息。"""
    backend = _align_backend(
        current=1, active=1,
        instances=[(1, '账号01', True), (2, '账号02', False)])

    def _fake_framework_switch(idx: int) -> None:
        """模拟框架行为:写启用标记并重建实例列表(切换后信息须重读)。"""
        backend.ctx.one_dragon_config.instance_list = [
            _instance(idx=i.idx, name=i.name, active=(i.idx == idx))
            for i in backend.ctx.one_dragon_config.instance_list
        ]

    backend.ctx.switch_instance.side_effect = _fake_framework_switch
    info = backend.switch_instance(2)
    backend.ctx.switch_instance.assert_called_once_with(2)
    assert (info.idx, info.name, info.active) == (2, '账号02', True)


def test_switch_to_active_target_skips_write() -> None:
    """目标已是启用实例 → 直接返回,不调框架函数(不写盘)。"""
    backend = _align_backend(
        current=2, active=2,
        instances=[(1, '账号01', False), (2, '账号02', True)])
    info = backend.switch_instance(2)
    backend.ctx.switch_instance.assert_not_called()
    assert (info.idx, info.active) == (2, True)


def test_switch_unknown_idx_raises_value_error() -> None:
    """下标不存在 → ValueError 列可用下标。"""
    backend = _align_backend(
        current=1, active=1,
        instances=[(1, '账号01', True)])
    with pytest.raises(ValueError, match='不存在下标为 9'):
        backend.switch_instance(9)


def test_switch_refused_while_running() -> None:
    """有运行时主动切换被拒(InstanceSwitchError),不写启用标记。"""
    backend = _align_backend(
        current=1, active=1,
        instances=[(1, '账号01', True), (2, '账号02', False)])
    backend.run_slot.future = Future()
    with pytest.raises(InstanceSwitchError, match='已有运行'):
        backend.switch_instance(2)
    backend.ctx.switch_instance.assert_not_called()


# ---------- goto_screen 布局变体消歧 ----------
#
# 背景:虚构叙事选关屏有未通关/通关后两种整页布局(两个画面档),两种布局在同一帧上
# 识别标志都命中,get_match_screen_name 按画面档加载顺序取先命中的那个 → 路由点击
# 落点不确定。修法 = goto_screen 在点击前按布局消歧表
# (backend_context._LAYOUT_REFINEMENT)探测通关后屏 id_mark(文本-星启模式)在场与否,
# 解析成实际布局画面——不依赖加载顺序。
#
# 用法真帧真路由(真实 screen_loader 的路由图与 area 坐标 + 存档帧真识别的消歧探测),
# 只桩画面匹配的返回值:参数化两种「加载序 winners」(认成基础画面 / 认成通关后画面),
# 两者落点必须一致 = 通关后屏的纸鹤中心。

_GOTO_TARGET = '虚构叙事-编队'
_CLEARED_SELECT_FRAME = ('虚构叙事-选关-通关后', '三星通关后')
_NORMAL_SELECT_FRAME = ('虚构叙事-选关', '默认')
_GOTO_TEAM_FRAME = ('虚构叙事-编队', '常规态')


def _goto_area_center(test_context, screen_name: str, area_name: str) -> tuple[int, int]:
    area = test_context.screen_loader.get_area(screen_name, area_name)
    assert area is not None, f'{screen_name}.{area_name} 未建档'
    rect = area.pc_rect
    return (rect.x1 + rect.x2) // 2, (rect.y1 + rect.y2) // 2


@pytest.fixture()
def goto_fixture_controller(
    test_context,
    monkeypatch: pytest.MonkeyPatch,
):
    """goto_screen 流程测试的假控制器 + backend 前置:真 screen_loader、真帧、零真睡。"""
    import time as time_module

    from test.harness.fixture_controller import FixtureController, _NoSleepTimeProxy

    import sr_od.backend.backend_context as bc

    ctrl = FixtureController(
        ctx=test_context,
        standard_width=test_context.project_config.screen_standard_width,
        standard_height=test_context.project_config.screen_standard_height,
    )
    monkeypatch.setattr(test_context, 'controller', ctrl)
    monkeypatch.setattr(test_context, 'ready_for_application', True, raising=False)
    # goto_screen 步间 1.5s 转场等待是真机等待,测试零睡
    monkeypatch.setattr(bc, 'time', _NoSleepTimeProxy(time_module, []))
    return ctrl


def _force_first_frame_match(monkeypatch: pytest.MonkeyPatch, frame: object,
                             forced_screen: str) -> None:
    """把画面匹配桩成「首帧(选关帧)恒认成 forced_screen」,其余帧走真匹配。

    forced_screen 参数化了「加载顺序两种可能的中签者」——消歧表必须把两种结局
    都拉回同一个落点。首帧按对象身份判定(FixtureController 按 (画面,态) 缓存
    解帧,同帧恒同对象);转场后的帧走真匹配(从已更新的当前画面 BFS,一次命中)。
    """
    import sr_od.backend.backend_context as bc

    real_match = bc.screen_utils.get_match_screen_name

    def fake_match(ctx, image, screen_name_list=None, crop_first=False):
        if image is frame:
            return forced_screen
        return real_match(ctx, image)

    monkeypatch.setattr(bc.screen_utils, 'get_match_screen_name', fake_match)


@pytest.mark.parametrize(
    'forced_match',
    ['虚构叙事-选关', '虚构叙事-选关-通关后'],
    ids=['加载序认成基础画面', '加载序认成通关后画面'],
)
def test_goto_from_cleared_select_lands_on_cleared_crane(
    test_context,
    goto_fixture_controller,
    monkeypatch: pytest.MonkeyPatch,
    forced_match: str,
) -> None:
    """通关后选关屏 goto 编队:无论匹配器认成哪个档,落点都是通关后屏纸鹤中心。

    通关后帧上两档 id_mark 同帧全命中,加载顺序决定 get_match_screen_name 认哪个;
    消歧表按「文本-星启模式」在场把基础画面解析成通关后画面 → 两种加载序下
    点击坐标与步骤记录完全一致。变异检查:去掉消歧(恒用识别结果)时,
    「认成基础画面」参数变红(点 (890,630) 空档,推进不了)。
    """
    for frame in (_CLEARED_SELECT_FRAME, _GOTO_TEAM_FRAME):
        if not test_context.has_screen(*frame):
            pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')
    goto_fixture_controller.set_phases([
        {'frame': _CLEARED_SELECT_FRAME,
         'exit': ('on_click_in', '虚构叙事-选关-通关后', '纸鹤-关卡01')},
        {'frame': _GOTO_TEAM_FRAME},
    ])
    _force_first_frame_match(monkeypatch, goto_fixture_controller.current_frame, forced_match)
    backend = SrBackendContext(test_context)

    result = backend.goto_screen(_GOTO_TARGET)

    assert result.arrived, (
        f'应到达 {_GOTO_TARGET}:reason={result.reason!r} current={result.current_screen!r} '
        f'steps={result.steps} clicks={goto_fixture_controller.recorded_clicks}')
    expected = _goto_area_center(test_context, '虚构叙事-选关-通关后', '纸鹤-关卡01')
    assert [(p.x, p.y) for p in goto_fixture_controller.recorded_clicks] == [expected], (
        f'应恰好点一次通关后屏纸鹤中心 {expected}:{goto_fixture_controller.recorded_clicks}')
    base_center = _goto_area_center(test_context, '虚构叙事-选关', '纸鹤-关卡01')
    assert all(
        (p.x, p.y) != base_center for p in goto_fixture_controller.recorded_clicks
    ), f'不该点基础画面同位区域 {base_center}(通关后布局是空档)'
    assert result.steps == [
        f'虚构叙事-选关-通关后 --纸鹤-关卡01--> {_GOTO_TARGET}'
    ], f'步骤记录应以消歧后的画面出发:{result.steps}'


def test_goto_from_normal_select_keeps_base_crane(
    test_context,
    goto_fixture_controller,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """未通关选关屏 goto 编队:消歧探测不命中(星启面板不在场),照旧点基础画面纸鹤。"""
    for frame in (_NORMAL_SELECT_FRAME, _GOTO_TEAM_FRAME):
        if not test_context.has_screen(*frame):
            pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')
    goto_fixture_controller.set_phases([
        {'frame': _NORMAL_SELECT_FRAME,
         'exit': ('on_click_in', '虚构叙事-选关', '纸鹤-关卡01')},
        {'frame': _GOTO_TEAM_FRAME},
    ])
    _force_first_frame_match(monkeypatch, goto_fixture_controller.current_frame, '虚构叙事-选关')
    backend = SrBackendContext(test_context)

    result = backend.goto_screen(_GOTO_TARGET)

    assert result.arrived, (
        f'应到达 {_GOTO_TARGET}:reason={result.reason!r} current={result.current_screen!r} '
        f'steps={result.steps} clicks={goto_fixture_controller.recorded_clicks}')
    expected = _goto_area_center(test_context, '虚构叙事-选关', '纸鹤-关卡01')
    assert [(p.x, p.y) for p in goto_fixture_controller.recorded_clicks] == [expected], (
        f'未通关布局应点基础画面纸鹤中心 {expected}:{goto_fixture_controller.recorded_clicks}')
    assert result.steps == [
        f'虚构叙事-选关 --纸鹤-关卡01--> {_GOTO_TARGET}'
    ], f'步骤记录应从基础画面出发:{result.steps}'


# ---------- 忘却之庭的布局变体消歧 ----------
#
# 背景:混沌回忆选关屏拖到最右头的停位有两种布局(第 11 关是否通关,通关后右边多出
# 「星启模式」面板),水晶区域已整体挪进「逐光捡金-通关后」画面档;通关后帧上两档
# id_mark 同帧全命中。消歧表登记「逐光捡金」->「逐光捡金-通关后」后,goto 编队屏的
# 落点 = 通关后屏里排在前面登记的水晶(水晶-关卡11)中心;没有面板的帧解析不出
# 通关后画面,停在基础画面「逐光捡金」——它已没有通向编队屏的水晶边,报无路径。

_FH_GOTO_TARGET = '忘却之庭-编队'
_FH_CLEARED_FRAME = ('逐光捡金-通关后', '选关屏-物竞天择-水晶带最右')
_FH_NO_PANEL_FRAME = ('逐光捡金', '选关屏-物竞天择-其十一零星')
_FH_TEAM_FRAME = ('忘却之庭-编队', '编队屏-角色列表')


@pytest.mark.parametrize(
    'forced_match',
    ['逐光捡金', '逐光捡金-通关后'],
    ids=['加载序认成基础画面', '加载序认成通关后画面'],
)
def test_goto_fh_from_cleared_select_lands_on_first_crystal(
    test_context,
    goto_fixture_controller,
    monkeypatch: pytest.MonkeyPatch,
    forced_match: str,
) -> None:
    """忘却之庭通关后选关屏 goto 编队:无论匹配器认成哪个档,落点都是「逐光捡金-通关后」
    里排在前面登记的水晶(水晶-关卡11)中心。"""
    for frame in (_FH_CLEARED_FRAME, _FH_TEAM_FRAME):
        if not test_context.has_screen(*frame):
            pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')
    goto_fixture_controller.set_phases([
        {'frame': _FH_CLEARED_FRAME,
         'exit': ('on_click_in', '逐光捡金-通关后', '水晶-关卡11')},
        {'frame': _FH_TEAM_FRAME},
    ])
    _force_first_frame_match(monkeypatch, goto_fixture_controller.current_frame, forced_match)
    backend = SrBackendContext(test_context)

    result = backend.goto_screen(_FH_GOTO_TARGET)

    assert result.arrived, (
        f'应到达 {_FH_GOTO_TARGET}:reason={result.reason!r} current={result.current_screen!r} '
        f'steps={result.steps} clicks={goto_fixture_controller.recorded_clicks}')
    expected = _goto_area_center(test_context, '逐光捡金-通关后', '水晶-关卡11')
    assert [(p.x, p.y) for p in goto_fixture_controller.recorded_clicks] == [expected], (
        f'应恰好点一次通关后屏排在前面登记的水晶中心 {expected}:'
        f'{goto_fixture_controller.recorded_clicks}')
    assert result.steps == [
        f'逐光捡金-通关后 --水晶-关卡11--> {_FH_GOTO_TARGET}'
    ], f'步骤记录应以消歧后的画面出发:{result.steps}'


def test_goto_fh_from_no_panel_select_stays_on_base_screen(
    test_context,
    goto_fixture_controller,
) -> None:
    """没有星启面板的选关帧(末关未解锁布局):消歧探测不命中,识别结果保持基础画面
    「逐光捡金」——导航不按「逐光捡金-通关后」的水晶区域走(那两个矩形在这种布局下
    不在水晶上,点下去会点错位置)。

    注:设计预期该帧 goto 编队屏报「无路径」;实际画面档路由图里存在一条与本次消歧
    改动无关的历史多跳路(逐光捡金→商店→末日幻影-选关→末日幻影-编队→逐光捡金-通关
    阵容推荐→忘却之庭-编队,末跳经通关阵容推荐弹窗「关闭X」指向两个编队屏的双目标
    边)。本用例不锁那条路由,只锁消歧不变量:不出通关后画面、不点通关后画面的水晶
    区域;多跳路由是否收窄归路由治理。"""
    if not test_context.has_screen(*_FH_NO_PANEL_FRAME):
        pytest.skip(f'存档截图缺失:screens/{_FH_NO_PANEL_FRAME[0]}/{_FH_NO_PANEL_FRAME[1]}.webp')
    goto_fixture_controller.set_phases([{'frame': _FH_NO_PANEL_FRAME}])
    backend = SrBackendContext(test_context)

    result = backend.goto_screen(_FH_GOTO_TARGET, max_steps=3)

    assert not result.arrived, f'无面板帧去编队屏应中断而非到达:{result}'
    assert result.current_screen == '逐光捡金', (
        f'消歧探测不命中应停在基础画面,不得解析成通关后画面:{result.current_screen!r}')
    cleared_rects = [
        test_context.screen_loader.get_area('逐光捡金-通关后', area).pc_rect
        for area in ('水晶-关卡11', '水晶-关卡10')
    ]
    bad = [p for p in goto_fixture_controller.recorded_clicks
           if any(r.x1 <= p.x <= r.x2 and r.y1 <= p.y <= r.y2 for r in cleared_rects)]
    assert not bad, f'不得点通关后画面的水晶区域:{bad}'
