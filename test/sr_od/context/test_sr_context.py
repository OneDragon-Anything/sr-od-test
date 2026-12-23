"""SrContext 上 wiki 取数客户端、两个服务与识别模型检测器的接线。

期望表现（SrContext 属性的装配契约）：
wiki / character / light_cone 两个服务持有的是同一个取数客户端；取这三个属性不建
磁盘缓存目录（目录由客户端首次写缓存时才建）；构造 yolo_detector 时把当前的模型
配置（模型名、显卡开关）交给它。用测试仓共用的 ``test_context``，不新建生产上下文
——生产上下文构造时会装全局的鼠标键盘监听。
"""
from pathlib import Path

from one_dragon.utils import os_utils


def test_wiki_client_wiring(test_context, monkeypatch, tmp_path: Path) -> None:
    """两个服务持有同一个 wiki 客户端；取属性不建缓存目录。

    取之前删掉上下文身上已缓存的三个属性值让它重新算一遍；工作目录指到
    tmp_path，取完断言 tmp_path/.temp/game_data 不存在。不发真实网络请求：
    构造客户端不取数，且测试仓本来就拦着对外连接。
    """
    for name in ('wiki_client', 'character_service', 'light_cone_service'):
        monkeypatch.delattr(test_context, name, raising=False)
    monkeypatch.setattr(os_utils, 'get_work_dir', lambda: str(tmp_path))

    client = test_context.wiki_client
    character_service = test_context.character_service
    light_cone_service = test_context.light_cone_service

    assert character_service.wiki_client is client
    assert light_cone_service.wiki_client is client
    assert not (tmp_path / '.temp' / 'game_data').exists()


def test_yolo_detector_gets_model_config(test_context) -> None:
    """SrContext 构造检测器时把当前的模型配置交给它；断言两个值来自同一个
    上下文，不依赖本机配置的内容。接线断了 → 单独运行操作单元报「没配按需建
    用的模型名」，而检测器自己的测试都是自构造的、不会红。"""
    assert test_context.yolo_detector.sim_uni_model_name == test_context.model_config.sim_uni
    assert test_context.yolo_detector.sim_uni_gpu == test_context.model_config.sim_uni_gpu
