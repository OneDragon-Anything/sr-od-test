"""SR 测试公共脚手架:MockController + SrTestContext + test_context fixture。

从 ZZZ(`zzz-od-test/test/conftest.py`)同步、SrContext 适配。供 fixture-driven op
流程测试(`test/harness/fixture_controller.py`)使用 —— 跑多节点 op 的完整 ``execute``。

所有测试用 pytest 函数风格 + 本文件 fixture(``test/__init__.py`` 的 ``SrTestBase`` 已废弃移除):

- ``test_context``(session):session 级 ``SrTestContext``,ctx/OCR 只 init 一次复用
  (替代旧 ``SrTestBase`` 每 test 方法重初始化 —— 那是测试慢的根因);
- ``test_image_dir``:测试模块所在目录,读本地 png(替代旧 ``SrTestBase.get_test_image``);
- 端到端 flow 测试(``test/harness/fixture_controller.py``)也用 ``test_context``。

适配 ZZZ 的主要差异:

- ``ZContext`` → ``SrContext``;``ctx.init`` → SR 的分步
  (``init_by_config`` + ``load_instance_config`` + ``ocr.init_model``);
- ``MockController.get_screenshot`` 返回 ``mock_screenshot``(经基类 ``screenshot``
  包成 ``(time, img)`` 元组,匹配 ``ControllerBase`` 签名)。
"""

import copy
import hashlib
import inspect
import logging
import os
import re
import time
import warnings
from collections import OrderedDict
from collections.abc import Callable, Iterator
from functools import cached_property, wraps
from pathlib import Path
from types import FunctionType, ModuleType

import cv2
import numpy as np
import pytest
from cv2.typing import MatLike

from one_dragon.base.controller.controller_base import ControllerBase
from one_dragon.base.geometry.point import Point
from one_dragon.base.geometry.rectangle import Rect
from one_dragon.base.matcher.ocr.ocr_match_result import OcrMatchResult
from one_dragon.base.operation.application.plugin_info import PluginSource
from one_dragon.base.push.push_config import PushProxy
from one_dragon.envs.env_config import ProxyTypeEnum
from one_dragon.envs.ghproxy_service import GhProxyService
from one_dragon.utils import cv2_utils, file_utils
from one_dragon.utils.log_utils import (
    LoggerConfig,
    configure_logger,
    get_log_file_path,
)
from one_dragon.utils.log_utils import log as framework_log
from sr_od.config.game_config import GameConfig
from sr_od.context.sr_context import SrContext

# --------------------------------------------------------------------------- #
# 测试进程日志隔离(conftest 导入期生效,早于任何测试/ctx 初始化)
# --------------------------------------------------------------------------- #
# 职责划分(文件即进程身份):GUI/调度器→log.txt;MCP server→mcp_server.log。
# pytest 进程默认**不写任何共享日志文件**(挂一个框架持有的 NullHandler 占位,
# 防止后续 import 侧的 ``log = get_logger`` 重新挂默认 log.txt 句柄):
#
#   治理(WinError 32 四度实证):轮转型 FileHandler 的换名在 Windows 上
#   只要文件被任何进程打开即抛 PermissionError(32)。修前 pytest 全部进程共用
#   .log/test.log,与并行的 sim 批/regen 进程在午夜轮转窗口互踩 → 测试随机红
#   (非代码错误)。测试日志无运维价值(排查时临时开),最彻底的隔离 =
#   测试进程退出「共享日志写入方」集合 —— 零句柄,零竞态面。
#
# 逃生口:设环境变量 ``SR_TEST_LOG_FILE=1`` 时仍走旧路径(.log/test.log,
# 现已换 SafeTimedRotatingFileHandler,轮转被占用会退避重试+推迟而非报错),
# 用于排查具体测试的框架日志流向。
_test_keep_file_log = bool(os.environ.get('SR_TEST_LOG_FILE'))
if _test_keep_file_log:
    configure_logger(
        framework_log,
        LoggerConfig(
            log_file_path=get_log_file_path(default_name='test.log'),
            add_console_handler=False,
            propagate=False,
        ),
    )
else:
    # 默认分支:本进程不落盘。用「关闭全部框架托管 handler + 挂框架持有的
    # NullHandler」表达;占位 owner 标记让 get_or_create_logger 认为
    # 'OneDragon' 已初始化,后续 import 不再挂默认 log.txt 的 handler。
    from one_dragon.utils.log_utils import _close_managed_handlers

    _close_managed_handlers(framework_log)
    _null_handler = logging.NullHandler()
    _null_handler._one_dragon_logger_owner = framework_log.name  # noqa: SLF001
    framework_log.addHandler(_null_handler)
    framework_log.propagate = False
# 降噪(模块级,对**所有**测试生效——纯逻辑测试不依赖 test_context
# fixture,放 fixture 里单独跑它们时拦不住):逐决策 INFO 一轮全量写
# 100MB+ test.log(实测:高频决策日志占 75%+)。
# 排查具体测试时临时设 SR_TEST_LOG_FILE=1 并把本行改回 logging.INFO 重跑
# (日志仍走 .log/test.log,恢复 INFO 量级)。
framework_log.setLevel(logging.WARNING)


# --------------------------------------------------------------------------- #
# 测试进程降优先级(conftest 导入期生效,早于任何测试/ctx 初始化)
# --------------------------------------------------------------------------- #
# 跑测试常与游戏/实机局同机:pytest 进程(xdist worker 各自 import conftest,
# 全部覆盖)整体降到 BELOW_NORMAL —— 机器空闲时几乎零成本(空闲核不受
# 优先级影响),同机有游戏在跑时调度器自动把 CPU 让给游戏线程。实测全量
# 快速集平均仅 ~1.3 核,此改动针对的是正常优先级下 16 线程 ORT 推理突发
# 对游戏线程的挤压。逃生口:基准对比时设 SR_TEST_NORMAL_PRIORITY=1。
if not os.environ.get('SR_TEST_NORMAL_PRIORITY'):
    try:
        import psutil

        try:
            psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
        except AttributeError:
            psutil.Process().nice(10)  # 非 Windows:BELOW_NORMAL 常量不存在
    except Exception:
        pass  # 受限环境降不了优先级,不阻塞测试


# --------------------------------------------------------------------------- #
# 线程数封顶 + 样本图解码缓存(conftest 导入期生效,早于任何测试/ctx 初始化)
# --------------------------------------------------------------------------- #
# 图像库、推理库、numpy 底层计算库默认按逻辑处理器数开线程,测试一跑就是全核突发,
# 同机玩游戏会卡。封顶后算图最多用 SR_TEST_MAX_THREADS 个线程。
# 逃生口:基准对比时设 SR_TEST_NO_THREAD_CAP=1。
_MAX_THREADS: int = int(os.environ.get('SR_TEST_MAX_THREADS', '4'))
if not os.environ.get('SR_TEST_NO_THREAD_CAP') and _MAX_THREADS > 0:
    try:
        import cv2

        cv2.setNumThreads(_MAX_THREADS)
    except Exception:
        pass
    try:
        import threadpoolctl

        threadpoolctl.threadpool_limits(limits=_MAX_THREADS)
    except Exception:
        pass
    try:
        from onnxocr import inference_engine

        _orig_session_options = inference_engine._default_session_options  # noqa: SLF001

        def _capped_session_options():  # noqa: ANN202
            opts = _orig_session_options()
            opts.intra_op_num_threads = _MAX_THREADS
            opts.inter_op_num_threads = 1
            return opts

        inference_engine._default_session_options = _capped_session_options  # noqa: SLF001
    except Exception:
        pass

