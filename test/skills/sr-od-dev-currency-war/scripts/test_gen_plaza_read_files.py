"""gen_plaza_read_files:「读的顺序」的排法(candidate_order)和进度文件的读法(parse_progress)。

出处 = skills/sr-od-dev-currency-war/references/写阵容攻略的流程.md 第 2 节(一篇的帖先排好读的先后、
只细读前面一部分;子 agent 在进度文件里记每一帖的结果)和任务书模板第 4 节(进度那一行的写法);
排法的单一源 = gen_plaza_read_files.py 里 candidate_order 的 docstring。
合成原始记录和进度文件直调,不读 .debug 面的数据。

锁四件事:
1. 名额:帖数超过 CANDIDATE_MAX 时只排这么多,各档按帖数占的比例分;
2. 档内先后:作者说明字数多的在前,一样长按使用数;
3. 交错:读前面任何一段停下,各档读到的帖数和整篇的比例相差不超过 1 帖;
4. 进度文件每一帖最后记的结果:三种结果各认得出,攻略 id 外面有没有方括号都认,同一帖记了几行以最后一行
   为准,文件不存在当没有——细读完出的那份统计只算「已细读」的帖,这里认错了,统计就多算或者漏算帖。
"""

from __future__ import annotations

import importlib.util
from collections import Counter
from pathlib import Path


def _load_gen_module():
    """从仓库根定位 skills 脚本并加载(sr-od-test 独立仓,无包路径可达)。"""
    for anc in Path(__file__).resolve().parents:
        path = anc / 'skills' / 'sr-od-dev-currency-war' / 'scripts' / 'gen_plaza_read_files.py'
        if path.is_file():
            spec = importlib.util.spec_from_file_location('_gen_plaza_read_files_under_test', path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    raise AssertionError('自 __file__ 向上找不到 gen_plaza_read_files.py(仓库根?)')


def _post(guide_id: str, combo_count: int, text_length: int, use: int = 0) -> tuple[str, dict]:
    """一帖的原始记录:终局名单上连击 combo_count 人、作者说明 text_length 个字、使用数 use。"""
    record = {
        'description': '字' * text_length,
        'game_data': {'recent_interact': {'use': use}},
        'tourn_detail': {'role_stages': [{
            'stage': 'Final',
            'traits': [{'trait_name': '连击', 'current_role_count': combo_count}],
            'front_roles': [],
            'back_roles': [],
        }]},
    }
    return guide_id, record


def test_candidate_order_quota_order_and_interleave(monkeypatch):
    rf = _load_gen_module()
    cap = 20
    monkeypatch.setattr(rf, 'CANDIDATE_MAX', cap)
    # 三档共 50 帖,超过上限:名额按 30:15:5 分,应是 12、6、2。
    posts = (
        # 连击 4 人:说明一样长,使用数一个比一个少 → 前面的排前面。
        [_post(f'aaaa{i:04d}', 4, 10, use=100 - i) for i in range(30)]
        # 连击 6 人:说明一个比一个短 → 前面的排前面。
        + [_post(f'bbbb{i:04d}', 6, 20 - i) for i in range(15)]
        + [_post(f'cccc{i:04d}', 8, 1) for i in range(5)]
    )
    ordered = rf.candidate_order(posts, '连击')
    ids = [guide_id for guide_id, _ in ordered]

    assert len(ordered) == cap
    quotas = Counter(guide_id[0] for guide_id in ids)
    assert quotas == {'a': 12, 'b': 6, 'c': 2}

    # 档内先后:说明一样长的按使用数,说明长短不一的按字数。
    assert [guide_id for guide_id in ids if guide_id[0] == 'a'] == [f'aaaa{i:04d}' for i in range(12)]
    assert [guide_id for guide_id in ids if guide_id[0] == 'b'] == [f'bbbb{i:04d}' for i in range(6)]

    # 交错:前面任何一段里,各档的帖数都贴着整篇的比例。
    for size in range(1, len(ids) + 1):
        seen = Counter(guide_id[0] for guide_id in ids[:size])
        for mark, quota in (('a', 12), ('b', 6), ('c', 2)):
            assert abs(seen[mark] - size * quota / cap) <= 1, (size, mark, seen)


def test_parse_progress_reads_last_result_of_each_post(tmp_path):
    rf = _load_gen_module()
    path = tmp_path / '进度.md'
    path.write_text('\n'.join([
        '# 《某一篇》细读进度',
        '',
        '- [23:26] 6af3d234 已细读',
        '- [23:29] [6af3d9d4] 已细读（补读）',
        '- [23:30] 6af3efd6 跳过：娱乐玩法',
        '- [23:31] 6af3f30a 卡住：查不到原文',
        '- [23:32] 6af3f30a 已细读',
        '- [06:41] 收尾：交总结报告',
    ]), encoding='utf-8')

    assert rf.parse_progress(path) == {
        '6af3d234': '已细读',
        '6af3d9d4': '已细读',
        '6af3efd6': '跳过',
        '6af3f30a': '已细读',
    }
    assert rf.parse_progress(tmp_path / '没有这个文件.md') == {}
