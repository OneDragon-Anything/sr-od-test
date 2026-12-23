"""``_trial_badge_hit_in_crop`` 试用标签识别的核心表现测试。

锁的两端表现(命中 = 搜索带最高分 ≥ 采信线 ``_TRIAL_BADGE_TM_THRESH``):
- 亮底立绘的带标签牌命中:标签背后是浅色立绘的卡是模板匹配最容易
  掉分的形态(边缘多带卡面背景会把分数拖到线下),只留标签本体的
  模板必须仍命中;
- 不带标签的牌不命中(样本 = 商店展开帧全量扫描中不带标签牌的
  最高分,0 误报防线)。

fixture = 商店牌整卡裁片(webp 无损,坐标系同画面档「商店牌-N」rect;
搜索带由被测函数按 ``_TRIAL_BADGE_SUB_RECT`` 相对偏移自取,模板经生产
路径 TemplateLoader 真加载):
- 试用火花亮底帧-牌4.webp:商店第 4 槽角色卡,右上角红底白字「试用」
  标签,标签背后是浅色(银白)头发立绘;
- 无标签最高分牌.webp:商店第 5 槽角色卡,右上角无标签。
"""

from pathlib import Path

from cv2.typing import MatLike

from sr_od.application.currency_war.obs import cw_observation as obs

_FIXTURE_DIR = (Path(__file__).resolve().parent / 'fixtures')


def _load_crop(name: str) -> MatLike:
    from one_dragon.utils import cv2_utils
    img = cv2_utils.read_image(str(_FIXTURE_DIR / name))
    assert img is not None, f'fixture 缺失: {_FIXTURE_DIR / name}'
    assert img.ndim == 3, f'fixture 非 3 通道: {name}'
    return img


def test_badged_light_background_card_hits() -> None:
    """亮底带「试用」标签牌 → 命中(旧松模板 0.5507 漏检的故障形态回归)。"""
    crop = _load_crop('试用火花亮底帧-牌4.webp')
    assert obs._trial_badge_hit_in_crop(crop) is True


def test_top_scoring_non_badged_card_misses() -> None:
    """无标签牌(全量扫描中不带标签牌的最高分样本)→ 不命中(0 误报防线)。"""
    crop = _load_crop('无标签最高分牌.webp')
    assert obs._trial_badge_hit_in_crop(crop) is False
