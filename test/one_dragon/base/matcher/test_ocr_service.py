"""识别服务（OcrService）怎么裁剪、怎么缓存。

识别器用替身：只记每次收到的图的尺寸和不同颜色的个数，固定返回一个字 'T'（在收到的图上的框是 (20,20)-(60,36)）。
"""
import numpy as np

from one_dragon.base.geometry.rectangle import Rect
from one_dragon.base.matcher.ocr.ocr_match_result import OcrMatchResult
from one_dragon.base.matcher.ocr.ocr_matcher import OcrMatcher
from one_dragon.base.matcher.ocr.ocr_service import OcrService


class _RecordingMatcher(OcrMatcher):

    def __init__(self):
        super().__init__()
        self.shapes: list[tuple[int, int]] = []   # 每次收到的 (高, 宽)
        self.colours: list[int] = []   # 每次收到的图里有几种不同的颜色

    def ocr(self, image, threshold: float = 0, merge_line_distance: float = -1):
        self.shapes.append((image.shape[0], image.shape[1]))
        self.colours.append(len(np.unique(image.reshape(-1, image.shape[2]), axis=0)))
        return [OcrMatchResult(c=1.0, x=20, y=20, w=40, h=16, data='T')]


def _make_service() -> tuple[OcrService, _RecordingMatcher]:
    matcher = _RecordingMatcher()
    return OcrService(ocr_matcher=matcher), matcher


def _make_image() -> np.ndarray:
    return np.full((300, 400, 3), 200, dtype=np.uint8)


def test_full_image_ocr_once_reused_across_rects() -> None:
    """整张识别：同一张截图只识别一次，收到的恒为整帧，后面的框复用这一次的结果。"""
    svc, matcher = _make_service()
    screen = _make_image()
    svc.get_ocr_result_list(image=screen, crop_first=False)
    svc.get_ocr_result_list(image=screen, rect=Rect(100, 100, 180, 140), crop_first=False)
    svc.get_ocr_result_list(image=screen, rect=Rect(200, 200, 260, 240), crop_first=False)
    assert matcher.shapes == [(300, 400)]


def test_full_image_result_mostly_outside_rect_is_dropped() -> None:
    """整张识别：一条结果的框要有七成以上落在查询的框里才返回。框太窄、装不下文字时什么都读不到。"""
    svc, _ = _make_service()
    screen = _make_image()
    # 'T' 的框是 (20,20)-(60,36)；(15,15)-(65,45) 把它整个装下
    assert len(svc.get_ocr_result_list(image=screen, rect=Rect(15, 15, 65, 45), crop_first=False)) == 1
    svc.clear_cache()
    # (25,25)-(35,35) 只搭到 'T' 的左上角，不到两成
    assert svc.get_ocr_result_list(image=screen, rect=Rect(25, 25, 35, 35), crop_first=False) == []


def test_crop_first_crops_each_rect_and_caches_per_rect() -> None:
    """先裁剪：每个框各识别一次，收到的图恰好是框的大小。同一个框再查复用，换一个框重新识别。"""
    svc, matcher = _make_service()
    screen = _make_image()
    rect = Rect(100, 100, 180, 140)
    svc.get_ocr_result_list(image=screen, rect=rect)
    svc.get_ocr_result_list(image=screen, rect=rect)
    svc.get_ocr_result_list(image=screen, rect=Rect(200, 200, 260, 240))
    assert matcher.shapes == [(40, 80), (40, 60)]


def test_crop_first_with_color_range_feeds_filtered_crop() -> None:
    """先裁剪加颜色范围：识别器收到的图裁过也过滤过（只剩黑白两色），结果的坐标换算回整帧。"""
    svc, matcher = _make_service()
    screen = _make_image()                     # 灰底，不在颜色范围内
    screen[110:130, 110:130] = (0, 0, 0)       # 黑块，在范围内
    screen[110:130, 140:160] = (255, 0, 0)     # 红块，不在范围内
    results = svc.get_ocr_result_list(image=screen, rect=Rect(100, 100, 180, 140),
                                      color_range=[[0, 0, 0], [60, 60, 60]])
    assert matcher.shapes == [(40, 80)]
    assert matcher.colours == [2]   # 没过滤的话是灰、黑、红三种
    assert (results[0].x, results[0].y) == (120, 120)   # 收图上的 (20,20) 加上框的左上角 (100,100)
