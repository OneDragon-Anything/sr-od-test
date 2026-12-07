"""光锥识别模板的单测。

锁的内容（命名约定即注册表；读仓内真实模板资产）：
- 卡面库与光锥数据一致：目录名集合 == 非空 id 光锥集合（空 id 光锥
  国际服未同步不入库，白名单随 test_light_cone_service 同步收紧）；
- 遍历条目自洽：template_id == 光锥 id，raw 可加载。

自建 service 实例（零 ctx）——构造只注入 TemplateLoader，契约可独立验证。
"""

from one_dragon.base.screen.template_loader import TemplateLoader
from sr_od.services.light_cone.light_cone_service import LightConeService


def test_card_faces_matches_light_cones() -> None:
    """卡面库目录名集合等于非空 id 的光锥集合；每个条目的 template_id 就是它那把光锥的 id。"""
    service = LightConeService(TemplateLoader())
    entries = service.card_faces
    expected = {c.id: c for c in service.light_cones if c.id}
    assert {e.template_id for e in entries} == set(expected)
    for e in entries:
        assert e.light_cone.id == e.template_id
        assert e.info.raw is not None
