"""SrContext 上 wiki 取数客户端与两个服务的接线。

期望表现（SrContext.wiki_client / character_service / light_cone_service 三个属性的装配契约）：
两个服务持有的是同一个取数客户端；取这三个属性不建磁盘缓存目录（目录由客户端
首次写缓存时才建）。用测试仓共用的 ``test_context``，不新建生产上下文——生产上下文
构造时会装全局的鼠标键盘监听。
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
