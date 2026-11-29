"""lint_comp_guide:阵容攻略写法检查的机器读法。

出处 = skills/sr-od-currency-war/design/阵容攻略怎么写.md 里看字面就能查的规矩(禁用词、七章标题、篇首三行、
第 6 章小节、站位表、最后一章的表);脚本的 docstring 列了查什么、不查什么。
全部用内存里的字符串,不读仓里的攻略、不写文件。

锁两件事:
1. 照规范写的样例一条不报(规范允许的写法不能被误报,否则每篇都得人工分辨真假);
2. 每一种毛病都报得出、报在对应的那一行(漏一种,这种规矩就回到靠人记)。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path


def _load_lint_module():
    """从仓库根定位 skills 脚本并加载(sr-od-test 独立仓,无包路径可达)。"""
    for anc in Path(__file__).resolve().parents:
        path = anc / 'skills' / 'sr-od-dev-currency-war' / 'scripts' / 'lint_comp_guide.py'
        if path.is_file():
            spec = importlib.util.spec_from_file_location('_lint_comp_guide_under_test', path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    raise FileNotFoundError('lint_comp_guide.py not found')

CLEAN = """# 样例阵容

版本基准：v4.7「入画奇航」赛季。
使用占比：这个赛季的攻略帖里，终局是这套阵容的约 2%。
目录：1 构筑思路 / 2 终局组合（一套） / 3 运营节奏 / 4 对这个阵容有特殊好处的星徽 / 5 手动战斗的可提升点 / 6 贯穿一局的几件事 / 7 对这个阵容有利、有害的东西

这个阵容靠甲打伤害。

## 1. 构筑思路

## 2. 终局组合（一套）

## 3. 运营节奏

## 4. 对这个阵容有特殊好处的星徽

## 5. 手动战斗的可提升点

## 6. 贯穿一局的几件事

### 6.1 甲追到 3 星

### 6.2 商店要到几级

### 6.3 站位

| 站位 | 角色 |
| --- | --- |
| 前台 | 甲 |
| 后台 | 乙 |
| 两边都能站 | 丙 |

### 6.4 队友的星级

### 6.5 装备先给谁

### 6.6 羁绊凑到几档

## 7. 对这个阵容有利、有害的东西

主角选甲。

| 种类 | 名字 | 关系 | 原因 |
| --- | --- | --- | --- |
| 投资环境 | 某环境 | 有它更强 | 甲是 3 费，正好用上 |
| 敌方词缀 | 某词缀 | 有它别玩 | 甲靠速度，它降速度 |
"""


def test_clean_sample_has_no_finding():
    lint = _load_lint_module()
    assert lint.lint_lines(CLEAN.splitlines()) == []


def test_each_violation_is_reported_on_its_line():
    lint = _load_lint_module()
    replacements = {
        '版本基准：v4.7「入画奇航」赛季。': '版本基准：v4.7「入画奇航」赛季。\n数据拷贝仪（俗称「复制」）',
        '使用占比：这个赛季的攻略帖里，终局是这套阵容的约 2%。': '使用占比：这个赛季 100 篇里，有 2 篇，约 2%。\n依据：2 帖。',
        '目录：1 构筑思路': '目录：9 构筑思路',
        '## 2. 终局组合（一套）': '## 2. 终局组合',
        '### 6.1 甲追到 3 星': '### 6.1 甲的星级\n### 6.7 主角光环',
        '| 站位 | 角色 |': '| 排 | 角色 |',
        '| 后台 | 乙 |': '| 后台 | 乙 | 多余的一栏',
        '| 两边都能站 | 丙 |': '',
        '| 敌方词缀 | 某词缀 | 有它别玩 | 甲靠速度，它降速度 |': '| 敌方词缀 | 某词缀 | 有它难受 | 作者说的 |',
    }
    text = CLEAN
    for old, new in replacements.items():
        assert old in text
        text = text.replace(old, new)
    found = lint.lint_lines(text.splitlines())

    messages = [message for _, message in found]
    for expected in (
        '「俗称」', '「帖」', '「依据」', '不写篇数', '「目录」', '第 2 章的标题不对',
        '小节标题只能是六种,现在是「甲的星级」', '现在是「主角光环」', '站位表的表头', '站位表的正文应是三行', '有 3 栏',
        '「有它难受」不是规定的写法', '「作者」',
    ):
        assert any(expected in message for message in messages), expected
    # 禁用词报在它所在的那一行:数据拷贝仪那行是第 4 行。
    assert (4, '出现了不该写的词「俗称」') in found
