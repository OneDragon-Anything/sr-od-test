"""YoloScreenDetector 的按需建、加载跳过条件与两个模拟宇宙识别方法。

期望表现(出处:yolo_screen_detector.YoloScreenDetector 的设计契约):
构造只记不建;两个模拟宇宙识别方法(sim_uni_detect / sim_uni_combat_detect)被调用时
模型没建就按构造记下的模型名和显卡开关建一个,没配模型名则抛 RuntimeError;
两个加载方法在模型对象在、模型名与显卡开关都与要求一致时才跳过,建失败时名字
与模型对象都不动;「大世界该不该攻击」(detect_should_attack_in_world)保持回退、不按需建。
全部用模型类替身,不加载真模型。
"""
from unittest.mock import MagicMock

import pytest

from sr_od.screen_state import yolo_screen_detector
from sr_od.screen_state.yolo_screen_detector import YoloScreenDetector


def _make_fake_cls() -> MagicMock:
    """模型类替身:被调一次 = 建一次模型;每次返回一个独立假模型,gpu 记真实布尔供跳过条件比较。"""
    fake_cls = MagicMock(name='Yolov8Detector')
    fake_cls.built = []

    def _build(**kwargs) -> MagicMock:
        model = MagicMock(name='yolo')
        model.gpu = kwargs.get('gpu', False)
        model.run.return_value = MagicMock(name='frame_result')
        fake_cls.built.append(model)
        return model

    fake_cls.side_effect = _build
    return fake_cls


def _make_detector(fake_cls: MagicMock, monkeypatch,
                   sim_uni_model_name: str | None = None,
                   sim_uni_gpu: bool = False) -> YoloScreenDetector:
    monkeypatch.setattr(yolo_screen_detector, 'Yolov8Detector', fake_cls)
    # 取模型目录的函数会在项目目录里建目录,换成只返回路径的替身,测试不留任何东西
    monkeypatch.setattr(yolo_screen_detector.yolo_config_utils, 'get_model_category_dir',
                        lambda category: f'/nonexistent/assets/models/{category}')
    return YoloScreenDetector(
        sim_uni_model_download_url='u_sim',
        world_patrol_model_download_url='u_wp',
        sim_uni_model_name=sim_uni_model_name,
        sim_uni_gpu=sim_uni_gpu,
    )


def test_first_use_builds_model_and_reuses_it(monkeypatch) -> None:
    """构造只记不建;第一次识别按构造记下的配置建一次,之后的识别复用不重建。"""
    fake_cls = _make_fake_cls()
    det = _make_detector(fake_cls, monkeypatch, sim_uni_model_name='m', sim_uni_gpu=True)
    fake_cls.assert_not_called()

    result = det.sim_uni_detect(object())

    assert fake_cls.call_count == 1
    kwargs = fake_cls.call_args.kwargs
    assert kwargs['model_download_url'] == 'u_sim'
    assert str(kwargs['model_parent_dir_path']).replace('\\', '/').endswith('assets/models/sim_uni')
    assert kwargs['model_name'] == 'm'
    assert kwargs['gpu'] is True
    assert result is fake_cls.built[0].run.return_value

    det.sim_uni_combat_detect(object(), 1.0)
    assert fake_cls.call_count == 1


def test_detect_methods_pass_same_arguments_as_direct_call(monkeypatch) -> None:
    """两个识别方法传给模型的实参:sim_uni_detect 只传画面;combat_detect 传画面、
    识别时间、置信度(默认 0.6,与直接拿模型对象的默认一致)和五类清单。"""
    fake_cls = _make_fake_cls()
    screen = object()

    det = _make_detector(fake_cls, monkeypatch, sim_uni_model_name='m')
    det.sim_uni_detect(screen)
    fake_cls.built[0].run.assert_called_once_with(screen)

    det = _make_detector(fake_cls, monkeypatch, sim_uni_model_name='m')
    det.sim_uni_combat_detect(screen, 5.0)
    fake_cls.built[1].run.assert_called_once_with(
        screen,
        conf=0.6,
        run_time=5.0,
        category_list=['普通怪', '界面提示被锁定', '界面提示可攻击',
                       '模拟宇宙下层入口', '模拟宇宙下层入口未激活'],
    )


