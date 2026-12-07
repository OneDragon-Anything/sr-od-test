"""遗器识别模板的单测。

锁的内容（命名约定即注册表；读仓内真实模板资产）：
- 模板库与遗器数据一致：目录名集合 == 非空 id 套装 × 部位组合的全集
  （空 id 套装国际服未同步不入库，白名单随 test_relic_service 同步收紧）；
- 遍历条目自洽：template_id == 套装 id + 部位英文段，raw 可加载。

自建 service 实例（零 ctx）——构造只注入 TemplateLoader，契约可独立验证。
"""

from one_dragon.base.screen.template_loader import TemplateLoader
from sr_od.services.relic.relic_def import RELIC_POS_EN
from sr_od.services.relic.relic_service import RelicService
from sr_od.services.relic.relic_templates import (
    RELIC_TEMPLATE_SUB_DIR,
    relic_template_id,
)


def test_card_faces_matches_relic_sets() -> None:
    """模板库目录名集合等于「有 id 的套装 × 部位」的全集；每个条目指向的套装和单件就是数据里那两个对象。"""
    service = RelicService(TemplateLoader())
    entries = service.card_faces
    expected = {
        relic_template_id(relic_set, piece.pos): (relic_set, piece)
        for relic_set in service.relic_sets if relic_set.id
        for piece in relic_set.pieces
    }
    assert {e.template_id for e in entries} == set(expected)
    for e in entries:
        relic_set, piece = expected[e.template_id]
        assert e.relic_set is relic_set
        assert e.piece is piece
        assert e.template_id == f'{relic_set.id}_{RELIC_POS_EN[piece.pos]}'
        assert e.info.raw is not None


def test_sub_dir_and_id_formula() -> None:
    """分类目录名与公式基准锚点（防目录改名/公式漂移无声破裂）。"""
    assert RELIC_TEMPLATE_SUB_DIR == 'relic_icon'
    wakka = next(s for s in RelicService().relic_sets if s.set_name == '生命的翁瓦克')
    assert relic_template_id(wakka, 5) == 'sprightlyvonwacq_planarsphere'
