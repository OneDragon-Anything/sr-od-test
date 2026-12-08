"""gen_plaza_spot_lights:DESC_SUPPLEMENTS(官方效果止于冒号的主角光环,冒号后接社区 wiki 转录的正文)。

出处 = gen_plaza_spot_lights.py 里 DESC_SUPPLEMENTS 与 full_desc/check_supplements 的注释(单一源)。
合成 config 条目直调,不读 .debug 面的缓存。

锁三件事:
1. 补全表的每一条都接得上:id 在已生成的注册表里,注册表的效果以「冒号 + 补全正文」结尾;
2. 条目从 config 消失(版本更新后)直接报错,不把旧文字带进新数据;
3. 官方把效果写全(不再止于冒号)的条目不重复接补全。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

from sr_od.services.currency_war.currency_war_service import CurrencyWarService


def _load_gen_module():
    """从仓库根定位 skills 脚本并加载(sr-od-test 独立仓,无包路径可达)。"""
    for anc in Path(__file__).resolve().parents:
        path = anc / 'skills' / 'sr-od-dev-currency-war' / 'scripts' / 'gen_plaza_spot_lights.py'
        if path.is_file():
            spec = importlib.util.spec_from_file_location('_gen_plaza_spot_lights_under_test', path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    raise AssertionError('自 __file__ 向上找不到 gen_plaza_spot_lights.py(仓库根?)')


def test_supplements_join_registry_and_only_while_needed() -> None:
    """补全表逐条接在注册表效果的冒号后;id 从 config 消失报错;官方写全的不重复接。"""
    gen = _load_gen_module()
    assert gen.DESC_SUPPLEMENTS, '补全表为空,这条测试和 DESC_SUPPLEMENTS 一起删'
    by_id = {x.id: x for x in CurrencyWarService().spot_lights}
    for sid, text in gen.DESC_SUPPLEMENTS.items():
        assert by_id[sid].desc.endswith('：' + text), sid

    gone = [{'id': '999999', 'name': '别的光环', 'desc': '造成100%伤害。',
             'tag_list': [], 'suitable_role_list': []}]
    try:
        gen.check_supplements(gone)
    except RuntimeError as e:
        assert '不在 config' in str(e)
    else:
        raise AssertionError('补全表的 id 不在 config 里应 RuntimeError')

    sid = next(iter(gen.DESC_SUPPLEMENTS))
    completed = {'id': sid, 'name': '写全了', 'desc': '获得羁绊【X】：官方自己写全的效果。',
                 'tag_list': [], 'suitable_role_list': []}
    assert gen.full_desc(completed) == '获得羁绊【X】：官方自己写全的效果。'