def test_no_model_name_builds_nothing_and_raises(monkeypatch) -> None:
    """没配按需建用的模型名:不建模型,两个识别方法都抛 RuntimeError——不把没模型伪装成没认到。"""
    fake_cls = _make_fake_cls()
    det = _make_detector(fake_cls, monkeypatch)

    with pytest.raises(RuntimeError):
        det.sim_uni_detect(object())
    with pytest.raises(RuntimeError):
        det.sim_uni_combat_detect(object(), 1.0)
    fake_cls.assert_not_called()


@pytest.mark.parametrize('init_method_name', ['init_sim_uni_model', 'init_world_patrol_model'])
def test_init_model_rebuilds_only_when_name_or_gpu_changes(monkeypatch, init_method_name: str) -> None:
    """加载方法跳过条件:同名同显卡复用;同名只改显卡开关重建;建失败异常上抛、
    名字与模型对象都不动,重调重新建(修掉只改显卡开关不生效、建失败假成功两个旧缺陷)。"""
    fake_cls = _make_fake_cls()
    det = _make_detector(fake_cls, monkeypatch)
    init = getattr(det, init_method_name)
    if init_method_name == 'init_sim_uni_model':
        model_attr, name_attr = 'sim_uni_yolo', 'sim_uni_model_name'
    else:
        model_attr, name_attr = 'world_patrol_yolo', 'world_patrol_model_name'

    init('m', True)
    assert fake_cls.call_count == 1
    assert getattr(det, model_attr) is fake_cls.built[0]
    assert getattr(det, name_attr) == 'm'

    init('m', True)
    assert fake_cls.call_count == 1

    init('m', False)
    assert fake_cls.call_count == 2
    assert getattr(det, model_attr) is fake_cls.built[1]
    assert fake_cls.call_args.kwargs['gpu'] is False

    original_build = fake_cls.side_effect

    def _fail(**_kwargs) -> None:
        raise RuntimeError('build failed')

    fake_cls.side_effect = _fail
    with pytest.raises(RuntimeError):
        init('n', False)
    assert len(fake_cls.built) == 2
    assert getattr(det, model_attr) is fake_cls.built[1]
    assert getattr(det, name_attr) == 'm'

    fake_cls.side_effect = original_build
    init('n', False)
    assert fake_cls.call_count == 4
    assert len(fake_cls.built) == 3
    assert getattr(det, model_attr) is fake_cls.built[2]
    assert getattr(det, name_attr) == 'n'


def test_detect_should_attack_in_world_fallback_unchanged(monkeypatch) -> None:
    """「大世界该不该攻击」保持回退语义且不按需建:两模型都没有回空结果不建模型;
    只有模拟宇宙的借模拟宇宙的;建了锄大地的改用锄大地的。"""
    fake_cls = _make_fake_cls()
    det = _make_detector(fake_cls, monkeypatch, sim_uni_model_name='m', sim_uni_gpu=True)
    screen = object()

    frame = det.detect_should_attack_in_world(screen, 100.0)
    assert len(frame.results) == 0
    fake_cls.assert_not_called()

    det.init_sim_uni_model('m', True)
    frame = det.detect_should_attack_in_world(screen, 100.0)
    fake_cls.built[0].run.assert_called_once_with(
        screen, conf=0.85, run_time=100.0,
        category_list=['界面提示被锁定', '界面提示可攻击'])
    assert frame is fake_cls.built[0].run.return_value

    det.init_world_patrol_model('w', False)
    frame = det.detect_should_attack_in_world(screen, 100.0)
    fake_cls.built[1].run.assert_called_once_with(
        screen, conf=0.85, run_time=100.0,
        category_list=['界面提示被锁定', '界面提示可攻击'])
    assert frame is fake_cls.built[1].run.return_value