# 存档样本图反复从磁盘解码占全量约一成时间。样本目录只读,按「路径 + 修改时间 + 大小」
# 缓存解码结果;返回副本,调用方原地改写不会污染缓存。
_TEST_REPO_DIR: str = os.path.normcase(str(Path(__file__).resolve().parent.parent.parent)) + os.sep
_fixture_image_cache: OrderedDict[tuple[str, int, int], MatLike] = OrderedDict()
_FIXTURE_IMAGE_CACHE_MAX: int = 160
_orig_read_image = cv2_utils.read_image


def _image_digest(image: MatLike) -> str:
    """图片内容摘要,每次现算(调用方可能原地改过图,不能按对象记住)。
    大图先按 4×4 格取平均再算:整帧逐字节算一次要十几毫秒;取平均后任何一处改动都会带进结果。"""
    body = image
    if image.size > 65536 and image.ndim >= 2 and min(image.shape[:2]) >= 8:
        h, w = image.shape[:2]
        try:
            body = cv2.resize(image, (w // 4, h // 4), interpolation=cv2.INTER_AREA)
        except cv2.error:
            body = image
    return hashlib.sha256(
        f'{image.shape}|{image.dtype.str}|'.encode() + np.ascontiguousarray(body).tobytes()
    ).hexdigest()


_ocr_digest_by_obj: OrderedDict[int, tuple[MatLike, str]] = OrderedDict()


def _ocr_digest(image: MatLike) -> str:
    """文字识别缓存用的图片摘要:同一张整帧连着识别上百个区域,按对象记住、只算一次(只留最近 8 个对象)。"""
    cached = _ocr_digest_by_obj.get(id(image))
    if cached is not None and cached[0] is image:
        _ocr_digest_by_obj.move_to_end(id(image))
        return cached[1]
    digest = _image_digest(image)
    _ocr_digest_by_obj[id(image)] = (image, digest)
    while len(_ocr_digest_by_obj) > 8:
        _ocr_digest_by_obj.popitem(last=False)
    return digest


def _read_fixture_image_cached(file_path: str) -> MatLike | None:
    """样本目录下的图只解码一次;目录外的读取原样透传。"""
    if not os.path.normcase(os.path.abspath(file_path)).startswith(_TEST_REPO_DIR):
        return _orig_read_image(file_path)
    try:
        stat = os.stat(file_path)
        key = (file_path, stat.st_mtime_ns, stat.st_size)
        cached = _fixture_image_cache.get(key)
        if cached is None:
            cached = _orig_read_image(file_path)
            if cached is None:
                return None
            _fixture_image_cache[key] = cached
            while len(_fixture_image_cache) > _FIXTURE_IMAGE_CACHE_MAX:
                _fixture_image_cache.popitem(last=False)
        _fixture_image_cache.move_to_end(key)
        return cached.copy()
    except OSError:
        return _orig_read_image(file_path)


cv2_utils.read_image = _read_fixture_image_cached  # type: ignore[assignment]


def _cache_template_listing() -> None:
    """模板清单(``assets/template`` 下两级目录逐个查盘)扫一遍要两秒多,光锥、遗器两个模板库各扫一遍;只扫一次。"""
    from one_dragon.base.screen.template_loader import TemplateLoader

    original = TemplateLoader.get_all_template_info_from_disk
    listing: dict[tuple[bool, bool], list] = {}

    def cached(self: TemplateLoader, need_raw: bool = True, need_config: bool = False) -> list:
        if (need_raw, need_config) not in listing:
            listing[(need_raw, need_config)] = original(self, need_raw, need_config)
        return list(listing[(need_raw, need_config)])

    TemplateLoader.get_all_template_info_from_disk = cached  # type: ignore[method-assign]


_cache_template_listing()


class _PathLookupProxy:
    """``os.path`` 的替身:模板目录下的「在不在」查快照,其余原样转给真的 ``os.path``。"""

    def __init__(self, real: object, root: str, dirs: set[str], entries: dict[str, set[str]]) -> None:
        self._real: object = real
        self._root: str = root
        self._dirs: set[str] = dirs
        self._entries: dict[str, set[str]] = entries

    def _key(self, path: object) -> str | None:
        try:
            key = os.path.normcase(os.path.abspath(path))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return None
        return key if key == self._root or key.startswith(self._root + os.sep) else None

    def _listed(self, path: object) -> tuple[str, bool] | None:
        """路径在快照范围内时返回 (规范路径, 快照里有没有它这一层)。"""
        key = self._key(path)
        if key is None:
            return None
        parent, _, name = key.rpartition(os.sep)
        if key in self._dirs:
            return key, True
        return key, parent in self._entries and name in self._entries[parent]

    def exists(self, path: object) -> bool:
        listed = self._listed(path)
        if listed is None:
            return os.path.exists(path)  # type: ignore[arg-type]
        return listed[1]

    def isdir(self, path: object) -> bool:
        listed = self._listed(path)
        if listed is None or (listed[1] and listed[0] not in self._dirs):
            return os.path.isdir(path)  # type: ignore[arg-type]
        return listed[1]

    def __getattr__(self, name: str) -> object:
        return getattr(self._real, name)


class _OsProxy:
    """``os`` 模块的替身:只换 ``path``,其余属性原样转给真的 ``os``。"""

    def __init__(self, real: object, path_proxy: _PathLookupProxy) -> None:
        self._real: object = real
        self.path: _PathLookupProxy = path_proxy

    def __getattr__(self, name: str) -> object:
        return getattr(self._real, name)


def _scan_dir(key: str, dirs: set[str], entries: dict[str, set[str]]) -> list[os.DirEntry[str]]:
    """列一遍目录,记下里面各项的名字,返回这一层各项(先记名字再交还,调用方接着往下遍历)。"""
    found: list[os.DirEntry[str]] = list(os.scandir(key))
    entries[key] = {entry.name for entry in found}
    dirs.add(key)
    return found


def _snapshot_template_tree() -> None:
    """``assets/template`` 下有两千多个模板目录。扫模板清单时每个目录要查四五次「在不在」,
    每次都是一次系统调用,扫一遍两秒多。这里先把目录名和文件名各扫一遍记下来(约 0.1 秒),
    模板信息、路径拼接这两个模块在这棵目录里的查询改查记录;目录外的查询照旧。"""
    import os as os_module

    from one_dragon.base.screen import template_info
    from one_dragon.utils import os_utils

    root = os.path.normcase(os.path.abspath(os.path.join(os_utils.get_work_dir(), 'assets', 'template')))
    if not os.path.isdir(root):
        return
    dirs: set[str] = set()
    entries: dict[str, set[str]] = {}
    for sub in _scan_dir(root, dirs, entries):
        if not sub.is_dir():
            continue
        sub_key = os.path.normcase(os.path.abspath(sub.path))
        for template in _scan_dir(sub_key, dirs, entries):
            if template.is_dir():
                _scan_dir(os.path.normcase(os.path.abspath(template.path)), dirs, entries)
    proxy = _OsProxy(os_module, _PathLookupProxy(os.path, root, dirs, entries))
    template_info.os = proxy  # type: ignore[assignment]
    os_utils.os = proxy  # type: ignore[assignment]

    real_get_work_dir = os_utils.get_work_dir
    cached_work_dir: list[str] = []

    def get_work_dir() -> str:
        """工作目录没被显式设置时全程不变,算一次记住(原实现每次都去解析真实路径)。"""
        if os_utils._work_dir is not None:  # noqa: SLF001
            return real_get_work_dir()
        if not cached_work_dir:
            cached_work_dir.append(real_get_work_dir())
        return cached_work_dir[0]

    os_utils.get_work_dir = get_work_dir


_snapshot_template_tree()

_tpl_store_pool: dict[object, object] = {}


def _full_store_of(store_cls: type) -> object:
    """全库取测试上下文上的那一个(类名 ``LightConeService`` 对应属性 ``light_cone_service``),和被测代码读到的是同一个对象。"""
    from one_dragon.base.screen.template_loader import TemplateLoader

    attr = re.sub(r'(?<!^)(?=[A-Z])', '_', store_cls.__name__).lower()
    if _SESSION_CTX is not None and hasattr(type(_SESSION_CTX), attr):
        return getattr(_SESSION_CTX, attr)
    return store_cls(TemplateLoader())


def narrow_tpl_store(
    store_cls: type, keep_names: set[str], keep_icons: set[str], decoys: int = 3,
) -> object:
    """模板库的缩窄视图:卡面模板和角标模板只留点名的几件,再各补若干件诱饵。

    识别器照常跑真实的模板匹配和特征匹配,只是比对对象从全库缩到十几件。
    真帧冒烟用(锁「在真实画面上读得对」);全库区分度由 owner_match 的整库用例锁。
    """
    key = (store_cls, frozenset(keep_names), frozenset(keep_icons))
    if key in _tpl_store_pool:
        return _tpl_store_pool[key]
    full = _full_store_of(store_cls)
    names = set(full.tm_prep_tpls)
    assert keep_names <= names, f'模板库里没有这些名字: {keep_names - names}'
    kept = keep_names | set(sorted(names - keep_names)[:decoys])
    icons = set(full.icon_tpls)
    assert keep_icons <= icons, f'角标库里没有这些角色: {keep_icons - icons}'
    kept_icons = keep_icons | set(sorted(icons - keep_icons)[:decoys])
    view = copy.copy(full)
    view.__dict__['tm_prep_tpls'] = {k: v for k, v in full.tm_prep_tpls.items() if k in kept}
    view.__dict__['icon_tpls'] = {k: v for k, v in full.icon_tpls.items() if k in kept_icons}
    for derived in ('icon_feats', 'icon_hists'):
        view.__dict__.pop(derived, None)
    _tpl_store_pool[key] = view
    return view


def narrow_cw_frame_libraries(ctx: SrContext, monkeypatch: pytest.MonkeyPatch, equips: int = 24) -> None:
    """货币战争整帧读数用的装备模板库换成缩小的子集(按名字排序取前若干件)。

    给「锁编排、不锁认装备读数」的整帧流程测试用:读装备要对全库逐件比对,缩到二十几件后快好几倍。
    认装备在全库下读得对,由识别类测试锁。头像模板库不动:认不出的角色会让整帧回执变成不可用。
    """
    from sr_od.application.currency_war.obs import cw_equipment

    def first_n(library: dict | None, count: int) -> dict | None:
        if library is None:
            return None
        keep = set(sorted(library)[:count])
        return {name: item for name, item in library.items() if name in keep}

    monkeypatch.setattr(ctx, 'cw_equip_tm_grays',
                        first_n(cw_equipment.ensure_equip_tm_templates(ctx), equips), raising=False)
    monkeypatch.setattr(ctx, 'cw_equip_sift_templates',
                        first_n(cw_equipment.ensure_equip_sift_templates(ctx), equips), raising=False)


# --------------------------------------------------------------------------- #
# 纯函数结果缓存(测试侧性能层,不动生产代码)
# --------------------------------------------------------------------------- #
# 货币战争的真帧测试反复对同一批帧做头像特征匹配、装备模板匹配:输入相同、输出相同。
# 下面几个纯函数按入参内容缓存结果。模块里有函数被测试替换时绕过缓存
# (替换内部函数来造故障的测试必须真跑)。
_tuple_key_cache: OrderedDict[int, tuple[tuple, tuple]] = OrderedDict()
_pristine_by_module: dict[int, dict[str, object]] = {}


def _content_key(value: object) -> tuple:
    """缓存键用的取值指纹:数组按内容摘要,元组按对象只算一次,字典和列表每次现算(可能被原地改过)。"""
    if isinstance(value, np.ndarray):
        return ('array', value.shape, _image_digest(value))
    if isinstance(value, tuple):
        cached = _tuple_key_cache.get(id(value))
        if cached is None or cached[0] is not value:
            cached = (value, ('seq',) + tuple(_content_key(item) for item in value))
            _tuple_key_cache[id(value)] = cached
            while len(_tuple_key_cache) > 4096:
                _tuple_key_cache.popitem(last=False)
        return cached[1]
    if isinstance(value, dict):
        return ('dict', frozenset((k, _content_key(v)) for k, v in value.items()))
    if isinstance(value, list):
        if len(value) > 4096:
            return ('id', id(value), len(value))
        return ('seq',) + tuple(_content_key(item) for item in value)
    if hasattr(value, 'pt') and hasattr(value, 'size'):
        return ('keypoint', value.pt, value.size, value.angle, value.octave, value.response)
    return ('value', repr(value)[:120])


def _copy_result(result: object) -> object:
    if isinstance(result, list):
        return list(result)
    if isinstance(result, dict):
        return {k: (list(v) if isinstance(v, list) else v) for k, v in result.items()}
    return result


def _module_untouched(module: ModuleType) -> bool:
    snapshot = _pristine_by_module[id(module)]
    current = vars(module)
    return all(current.get(k) is v for k, v in snapshot.items())


def _remember_module_functions(module: ModuleType) -> None:
    """记下模块里「会被识别读到的全局」此刻的样子:本模块自己定义的函数,和全大写命名的常量、对象(如算法实例)。

    从别的模块导入的记日志、截图这类函数常被测试整批打桩,不算改了识别逻辑,不记。
    """
    _pristine_by_module[id(module)] = {
        k: v for k, v in vars(module).items()
        if (isinstance(v, FunctionType) and v.__module__ == module.__name__)
        or (k.lstrip('_').isupper() and not isinstance(v, ModuleType | type))
    }


def _memoize_pure(
    module: ModuleType, names: tuple[str, ...],
    bypass: dict[str, Callable[..., bool]] | None = None,
) -> None:
    """把 ``module`` 里点名的纯函数换成按入参内容缓存的版本;``bypass`` 里的名字命中时不走缓存。"""
    bypass = bypass or {}
    caches: dict[str, dict[tuple, object]] = {name: {} for name in names}
    for name in names:
        original = getattr(module, name)

        @wraps(original)
        def wrapper(*args, _original=original, _name=name, **kwargs):  # noqa: ANN001, ANN202
            key = None
            if _module_untouched(module) and not (
                _name in bypass and bypass[_name](*args, **kwargs)
            ):
                key = (tuple(_content_key(a) for a in args),
                       tuple(sorted((k, _content_key(v)) for k, v in kwargs.items())))
                if key in caches[_name]:
                    return _copy_result(caches[_name][key])
            result = _original(*args, **kwargs)
            if key is not None:
                caches[_name][key] = _copy_result(result)
            return _copy_result(result)

        setattr(module, name, wrapper)
    _remember_module_functions(module)


def _memoize_equipped_read(module: ModuleType) -> None:
    """``read_equipped_below`` 按入参内容缓存;``deferred_logs`` 传了就把当时攒下的日志记录补进去。"""
    original = module.read_equipped_below
    cache: dict[tuple, tuple[dict, list]] = {}

    @wraps(original)
    def wrapper(*args, **kwargs):  # noqa: ANN001, ANN202
        logs = kwargs.get('deferred_logs', args[6] if len(args) > 6 else None)
        key = None
        if _module_untouched(module):
            key = (tuple(_content_key(a) for a in args[:6]),
                   tuple(sorted((k, _content_key(v)) for k, v in kwargs.items() if k != 'deferred_logs')),
                   logs is not None)
            if key in cache:
                result, appended = cache[key]
                if logs is not None:
                    logs.extend(appended)
                return _copy_result(result)
        mark = len(logs) if logs is not None else 0
        result = original(*args, **kwargs)
        if key is not None:
            cache[key] = (_copy_result(result), list(logs[mark:]) if logs is not None else [])
        return result

    module.read_equipped_below = wrapper
    _remember_module_functions(module)


def _install_pure_memos() -> None:
    from sr_od.application.currency_war.obs import (
        currency_war_char_id,
        cw_equipment,
        cw_node_icon_matcher,
        cw_synthesis_overlay_obs,
    )

    def _upscale_asked(*args, **kwargs) -> bool:  # noqa: ANN001, ANN002
        allow = args[5] if len(args) > 5 else kwargs.get('allow_upscale')
        return callable(allow)

    _memoize_pure(
        currency_war_char_id,
        ('sift_detect', '_score_all', 'identify_character', 'identify_hypotheses', 'load_avatar_templates'),
        bypass={'identify_character': _upscale_asked},
    )
    _memoize_pure(cw_equipment, ('_classify_cell',))
    _memoize_equipped_read(cw_equipment)
    _memoize_pure(cw_node_icon_matcher, ('collect_icon_peaks',))
    _memoize_pure(cw_synthesis_overlay_obs, ('find_button_candidates',))


_install_pure_memos()


class MockController(ControllerBase):
    """测试用假控制器。

    ``click`` 返回是否落在标准画面内;``get_screenshot`` 返回 ``mock_screenshot``
    (基类 ``screenshot`` 会包成 ``(time, img)`` 元组)。其余方法(``drag_to`` /
    ``input_str`` / ``scroll`` / ``close_game`` 等)沿用基类 ``pass`` 默认。

    op 会触达的 ``keyboard_controller`` / ``btn_controller`` / ``game_win`` 不在
    ``ControllerBase`` 上(属 ``SrPcController``),由 ``FixtureController``
    (``test/harness``)补全 stub。
    """

    def __init__(
        self,
        game_config: GameConfig,
        standard_width: int = 1920,
        standard_height: int = 1080,
    ) -> None:
        ControllerBase.__init__(self)
        self.game_config: GameConfig = game_config
        self.standard_width: int = standard_width
        self.standard_height: int = standard_height
        self.mock_screenshot: MatLike = None

    def click(
        self,
        pos: Point = None,
        press_time: float = 0,
        pc_alt: bool = False,
        gamepad_key: str | None = None,
    ) -> bool:
        if pos is None:
            return True
        return 0 <= pos.x < self.standard_width and 0 <= pos.y < self.standard_height

    def park_cursor(self, game_pos: Point,
                    before_wait: float = 0.0, after_wait: float = 0.2) -> None:
        """no-op(光标 parking 是真机 IO,测试无光标)。"""

    def get_screenshot(self, independent: bool = False) -> MatLike:
        return self.mock_screenshot


class SrTestContext(SrContext):
    """测试用 ``SrContext``:加存档截图读取。

    ``application_plugin_dirs`` 覆盖父类 —— 用 ``SrContext`` 的文件位置定位
    ``sr_od/application``(父类 ``OneDragonContext`` 默认按自身位置定位
    ``one_dragon``,测试会找错目录)。
    """

    def __init__(self) -> None:
        SrContext.__init__(self)
        # 生产上下文会启动 pynput 全局 mouse/keyboard 监听(Windows = 低级输入
        # 钩子:全系统每个输入事件都先过本进程的钩子线程)。测试进程 GIL 一忙
        # (sim 整局 / 模板匹配 / OCR 后处理),钩子线程被饿 → 全系统鼠标键盘
        # 冻结而画面正常(2026-10-24 实机事故:跑测试时游戏内鼠标不可操作,
        # CPU/GPU 均未打满)。测试进程用不到停机热键,构造后立即关掉;
        # 回归锁 = test/test_sr_test_context_no_input_hooks.py。
        # 必须走 _stop_btn_listener 而不是直接 stop:生产上下文是在 init() 末尾
        # 才启动监听器(下方 init_by_config 会调到),_stop_btn_listener 会置
        # 「已关闭」标志,之后 _start_btn_listener 不再启动;只 stop 的话 init()
        # 会把钩子重新装上,整个测试进程全程带着它。
        self._stop_btn_listener()
        self.controller: MockController | None = None

    @cached_property
    def application_plugin_dirs(self) -> list[tuple[Path, PluginSource]]:
        """覆盖父类,用 ``SrContext`` 文件位置定位 ``sr_od/application``。"""
        dirs: list[tuple[Path, PluginSource]] = []

        cls_file = inspect.getfile(SrContext)
        # sr_context.py → context/ → sr_od/
        parent_dir = Path(cls_file).parent.parent

        application_dir = parent_dir / 'application'
        if application_dir.is_dir():
            dirs.append((application_dir, PluginSource.BUILTIN))

        src_dir = file_utils.find_src_dir(cls_file)
        if src_dir is not None:
            project_root = src_dir.parent
            plugins_dir = project_root / 'plugins'
            if plugins_dir.is_dir():
                dirs.append((plugins_dir, PluginSource.THIRD_PARTY))

        return dirs

    def load_screen(self, screen_name: str, state: str) -> MatLike:
        """从中央存档 ``screens/<screen_name>/<state>.webp`` 读一张截图。

        Args:
            screen_name: 画面名(对应 docs/game/screens/ + screen_info,如 ``进入游戏``)。
            state: 子态可读名(如 ``点击进入``、``退出登录弹窗``),即存档文件名(不带后缀)。

        Returns:
            RGB 图像;底层 ``cv2_utils.read_image`` 支持中文路径 + webp。
        """
        screens_dir = Path(__file__).parent.parent / 'screens'
        path = screens_dir / screen_name / f'{state}.webp'
        assert path.exists(), f'存档截图不存在: {path}'
        return cv2_utils.read_image(str(path))

    def has_screen(self, screen_name: str, state: str) -> bool:
        """存档截图 ``screens/<screen_name>/<state>.webp`` 是否存在。

        缺 fixture 的用例用它 skip(而非 error);fixture 采到后自动恢复运行,无需改代码。
        """
        screens_dir = Path(__file__).parent.parent / 'screens'
        return (screens_dir / screen_name / f'{state}.webp').exists()

    def mock_screen(self, screen_name: str, state: str) -> None:
        """从存档读截图并设为 controller 下一帧(= ``load_screen`` + ``add_mock_screenshot``)。"""
        screen = self.load_screen(screen_name, state)
        assert screen is not None and isinstance(screen, MatLike)
        self.controller.mock_screenshot = screen


# --------------------------------------------------------------------------- #
# OCR 内容哈希 memo(测试侧性能层,不动生产代码)
# --------------------------------------------------------------------------- #
# 背景:生产 OCR 缓存按 ``id(image)`` 键控、容量 32(框架默认 5,星铁在 SrContext 里调大),语义是
# 「同一帧多区域查询复用」。测试里同一张 fixture webp 被多个测试文件反复
# ``load_screen`` —— 每次都是新对象/新 id → 每个文件都对同一张图重跑
# 全图 OCR(det+rec 逐行,~0.5s/张)。本 memo 按图片**内容哈希**记两层缓存:
#
# 1. 进程内 dict(原层):session 内每张不同内容的图只推理一次;
# 2. 磁盘层(.pytest_cache/v/ocr_memo/,经 pytest cache 目录):跨 pytest
#    会话复用——id_mark 的 ~112 张 fixture 每轮全量都是同样的图,冷轮推理
#    ~50s,warm 轮直接命中(键含 OCR 模型文件指纹,模型更新自动失效;
#    ``pytest --cache-clear`` 即清)。CI 每次全新环境 → 恒冷路径,无收益
#    也无额外成本(读写各一次小 pickle)。
#
# 正确性前提(2026-08-25 实测):同 provider 同图推理确定(DML 三次自洽)、
# CPU 与 DML 文本集一致;键含 provider 标志。任何读/写失败按 miss 处理,
# 坏缓存最坏代价 = 重算一次,不影响断言。命中返回浅拷贝(防原地改污染)。


def _ocr_model_fingerprint(matcher) -> str:
    """模型文件指纹(det/rec 的 size+mtime)+ provider → 缓存键前缀。"""

    parts = [f'gpu={matcher.is_use_gpu()}']
    for attr in ('det_model_dir', 'rec_model_dir'):
        path = Path(getattr(matcher._ocr_param, attr, ''))  # noqa: SLF001
        try:
            st = path.stat()
            parts.append(f'{path.name}:{st.st_size}:{int(st.st_mtime)}')
        except OSError:
            parts.append(f'{path.name}:missing')
    raw = '|'.join(parts)
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def _pytest_cache_dir(request: pytest.FixtureRequest) -> Path | None:
    """pytest cache 下的 ocr_memo 目录(不存在 cache 机制时返 None)。"""
    try:
        return request.config.cache.mkdir('ocr_memo')  # type: ignore[union-attr]
    except Exception:
        return None


def _install_ocr_content_memo(ocr_service, cache_dir: Path | None) -> None:
    """给 ``ocr_service.get_ocr_result_list`` 包内容哈希 memo(进程内 + 磁盘)。

    仅测试侧安装(conftest fixture 内调用);不改变 ``OcrService`` 行为语义,
    未命中时原样透传全部参数。
    """
    import pickle

    orig_get = ocr_service.get_ocr_result_list
    memo: dict[tuple, list[OcrMatchResult]] = {}
    model_fp = _ocr_model_fingerprint(ocr_service.ocr_matcher)  # noqa: SLF001

    _content_digest = _ocr_digest

    def _disk_path(key: tuple) -> Path | None:
        if cache_dir is None:
            return None
        khash = hashlib.sha256(repr(key).encode()).hexdigest()[:40]
        return cache_dir / f'{khash}.pkl'

    def _copy_ocr_results(results: list) -> list:
        """OcrMatchResult 元素级副本(命中与存取都过本函数)。

        背景:生产消费方会**原地改写**识别结果元素(OcrService crop_first 路径
        的 ``add_offset`` 把裁片局部坐标改写为全图绝对坐标)——memo 若只浅拷贝
        list、共享元素,第二个「同内容裁片、不同帧」的查询(不同截图上同一
        UI 元素,像素级相同)会命中同一批元素、被二次偏移,坐标翻倍后过不了
        调用方的区域过滤,表现为确定性空读(开拓商店读数帧测试实锤)。
        副本隔离后,canonical 永不被消费方触碰,语义与无 memo 一致。"""
        return [type(r)(c=r.confidence, x=r.x, y=r.y, w=r.w, h=r.h,
                        template_scale=r.template_scale, data=r.data)
                for r in results]

    # 默认值跟着生产代码取:这里自己写死一个的话,没传 crop_first 的调用在测试里
    # 跑的就不是生产的默认做法。
    default_crop_first: bool = inspect.signature(orig_get).parameters['crop_first'].default

    def _memo_get_ocr_result_list(
        image: MatLike,
        color_range: list[list[int]] | None = None,
        rect: Rect | None = None,
        crop_first: bool = default_crop_first,
        threshold: float = 0,
        merge_line_distance: float = -1,
    ) -> list[OcrMatchResult]:
        if image is None:
            return orig_get(
                image=image, color_range=color_range, rect=rect,
                crop_first=crop_first, threshold=threshold,
                merge_line_distance=merge_line_distance,
            )
        key = (
            model_fp,
            _content_digest(image),
            image.shape, image.dtype.str,
            None if color_range is None else tuple(tuple(c) for c in color_range),
            bool(crop_first),
            rect,
            threshold, merge_line_distance,
        )
        if key not in memo:
            hit = None
            dpath = _disk_path(key)
            if dpath is not None and dpath.exists():
                try:
                    with dpath.open('rb') as f:
                        hit = pickle.load(f)
                except Exception:
                    hit = None  # 坏缓存按 miss,最坏代价=重算
            if hit is None:
                hit = orig_get(
                    image=image, color_range=color_range, rect=rect,
                    crop_first=crop_first, threshold=threshold,
                    merge_line_distance=merge_line_distance,
                )
                if dpath is not None:
                    try:
                        tmp = dpath.with_suffix('.tmp')
                        with tmp.open('wb') as f:
                            pickle.dump(hit, f)
                        tmp.replace(dpath)
                    except Exception:
                        pass  # 写失败只影响下次 warm 命中,不影响正确性
            memo[key] = hit
        return _copy_ocr_results(memo[key])

    ocr_service.get_ocr_result_list = _memo_get_ocr_result_list  # type: ignore[method-assign]

    # ---- matcher 直调路径的 memo(流程 op 走 ctx.ocr.run_ocr,不经 service)----
    # 流程代码(enter_game/back_to_normal_world_plus 等 9 文件)直调
    # ``ctx.ocr.run_ocr(整图)``——全图 det+rec 每次调用都重跑,与
    # service 的帧内缓存/memo(键含 rect)双层都错配。matcher.run_ocr 是
    # 纯函数(同图同参同果,onnx 推理确定性的实证见上),按内容哈希+参数
    # 缓存即语义零变化;磁盘层让跨会话 warm 命中。
    matcher = ocr_service.ocr_matcher
    orig_run_ocr = matcher.run_ocr
    orig_ocr = matcher.ocr

    def _matcher_memo_lookup(key: tuple, compute):
        """进程内 + 磁盘两级查/填(磁盘层结构与 service memo 同款)。"""
        dpath = _disk_path(key)
        if dpath is not None and dpath.exists():
            try:
                with dpath.open('rb') as f:
                    return pickle.load(f)
            except Exception:
                pass  # 坏缓存按 miss,最坏代价 = 重算一次
        hit = compute()
        if dpath is not None:
            try:
                tmp = dpath.with_suffix('.tmp')
                with tmp.open('wb') as f:
                    pickle.dump(hit, f)
                tmp.replace(dpath)
            except Exception:
                pass  # 写失败只影响下次 warm 命中
        return hit

    def _matcher_base_key(image: MatLike, threshold, merge_line_distance) -> tuple:
        return (
            model_fp,
            _content_digest(image),
            image.shape, image.dtype.str,
            threshold, merge_line_distance,
        )

    matcher_memo: dict[tuple, dict] = {}

    def _memo_run_ocr(image: MatLike, threshold: float | None = 0,
                      merge_line_distance: float = -1) -> dict:
        if image is None:
            return orig_run_ocr(image, threshold, merge_line_distance)
        key = ('run_ocr',) + _matcher_base_key(image, threshold,
                                               merge_line_distance)
        if key not in matcher_memo:
            matcher_memo[key] = _matcher_memo_lookup(
                key, lambda: orig_run_ocr(image, threshold,
                                          merge_line_distance))
        return matcher_memo[key]

    matcher.run_ocr = _memo_run_ocr  # type: ignore[method-assign]

    # ocr() = round_by_* 框架识别链的真实热路径(返回 list[OcrMatchResult]),
    # 参数面与 run_ocr 同形;同键缓存,语义零变化。
    ocr_memo: dict[tuple, list] = {}

    def _memo_ocr(image: MatLike, threshold: float = 0,
                  merge_line_distance: float = -1) -> list:
        if image is None:
            return orig_ocr(image, threshold, merge_line_distance)
        key = ('ocr',) + _matcher_base_key(image, threshold,
                                           merge_line_distance)
        if key not in ocr_memo:
            ocr_memo[key] = _matcher_memo_lookup(
                key, lambda: orig_ocr(image, threshold,
                                      merge_line_distance))
        return _copy_ocr_results(ocr_memo[key])

    matcher.ocr = _memo_ocr  # type: ignore[method-assign]


_SESSION_CTX: SrTestContext | None = None


@pytest.fixture(scope='session')
def test_context(request: pytest.FixtureRequest) -> SrTestContext:
    """创建 session 级模拟 ctx(复用,避免每个 test 重新 init)。"""
    global _SESSION_CTX
    ctx = SrTestContext()
    _SESSION_CTX = ctx

    ctx.env_config.is_debug = True
    ctx.current_instance_idx = 99  # 使用特定的实例 id

    # 测试不开真实网络:init_by_config 在 is_gh_proxy 时会请求 ghproxy.link
    # 拉免费代理地址(~1s + 不确定性),测试环境无意义 → 临时短路,init 后还原。
    _real_update_proxy = GhProxyService.update_proxy_url
    GhProxyService.update_proxy_url = lambda self: False  # type: ignore[assignment, method-assign]
    try:
        ctx.init_by_config()
    finally:
        GhProxyService.update_proxy_url = _real_update_proxy  # type: ignore[assignment, method-assign]

    ctx.load_instance_config()

    # OCR 设备:有 DirectML 就用(实测快 ~27%:553 vs 759ms/张;两种设备
    # 文本集一致、DML 自洽);无 DML(如 CI)维持 CPU。显式覆盖本地配置,
    # 避免测试速度取决于开发机的 model.yml。memo 键含 provider 标志,切换
    # 设备后旧缓存自动失效重算,不串果。坏驱动护栏:DML 初始化失败则回退
    # CPU 重载,不让整批 OCR 测试静默空结果。(CPU EP 不作默认:冷跑全量
    # 实测 ~10 核均值,同机游戏时体验更差;热缓存量级下设备差异可忽略。)
    _switched_to_dml = False
    try:
        import onnxruntime as _ort

        _has_dml = 'DmlExecutionProvider' in _ort.get_available_providers()
    except Exception:
        _has_dml = False
    if _has_dml and not ctx.ocr.is_use_gpu():
        ctx.ocr.update_use_gpu(True)
        _switched_to_dml = True
    if not ctx.ocr.init_model() and _switched_to_dml:
        ctx.ocr.update_use_gpu(False)
        ctx.ocr.init_model()
    ctx.controller = MockController(
        game_config=ctx.game_config,
        standard_width=ctx.project_config.screen_standard_width,
        standard_height=ctx.project_config.screen_standard_height,
    )

    _install_ocr_content_memo(ctx.ocr_service, cache_dir=_pytest_cache_dir(request))

    # 部分配置统一使用 mock,不把运行过程的值写入本地配置
    ctx.push_service.push_config.file_path = None
    ctx.env_config.file_path = None

    # 根据环境变量进行设置
    proxy_url = os.getenv('ENV_PERSONAL_PROXY', '')
    if len(proxy_url) > 0:
        ctx.env_config.proxy_type = ProxyTypeEnum.PERSONAL.value.value
        ctx.env_config.personal_proxy = proxy_url
    ctx.push_service.push_config.proxy = os.getenv(
        'PUSH_PROXY', PushProxy.NONE.value.value
    )

    return ctx


@pytest.fixture
def test_image_dir(request) -> Path:
    """测试模块所在目录(替代 ``SrTestBase.sub_package_path``):读测试自带的本地 png。

    迁移自 ``SrTestBase.get_test_image`` —— 后者靠 TestCase 实例的 ``sub_package_path``
    (子类模块所在目录)定位 png;去掉 TestCase 后改用 ``request.module.__file__`` 定位。

    用法::

        def test_x(test_image_dir: Path) -> None:
            img = cv2_utils.read_image(str(test_image_dir / '0.png'))
    """
    return Path(request.module.__file__).parent


# --------------------------------------------------------------------------- #
# 共享态守卫(session 级 test_context 的污染防线,autouse)
# --------------------------------------------------------------------------- #
# 背景:``test_context`` 是 session 级共享,测试若裸赋值替换其属性(如
# ``ctx.run_context = _FakeRunCtx``)且不还原,污染会泄漏到**后续别的测试
# 文件**才炸(单跑必过/全量必挂的假 flaky;实锤形态:A 文件裸赋值
# run_context → B 文件的 op 初始化读 run_context 属性 AttributeError,
# 曾被误诊为并发干扰)。
#
# 守卫语义:记录守卫属性的「对象身份」,测试后若被换成别的对象 → 还原 + 警告
# (还原让后续测试不被拖垮;警告让污染点当场可见,而非几周后遥遥挂别处)。
#
# 合法替换姿势不受扰:``monkeypatch.setattr``。同 scope 下 autouse fixture
# 先 setup 后 teardown —— 本守卫的对比发生在 monkeypatch 还原**之后**,
# 用 monkeypatch 的测试看到的一定是已还原的原对象,零误报。
#
# 新增守卫属性:改 ``_GUARDED_CTX_ATTRS``(只守「整个对象被替换」类污染;
# 对象内部可变状态(如 mock_screenshot)是测试的常规工作面,不在守卫范围)。
#守卫的共享 ctx 属性(整对象替换 = 高危;None 表示属性原本缺失)。
_GUARDED_CTX_ATTRS: tuple[str, ...] = ('run_context', 'controller')

# 内部态守卫(w505 全集假红实证):run_context 的**运行残留**字段——生产停机
# 路径(rc.stop_running)会写 last_run_result,monkeypatch 只还原被 patch 的
# 模块属性,这类副作用无主残留 → 后续一切 execute() 入口撞 W209j 刹车
# (单跑必过/全量必挂的同族假 flaky)。守卫语义:测试后遗留非 None → 警告
# +复位(定位靠警告,不靠下游测试莫名红)。
_RUN_LEFTOVER_ATTRS: tuple[str, ...] = ('last_run_result',)


# --------------------------------------------------------------------------- #
# 真实外网连接守卫(README 测试纪律 5 的机检层)
# --------------------------------------------------------------------------- #
# 拦 ``socket.connect``:非 loopback 地址直接 AssertionError(带定位指引),防
# 测试静默触网——慢(单次秒级)+ 不确定(断网/代理 = 假 flaky)。先例:曾发现
# ctx 初始化链路真实请求 ghproxy.link ~1s/次(已短路,本守卫防同型回归)。
# 放行 loopback(127.0.0.1/::1/localhost):进程内 TestClient 虽不走 socket,
# 本地 server 类测试不受影响。逃生口:环境变量 ``SR_TEST_ALLOW_NET=1``
# (fresh 环境首次下载 OCR 模型等合法场景)。

#放行的回环地址(socket.connect 的 address 可能是 tuple 或裸 str)。
_LOOPBACK_HOSTS = frozenset({'127.0.0.1', '::1', 'localhost', ''})


@pytest.fixture(autouse=True, scope='session')
def _block_external_network() -> Iterator[None]:
    """测试进程内禁止真实外网 TCP 连接(见上方注释;autouse 全测试生效)。"""
    if os.environ.get('SR_TEST_ALLOW_NET'):
        yield
        return

    import socket as _socket

    _orig_connect = _socket.socket.connect

    def _guarded_connect(self, address):  # noqa: ANN001, ANN202
        host = address[0] if isinstance(address, tuple) else address
        if isinstance(host, str) and host not in _LOOPBACK_HOSTS:
            raise AssertionError(
                f'测试禁止真实外网连接: {address!r}。'
                '触网链路应在测试入口 mock(README 测试纪律 5);'
                '确需联网(如 fresh 环境下载模型)设 SR_TEST_ALLOW_NET=1。'
            )
        return _orig_connect(self, address)

    _socket.socket.connect = _guarded_connect  # type: ignore[method-assign]
    try:
        yield
    finally:
        _socket.socket.connect = _orig_connect  # type: ignore[method-assign]


@pytest.fixture(autouse=True)
def _guard_shared_ctx() -> Iterator[None]:
    """session 级 ctx 属性替换守卫(见上方注释;autouse 全测试生效)。

    不依赖 ``test_context`` 夹具:没用上 ctx 的测试(纯逻辑)不会触发 ctx 创建。
    """
    test_context = _SESSION_CTX
    if test_context is None:
        yield
        return
    before: dict[str, object | None] = {
        name: getattr(test_context, name, None)
        if hasattr(test_context, name) else None
        for name in _GUARDED_CTX_ATTRS
    }
    had_attr = {name: hasattr(test_context, name) for name in _GUARDED_CTX_ATTRS}
    yield
    for name, orig in before.items():
        cur_has = hasattr(test_context, name)
        cur = getattr(test_context, name, None) if cur_has else None
        polluted = (cur_has != had_attr[name]) or (cur is not orig)
        if polluted:
            warnings.warn(
                f'test_context.{name} 被本测试替换且未还原(已自动还原)。'
                f'合法替换请用 monkeypatch.setattr(自动还原,不触发本守卫)。',
                stacklevel=2,
            )
            if had_attr[name]:
                setattr(test_context, name, orig)
            else:
                delattr(test_context, name)
    # 运行残留守卫(见 _RUN_LEFTOVER_ATTRS 注释):生产停机路径的副作用复位。
    rc = getattr(test_context, 'run_context', None)
    if rc is not None:
        for field in _RUN_LEFTOVER_ATTRS:
            if getattr(rc, field, None) is not None:
                warnings.warn(
                    f'run_context.{field} 被本测试遗留(生产停机路径写入?已自动'
                    f'复位)——残留会让后续 execute() 撞 W209j 刹车(全集假红)。',
                    stacklevel=2,
                )
                setattr(rc, field, None)
        # 停机中断一次性标志位残留(同族:走真实生产停机路径的测试置位后无收尾点清,
        # 泄漏会让后续所有轮间等待被 _interruptible_sleep 静默短路)。此处是
        # 防线不是许可——用 reset_running_state 的测试已在 harness 层复位,
        # 报警的是绕过 harness 的泄漏点。
        if getattr(rc, 'is_stop_interrupted', False):
            warnings.warn(
                'run_context 停机中断一次性标志位被本测试遗留置位(真实停机路径触发?'
                '已自动复位)——泄漏会让后续测试的轮间等待被静默短路(全集假红)。',
                stacklevel=2,
            )
            rc._stop_interrupted = False  # noqa: SLF001


# --------------------------------------------------------------------------- #
# 调试图落盘隔离(README 测试纪律 2 的机检层)
# --------------------------------------------------------------------------- #
# 背景:op 框架的异常 handler(``Operation.execute`` catch 后 ``save_screenshot``)
# 与部分业务代码直接调 ``debug_utils.save_debug_image``,测试进程中会写真实
# ``.debug/images/``。先例:fixture 流程测试里 op 节点抛 AttributeError 被框架
# 吞成 round_retry 重试,每次异常落一张 2.4MB 图(单跑一条测试即写 3 张,
# 反复跑累积 30+ 张),测试还照样绿 —— 盘脏了且无人察觉。
# 隔离:``save_debug_image`` 在测试里不落盘,只回文件名,真实 .debug/ 零写入
# (编码 1080p 调试图占全量约 4% 时间,没有测试断言这些文件)。


@pytest.fixture(autouse=True)
def _isolate_debug_images(monkeypatch: pytest.MonkeyPatch) -> None:
    """让 ``debug_utils.save_debug_image`` 在测试里不落盘,只回文件名(见上方注释)。"""
    from one_dragon.utils import debug_utils

    def _save_nothing(image, file_name=None, prefix: str = '', copy_screenshot: bool = False) -> str:  # noqa: ANN001, ANN202
        # 与原实现同名生成规则;copy_screenshot(剪贴板)在测试中跳过
        if file_name is None:
            file_name = f'{prefix}_{round(time.time() * 1000)}'
        return file_name

    monkeypatch.setattr(debug_utils, 'save_debug_image', _save_nothing)


# --------------------------------------------------------------------------- #
# 惰性临时目录(autouse 隔离夹具共用)
# --------------------------------------------------------------------------- #
# 每条测试都用 pytest 的 ``tmp_path`` 要建一次目录(全量三千多条合计十几秒)。
# 这里只算出本条测试专属的路径,不建目录;生产代码写文件前会自己建。


@pytest.fixture(scope='session')
def _lazy_tmp_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """全会话共用的临时根目录。"""
    return tmp_path_factory.mktemp('lazy')


@pytest.fixture
def _lazy_tmp_dir(_lazy_tmp_root: Path, request: pytest.FixtureRequest) -> Path:
    """本条测试专属的临时目录路径。

    测试自己(或它的夹具)用到 ``tmp_path`` 的,沿用 ``tmp_path``:有的测试会去那里读落盘结果。
    其余只算路径不建目录。
    """
    if 'tmp_path' in request.fixturenames:
        return request.getfixturevalue('tmp_path')
    return _lazy_tmp_root / hashlib.sha1(request.node.nodeid.encode('utf-8')).hexdigest()[:20]


# --------------------------------------------------------------------------- #
# 跨进程窗口运行锁目录隔离(README 测试纪律 2 的机检层)
# --------------------------------------------------------------------------- #
# 背景:ApplicationRunContext.start_running 的跨进程互斥(按窗口标题的字节锁,
# 见 one_dragon.base.operation.window_run_mutex)把锁文件落在
# <work_dir>/.debug/run_mutex/;op 流程测试经 harness 会真实触发 start_running,
# 不重定向有两个后果:① 测试写真实 .debug/(纪律 2);② 锁语义在测试进程与
# 并行的 sim/server 进程间真实生效 → 无关进程恰好在跑 run 时本进程测试假红
# (互斥本来就是跨进程的,重定向 = 测试与外界解耦)。teardown 顺带回收测试
# 遗留的窗口锁(防线,同 _RUN_LEFTOVER_ATTRS 分层):Windows 字节锁按句柄
# 冲突(同进程不同句柄也互斥),残留会把本进程后续一切 start_running 锁死。


@pytest.fixture(autouse=True)
def _isolate_window_run_mutex(
    monkeypatch: pytest.MonkeyPatch, _lazy_tmp_dir: Path
) -> Iterator[None]:
    """把跨进程窗口运行锁目录重定向到本测试的临时路径,并回收测试遗留的窗口锁(见上注释)。"""
    from one_dragon.base.operation import window_run_mutex

    monkeypatch.setattr(
        window_run_mutex, 'default_lock_dir', lambda: _lazy_tmp_dir / 'run_mutex'
    )
    yield
    test_context = _SESSION_CTX
    rc = getattr(test_context, 'run_context', None) if test_context is not None else None
    mutex = getattr(rc, '_window_mutex', None) if rc is not None else None
    if mutex is not None and mutex.is_holding:
        mutex.release()
        warnings.warn(
            'run_context 窗口运行锁被本测试遗留持有(未走 finish/stop 收尾?)'
            '已自动释放——Windows 字节锁按句柄冲突,残留会锁死后续 start_running。',
            stacklevel=2,
        )


# --------------------------------------------------------------------------- #
# state 流水装配根隔离(README 测试纪律 2 的机检层)
# --------------------------------------------------------------------------- #
# 背景:CW state 流水的生产兜底装配挂在局状态容器单例建立点(用户裁定
# 2026-09-15:遥测装配 = game state 职责,精化令:触发只钉 kernel
# cw_game_state game_state_of 建立路径 → kernel ensure_journal_assembly,
# 「未装配即按生产缺省根补装」;生产注入漏斗 = establish_new_match 状态容器
# 建立点)。
# op 流程测试驱动到状态容器建立/首建就会过这个点——不重定向
# 有两个后果:① 测试真实写 .debug/currency_war/telemetry/live/state/journal.
# jsonl(纪律 2 禁止);② 装配前置的寿命清理会读真实 85MB 账面(慢 + 可能
# 重写开发数据)。隔离:把缺省路径缝(kernel default_journal_path)重定向到
# tmp_path,兜底装配在测试里永远落 tmp;teardown 复位装配单例(关流 + 摘
# sink/run_id provider 槽),防模块级残留跨测试泄漏(与复位簇纪律同源)。
# 测试自己显式装配的实例(传 path)不受本口影响,自带 teardown 照旧。


@pytest.fixture(autouse=True)
def _isolate_state_journal(
    monkeypatch: pytest.MonkeyPatch, _lazy_tmp_dir: Path
) -> Iterator[None]:
    """把 state 流水生产缺省根重定向到本测试的临时路径并复位装配残留(见上注释)。"""
    from sr_od.application.currency_war.kernel import cw_state_journal

    monkeypatch.setattr(
        cw_state_journal, 'default_journal_path',
        lambda: _lazy_tmp_dir / 'state' / 'journal.jsonl',
    )
    yield
    cw_state_journal.reset_state_telemetry()


# --------------------------------------------------------------------------- #
# CW 决策上下文槽复位(模块级单例槽跨测试残留防线)
# --------------------------------------------------------------------------- #
# 背景:cw_decision_ctx._DTAG 是进程级单例槽(策略决策帧 → 动作回执的
# 关联标记;读取端 = note_action_receipt take 读后清)。「decide 置槽但本
# 测试不产回执」的路径(纯策略单测的常态)会把 dtag 泄漏给后续测试的
# 回执断言(陈旧 dtag 搭上无关节:精确 shape 断言假红 / 关联断言假绿)。
# 复位面与 state 流水装配槽(_isolate_state_journal)同款:autouse
# teardown 复位,测试无须各自关心。回归锁 = kernel/test_cw_decision_ctx.py
# 跨测试残留断言对(留脏 + 进场查空)。


@pytest.fixture(autouse=True)
def _reset_cw_decision_tag() -> Iterator[None]:
    """每测试后复位 CW 决策上下文槽(防跨测试 dtag 残留,见上注释)。"""
    yield
    from sr_od.application.currency_war.kernel.cw_decision_ctx import (
        reset_decision_tag,
    )
    reset_decision_tag()


def _op_helper_modules_with_bare_sleep() -> list[ModuleType]:
    """被 op 调用、但不在 op 类继承链上的模块:里面的裸 ``time.sleep`` 在测试里要桩掉。"""
    import pkgutil
    from importlib import import_module

    from sr_od.application.currency_war import prep_actions
    from sr_od.application.currency_war.obs import cw_observation
    from sr_od.application.currency_war.operations import cw_op

    modules = [prep_actions, cw_observation]
    for info in pkgutil.iter_modules(cw_op.__path__):
        modules.append(import_module(f'{cw_op.__name__}.{info.name}'))
    return modules


@pytest.fixture(autouse=True, scope='session')
def _no_real_sleep_in_op_helpers() -> Iterator[None]:
    """这些模块里的等待是真机动画等待,测试只断言调用,不真睡。

    ``fast_sleep`` 只桩 op 类继承链上的模块,被 op 调用的普通模块和动作类盖不到。
    """
    from test.harness.fixture_controller import _NoSleepTimeProxy

    patched = [
        (module, module.time) for module in _op_helper_modules_with_bare_sleep()
        if getattr(module, 'time', None) is time
    ]
    for module, original in patched:
        module.time = _NoSleepTimeProxy(original, [])
    try:
        yield
    finally:
        for module, original in patched:
            module.time = original


@pytest.fixture(autouse=True, scope='session')
def _fast_server_poll() -> None:
    """测试里起的本机回环服务:服务循环默认每 0.5 秒才查一次停机标志,每次停服都要干等;改成 0.02 秒。"""
    import socketserver

    original = socketserver.BaseServer.serve_forever

    def serve_forever(self: socketserver.BaseServer, poll_interval: float = 0.02) -> None:
        original(self, poll_interval)

    socketserver.BaseServer.serve_forever = serve_forever  # type: ignore[method-assign]


# --------------------------------------------------------------------------- #
# 慢桶标记与收集期守卫(原仓根 conftest,并本文件:全部测试都在 test/ 下,
# 钩子覆盖面不变)
# --------------------------------------------------------------------------- #

MARKS_FILE = Path(__file__).parent.parent / "slow_marks.txt"


def pytest_configure(config: pytest.Config) -> None:
    """注册 slow 标记(慢桶隔离;标记本体由 pytest_collection_modifyitems 注入)。

    注册是为了消 PytestUnknownMarkWarning(每次运行刷屏)并允许 --strict-markers。
    """
    config.addinivalue_line(
        "markers",
        "slow: 慢桶(单条实测 ≥2s,名单 slow_marks.txt)——快速集 -m \"not slow\" 跳过,全量不过滤",
    )


def _load_marks() -> list[str]:
    if not MARKS_FILE.exists():
        return []
    return [
        line.strip()
        for line in MARKS_FILE.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    ]


def pytest_collection_finish(session):
    """收集期守卫:①全局日志禁言泄漏 + ②OCR 模型在位预检。

    守卫①:``logging.disable`` 是进程全局态,而 pytest 在收集期就 import 全部
    测试模块——任何模块级调用会对**整个测试会话**生效,静默饿死其他测试依赖
    日志落盘的断言。禁日志必须收口为 autouse fixture;检测到泄漏即整轮报错
    并复位,让新违例当场红,而不是遥遥挂在无关测试。
    """
    disable_level = logging.root.manager.disable
    if disable_level >= logging.WARNING:
        logging.disable(logging.NOTSET)
        raise pytest.UsageError(
            "收集期检测到模块级 logging.disable 泄漏(全局禁言级别 "
            f"{disable_level} >= WARNING)。禁止在测试模块顶层调用 "
            "logging.disable——请改为模块内 autouse fixture 内收口,"
            "否则会静默破坏其他测试的日志断言。"
        )
    _check_ocr_models_ready()


def _check_ocr_models_ready() -> None:
    """收集期预检 OCR 模型文件在位,缺失即整轮报错带恢复指引。

    为什么在收集期拦:模型目录被 gitignore 覆盖不入 git,清理工作树
    (git clean -x 类)会连带删掉模型;而测试进程有外连阻断不会自动补下载,
    OCR init 静默失败后所有 OCR 依赖测试集体炸深处 AttributeError——失败集
    完全淹没真实失败。模型在位时本检查零成本。
    """
    from one_dragon.base.matcher.ocr.onnx_ocr_matcher import (
        DEFAULT_OCR_MODEL_NAME,
        get_ocr_model_dir,
    )

    model_dir = Path(get_ocr_model_dir(DEFAULT_OCR_MODEL_NAME))
    missing = [name for name in ('det.onnx', 'rec.onnx', 'cls.onnx')
               if not (model_dir / name).exists()]
    if missing:
        raise pytest.UsageError(
            f'OCR 模型文件缺失: {model_dir} 下缺 {missing}。'
            '继续跑会把全部 OCR 依赖测试变成 AttributeError 假红。'
            '恢复(任选其一):①检查网络/代理后调用任一 OCR 初始化链自动补下载'
            '(框架 github/gitee 双源);②启动一条龙 GUI 的 OCR 功能触发下载。'
        )


def pytest_collection_modifyitems(config, items):
    """按 slow_marks.txt 打 slow 标记;并自带 not slow/slow 选摘。"""
    marks = _load_marks()
    if not marks:
        return
    slow, kept = [], []
    for item in items:
        # endswith 而非 in:名单条目 = nodeid 后缀,子串包含会把「长名含短名」
        # 的兄弟用例误标 slow(名字互为前缀的用例分层会被挡)。
        if any(item.nodeid.endswith(mark) for mark in marks):
            item.add_marker(pytest.mark.slow)
            slow.append(item)
        else:
            kept.append(item)
    markexpr = (getattr(config.option, "markexpr", "") or "").strip()
    if "not slow" in markexpr:
        items[:] = kept
    elif markexpr == "slow":
        items[:] = slow
