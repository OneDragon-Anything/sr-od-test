"""WikiClient 取数与两层缓存的测试。

样本是官方详情与 BWIKI 页面的裁剪片段，固化在 test/fixtures/wiki/。取数器是记调用
次数的假实现，时钟用可以拨的注入时钟，缓存目录用 pytest 的 tmp_path；requests 会话
注入假实现；不发任何真实网络请求。
锁的判据：六步读取顺序（失败记录 → 进程内 → 磁盘 → 真取数 → 回退），两类失败的
回退分界与两类文案按数据源分开，磁盘读回按内容类型还原，forget 的删除与忽略清单，
真取数器的失败状态码映射、内容类型解析、请求间隔与并发串行。
"""

import copy
import json
import os
import threading
import time
from pathlib import Path

import pytest
import requests

from sr_od.services import wiki_client

FIXTURES_DIR = Path(__file__).resolve().parents[2] / 'fixtures' / 'wiki'

DETAIL_ID = 2300
DETAIL_TITLE = '黄泉'

BWIKI_PAGE_FILE = 'bwiki_char_黄泉.html'
BWIKI_PAGE_TITLE = '黄泉'


class _Clock:
    """可以拨的假时钟：返回当前 Unix 时间戳，advance 往前推。"""

    def __init__(self, start: float | None = None) -> None:
        self.now = time.time() if start is None else start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class _FakeFetch:
    """记下每次请求地址的假取数器：按剧本给出返回值或异常，剧本用完后重复最后一项。"""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self._script: list[tuple[object, bytes] | Exception] = []

    def set_script(self, *items: tuple[object, bytes] | Exception) -> None:
        self._script = list(items)

    def __call__(self, url: str, kind: str) -> tuple[object, bytes]:
        self.calls.append(url)
        item = self._script[min(len(self.calls) - 1, len(self._script) - 1)]
        if isinstance(item, Exception):
            raise item
        return item


def _load_detail() -> tuple[dict, bytes]:
    """读官方详情样本，返回（解析后的响应，原始字节）。原始字节用于假取数器与手工写缓存文件。"""
    raw = (FIXTURES_DIR / f'detail_{DETAIL_ID}.json').read_bytes()
    return json.loads(raw.decode('utf-8')), raw


def _raw_of(body: object) -> bytes:
    return json.dumps(body, ensure_ascii=False).encode('utf-8')


def _detail_title_of(body: dict) -> str:
    return body['data']['content']['title']


def _retcode_zero_body() -> tuple[dict, bytes]:
    """详情样本的复制品，用来当正常取数结果。"""
    body, raw = _load_detail()
    return copy.deepcopy(body), raw


def test_fetch_writes_disk_and_cache_reads_until_expiry(tmp_path: Path) -> None:
    """首次查询真取数并落盘；进程内与磁盘缓存未过期时不再取，各自过期后重新取。"""
    clock = _Clock()
    fetch = _FakeFetch()
    body, raw = _load_detail()
    fetch.set_script((body, raw))
    client = wiki_client.WikiClient(fetch=fetch, cache_dir=tmp_path, now=clock)
    detail_url = wiki_client.DETAIL_URL.format(content_id=DETAIL_ID)

    result = client.get_character_detail(DETAIL_ID)
    assert _detail_title_of(result) == DETAIL_TITLE
    assert fetch.calls == [detail_url]
    assert (tmp_path / f'detail_{DETAIL_ID}.json').is_file()

    # 进程内未过期：同一个 client 再查不取数
    client.get_character_detail(DETAIL_ID)
    assert len(fetch.calls) == 1

    # 磁盘未过期：新 client（进程内为空）也不取数
    # （先拨 1 秒：写文件用的是真实时钟，文件修改时间比拨之前的注入时钟晚零点几毫秒）
    clock.advance(1)
    another = wiki_client.WikiClient(fetch=fetch, cache_dir=tmp_path, now=clock)
    another.get_character_detail(DETAIL_ID)
    assert len(fetch.calls) == 1

    # 时钟拨过有效期：进程内过期，磁盘上的文件也过期，重新取并覆盖磁盘
    # （多拨 1 秒：文件修改时间是真实时钟，比拨之前的注入时钟晚零点几毫秒）
    clock.advance(wiki_client.CACHE_TTL_SECONDS + 1)
    client.get_character_detail(DETAIL_ID)
    assert len(fetch.calls) == 2

    # 磁盘上的文件也过期了：新 client 重新取
    clock.advance(1)
    another = wiki_client.WikiClient(fetch=fetch, cache_dir=tmp_path, now=clock)
    another.get_character_detail(DETAIL_ID)
    assert len(fetch.calls) == 3


def test_bwiki_page_disk_restore_keeps_original_text(tmp_path: Path) -> None:
    """BWIKI 页面取数后落盘；新 client 从磁盘读回时按字节解码还原，文本与真取到的一样
    （含 \r\n 原样，不走会把 \r\n 换成 \n 的文本读取）。"""
    clock = _Clock()
    fetch = _FakeFetch()
    raw = (FIXTURES_DIR / BWIKI_PAGE_FILE).read_bytes()
    fetch.set_script((raw.decode('utf-8'), raw))
    client = wiki_client.WikiClient(fetch=fetch, cache_dir=tmp_path, now=clock)

    text = client.get_bwiki_page(BWIKI_PAGE_TITLE)
    assert text == raw.decode('utf-8')
    assert (tmp_path / f'bwiki_{BWIKI_PAGE_TITLE}.html').is_file()

    clock.advance(1)
    another = wiki_client.WikiClient(fetch=fetch, cache_dir=tmp_path, now=clock)
    restored = another.get_bwiki_page(BWIKI_PAGE_TITLE)
    assert restored == raw.decode('utf-8')
    assert len(fetch.calls) == 1


def test_request_error_falls_back_to_stale_and_retries(tmp_path: Path) -> None:
    """没有缓存时取数失败直接报错并记下失败时间；有旧缓存时回退旧数据，到重试时间才再取。"""
    clock = _Clock()
    fetch = _FakeFetch()
    client = wiki_client.WikiClient(fetch=fetch, cache_dir=tmp_path, now=clock)

    # 没有任何缓存：加类别前缀后抛出，不落盘，记下失败时间
    fetch.set_script(wiki_client.WikiRequestError('HTTP 503'))
    with pytest.raises(wiki_client.WikiRequestError) as exc_info:
        client.get_character_detail(DETAIL_ID)
    assert str(exc_info.value).startswith('取不到米游社官方 wiki 的数据：')
    assert not (tmp_path / f'detail_{DETAIL_ID}.json').exists()

    # 失败时间的重试窗口之内再取：不发请求，报错文案里写着多久之前取过
    with pytest.raises(wiki_client.WikiRequestError) as exc_info:
        client.get_character_detail(DETAIL_ID)
    assert len(fetch.calls) == 1
    assert '前取过，没取到' in str(exc_info.value)

    # 到了时间才再取：过期记录删掉，照常从头走，取数成功
    clock.advance(wiki_client.STALE_RETRY_SECONDS + 1)
    body, raw = _load_detail()
    fetch.set_script((body, raw))
    assert _detail_title_of(client.get_character_detail(DETAIL_ID)) == DETAIL_TITLE
    assert len(fetch.calls) == 2

    # 时钟拨过有效期后取数失败：回退旧数据（还是黄泉那份）
    fetch.set_script(wiki_client.WikiRequestError('HTTP 503'))
    clock.advance(wiki_client.CACHE_TTL_SECONDS + 60)
    assert _detail_title_of(client.get_character_detail(DETAIL_ID)) == DETAIL_TITLE
    assert len(fetch.calls) == 3

    # 重试时间没到：继续用旧数据，不再发请求
    assert _detail_title_of(client.get_character_detail(DETAIL_ID)) == DETAIL_TITLE
    assert len(fetch.calls) == 3

    # 拨到重试时间之后：再取，换回新数据（标题改成别的）
    new_body = copy.deepcopy(body)
    new_body['data']['content']['title'] = '黄泉·改版'
    fetch.set_script((new_body, _raw_of(new_body)))
    clock.advance(wiki_client.STALE_RETRY_SECONDS)
    assert _detail_title_of(client.get_character_detail(DETAIL_ID)) == '黄泉·改版'
    assert len(fetch.calls) == 4


def test_failure_record_cleared_after_success(tmp_path: Path) -> None:
    """失败记录在取到之后删掉：进程内与磁盘都过期后再次失败，是重新发请求（记录没拦住）。"""
    clock = _Clock()
    fetch = _FakeFetch()
    client = wiki_client.WikiClient(fetch=fetch, cache_dir=tmp_path, now=clock)

    # 无缓存取数失败：报错并记下失败时间
    fetch.set_script(wiki_client.WikiRequestError('HTTP 503'))
    with pytest.raises(wiki_client.WikiRequestError):
        client.get_character_detail(DETAIL_ID)
    assert len(fetch.calls) == 1

    # 拨过重试窗口，过期记录在下一次取这一条时删掉，照常从头走：这次重新发请求并成功
    clock.advance(wiki_client.STALE_RETRY_SECONDS + 1)
    body, raw = _load_detail()
    fetch.set_script((body, raw))
    assert _detail_title_of(client.get_character_detail(DETAIL_ID)) == DETAIL_TITLE
    assert len(fetch.calls) == 2

    # 拨过有效期再失败：失败记录已清，重新发请求（calls +1），旧缓存回退成功；
    # 若记录没删，会不发请求直接报「N前取过，没取到」
    fetch.set_script(wiki_client.WikiRequestError('HTTP 503'))
    clock.advance(wiki_client.CACHE_TTL_SECONDS + 1)
    assert _detail_title_of(client.get_character_detail(DETAIL_ID)) == DETAIL_TITLE
    assert len(fetch.calls) == 3


def test_structure_error_raises_without_fallback_or_failure_record(tmp_path: Path) -> None:
    """接口对不上：加类别前缀后抛出，只发一次请求，不回退旧缓存、不覆盖磁盘、不记失败时间。"""
    clock = _Clock()
    fetch = _FakeFetch()
    body, raw = _load_detail()
    fetch.set_script((body, raw))
    client = wiki_client.WikiClient(fetch=fetch, cache_dir=tmp_path, now=clock)
    client.get_character_detail(DETAIL_ID)
    cache_path = tmp_path / f'detail_{DETAIL_ID}.json'
    disk_before = cache_path.read_bytes()

    fetch.set_script(
        wiki_client.WikiStructureError(f'词条编号 {DETAIL_ID} 校验不过：返回码不是 0')
    )
    clock.advance(wiki_client.CACHE_TTL_SECONDS + 1)
    with pytest.raises(wiki_client.WikiStructureError) as exc_info:
        client.get_character_detail(DETAIL_ID)
    assert str(exc_info.value).startswith('米游社官方 wiki 的接口对不上：')
    assert len(fetch.calls) == 2
    assert cache_path.read_bytes() == disk_before

    # 不记失败时间：紧接着再取（fetch 换成好的）会重新发请求并成功；
    # 若记了失败时间，会不发请求直接报「N前取过，没取到」
    fetch.set_script(_retcode_zero_body())
    result = client.get_character_detail(DETAIL_ID)
    assert _detail_title_of(result) == DETAIL_TITLE
    assert len(fetch.calls) == 3


def test_disk_cache_with_future_mtime_treated_as_expired(tmp_path: Path) -> None:
    """磁盘缓存的修改时间比现在晚时当作过期，走重取。

    文件写完之后时钟被拨回去过（修改时间落在注入时钟的将来），真实的取数时间无从
    知道，只能重取；重取到的新数据照常记进程内，再查不取数。
    """
    clock = _Clock()
    fetch = _FakeFetch()
    body, raw = _load_detail()
    fetch.set_script((body, raw))
    cache_path = tmp_path / f'detail_{DETAIL_ID}.json'
    cache_path.write_bytes(raw)
    future = clock.now + 3600
    os.utime(cache_path, (future, future))

    client = wiki_client.WikiClient(fetch=fetch, cache_dir=tmp_path, now=clock)
    client.get_character_detail(DETAIL_ID)
    assert len(fetch.calls) == 1  # 没有读这份文件，重新取了

    client.get_character_detail(DETAIL_ID)
    assert len(fetch.calls) == 1  # 重取到的已记进程内，再查不取数


def test_broken_cache_file_treated_as_missing(tmp_path: Path) -> None:
    """磁盘缓存读不出或校验不过：当作没有缓存，重新取数并覆盖坏文件。"""
    clock = _Clock()
    fetch = _FakeFetch()
    body, raw = _load_detail()
    fetch.set_script((body, raw))
    cache_path = tmp_path / f'detail_{DETAIL_ID}.json'
    client = wiki_client.WikiClient(fetch=fetch, cache_dir=tmp_path, now=clock)
    clock.advance(
        1
    )  # 让注入时钟越过测试写的文件的真实修改时间，锁「文件坏」而不是「时钟拨回」

    # 读不出的文件（不是 JSON）：当作没有，重新取
    cache_path.write_bytes('这不是 JSON'.encode())
    client.get_character_detail(DETAIL_ID)
    assert len(fetch.calls) == 1

    # 校验不过的文件（JSON 合法但返回码不是 0）：同样当作没有，重新取并覆盖
    cache_path.write_bytes(json.dumps({'retcode': 99}).encode('utf-8'))
    another = wiki_client.WikiClient(fetch=fetch, cache_dir=tmp_path, now=clock)
    another.get_character_detail(DETAIL_ID)
    assert len(fetch.calls) == 2
    assert json.loads(cache_path.read_bytes().decode('utf-8'))['retcode'] == 0


def test_write_cache_failure_does_not_break_query_or_leave_tmp(tmp_path: Path) -> None:
    """写磁盘缓存失败：查询照常返回数据，已经写出的临时文件不在缓存目录里残留。"""
    clock = _Clock()
    fetch = _FakeFetch()
    body, raw = _load_detail()
    fetch.set_script((body, raw))
    cache_path = tmp_path / f'detail_{DETAIL_ID}.json'
    cache_path.mkdir()  # 目标位置被目录占住：临时文件写得出来，替换成目标名时失败
    client = wiki_client.WikiClient(fetch=fetch, cache_dir=tmp_path, now=clock)

    result = client.get_character_detail(DETAIL_ID)
    assert _detail_title_of(result) == DETAIL_TITLE

    assert len(fetch.calls) == 1  # 取数照常发生，写盘失败不影响本次返回
    assert list(tmp_path.glob('*.tmp')) == []  # 已经写出的临时文件删掉了，不留残留


def test_forget_and_ignored_undeletable_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """forget 删进程内缓存、失败记录与磁盘文件；删不掉的文件按删除时的修改时间忽略，
    文件变了就恢复可用。"""
    clock = _Clock()
    fetch = _FakeFetch()
    body, raw = _load_detail()
    fetch.set_script((body, raw))
    client = wiki_client.WikiClient(fetch=fetch, cache_dir=tmp_path, now=clock)
    clock.advance(
        1
    )  # 让注入时钟越过测试写的文件的真实修改时间，锁「忽略清单」而不是「时钟拨回」
    cache_key = f'detail_{DETAIL_ID}'
    detail_path = tmp_path / f'detail_{DETAIL_ID}.json'

    client.get_character_detail(DETAIL_ID)
    assert detail_path.is_file()

    # 缓存删掉了：进程内与磁盘都不留，下一次查询重新取
    client.forget(cache_key)
    assert not detail_path.exists()
    client.get_character_detail(DETAIL_ID)
    assert len(fetch.calls) == 2

    # 模拟文件删不掉：删除失败后文件还在，且按删除那一刻的修改时间被忽略
    real_unlink = Path.unlink

    def _fail_unlink(self: Path, missing_ok: bool = False) -> None:
        if self == detail_path:
            raise OSError('模拟文件被占用删不掉')
        real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, 'unlink', _fail_unlink)
    client.forget(cache_key)
    assert detail_path.is_file()

    # 进程内已删、磁盘被忽略：取数失败也没有旧数据可回退，加前缀后报错
    # （这次失败同时记下失败时间）
    fetch.set_script(wiki_client.WikiRequestError('HTTP 503'))
    with pytest.raises(wiki_client.WikiRequestError) as exc_info:
        client.get_character_detail(DETAIL_ID)
    assert str(exc_info.value).startswith('取不到米游社官方 wiki 的数据：')
    assert len(fetch.calls) == 3

    # 拨过失败记录的重试窗口（过期记录删掉）；写回文件并改它的修改时间：
    # 忽略清单不再生效，未过期的磁盘文件直接读回成功，不用重新取
    clock.advance(wiki_client.STALE_RETRY_SECONDS + 1)
    detail_path.write_bytes(raw)
    os.utime(detail_path, (clock.now - 7200, clock.now - 7200))
    result = client.get_character_detail(DETAIL_ID)
    assert _detail_title_of(result) == DETAIL_TITLE
    assert len(fetch.calls) == 3


def test_error_prefixes_by_source(tmp_path: Path) -> None:
    """文案按数据源分开：BWIKI 的三种情形各自带自己的类别前缀；页面不存在不落盘、
    不记失败记录。"""
    clock = _Clock()
    fetch = _FakeFetch()
    client = wiki_client.WikiClient(fetch=fetch, cache_dir=tmp_path, now=clock)

    # BWIKI 页面上没有这一页：用它自己的前缀，不落盘
    fetch.set_script(wiki_client.WikiPageNotFoundError('HTTP 404'))
    with pytest.raises(wiki_client.WikiPageNotFoundError) as exc_info:
        client.get_bwiki_page(BWIKI_PAGE_TITLE)
    assert str(exc_info.value).startswith('BWIKI 上没有这个页面：')
    assert not (tmp_path / f'bwiki_{BWIKI_PAGE_TITLE}.html').exists()

    # 页面不存在不记失败记录：紧接着换回正常取数，重新发请求并成功
    raw = (FIXTURES_DIR / BWIKI_PAGE_FILE).read_bytes()
    fetch.set_script((raw.decode('utf-8'), raw))
    client.get_bwiki_page(BWIKI_PAGE_TITLE)
    assert len(fetch.calls) == 2

    # BWIKI 页面对不上
    fetch.set_script(wiki_client.WikiStructureError('HTTP 405'))
    clock.advance(wiki_client.CACHE_TTL_SECONDS + 1)
    with pytest.raises(wiki_client.WikiStructureError) as exc_info:
        client.get_bwiki_page(BWIKI_PAGE_TITLE)
    assert str(exc_info.value).startswith('BWIKI 的页面对不上：')

    # BWIKI 页面没取到（这次真的没取到）：换一个没有缓存的标题，前缀带 BWIKI
    fetch.set_script(wiki_client.WikiRequestError('HTTP 503'))
    with pytest.raises(wiki_client.WikiRequestError) as exc_info:
        client.get_bwiki_page('三月七•巡猎')
    assert str(exc_info.value).startswith('取不到 BWIKI 的数据：')
    assert not (tmp_path / 'bwiki_三月七•巡猎.html').exists()


class _FakeResponse:
    """假响应：固定状态码与响应体。"""

    def __init__(self, status_code: int, content: bytes = b'{}') -> None:
        self.status_code = status_code
        self.content = content

    def json(self) -> object:
        return json.loads(self.content.decode('utf-8'))


class _FakeSession:
    """假会话：按预设结果返回假响应或抛连接异常，记录请求数与在途请求数的峰值。

    Args:
        outcome: 每次请求的结果——_FakeResponse 正常返回，requests.RequestException
            实例则抛出。
        request_seconds: 每次请求耗时（真睡），用来让并发用例里的两根线程真的重叠。
    """

    def __init__(
        self,
        outcome: _FakeResponse | requests.RequestException,
        request_seconds: float = 0.0,
    ) -> None:
        self._outcome = outcome
        self._request_seconds = request_seconds
        self._lock = threading.Lock()
        self.calls = 0
        self.in_flight = 0
        self.max_in_flight = 0

    def get(
        self,
        url: str,
        headers: dict[str, str] | None = None,
        timeout: object = None,
    ) -> _FakeResponse:
        with self._lock:
            self.calls += 1
            self.in_flight += 1
            self.max_in_flight = max(self.max_in_flight, self.in_flight)
        try:
            if self._request_seconds:
                time.sleep(self._request_seconds)
            if isinstance(self._outcome, Exception):
                raise self._outcome
            return self._outcome
        finally:
            with self._lock:
                self.in_flight -= 1


@pytest.mark.parametrize(
    ('kind', 'outcome', 'expected'),
    [
        (wiki_client.CONTENT_JSON, requests.ConnectionError('连接被拒'), wiki_client.WikiRequestError),
        (wiki_client.CONTENT_JSON, _FakeResponse(500), wiki_client.WikiRequestError),
        (wiki_client.CONTENT_JSON, _FakeResponse(429), wiki_client.WikiRequestError),
        (wiki_client.CONTENT_JSON, _FakeResponse(404), wiki_client.WikiStructureError),
        (wiki_client.CONTENT_HTML, _FakeResponse(404), wiki_client.WikiPageNotFoundError),
    ],
    ids=['连接失败', 'HTTP 500', 'HTTP 429', '官方详情 HTTP 404', 'BWIKI 页面 HTTP 404'],
)
def test_fetcher_failed_requests_raise_mapped_errors(
    kind: str,
    outcome: _FakeResponse | requests.RequestException,
    expected: type[Exception],
) -> None:
    """连接失败、HTTP 429 / 5xx 抛 WikiRequestError；429 以外的 4xx 抛 WikiStructureError，
    其中 BWIKI 页面地址（内容类型是 html）的 404 抛 WikiPageNotFoundError。

    只发一次，不重试。
    """
    session = _FakeSession(outcome)
    fetcher = wiki_client.RequestsFetcher(sleep=lambda _seconds: None, session=session)
    with pytest.raises(expected):
        fetcher('https://wiki.example.com/page', kind)
    assert session.calls == 1


@pytest.mark.parametrize(
    ('kind', 'content', 'expected_text'),
    [
        (wiki_client.CONTENT_JSON, b'{"retcode": 0}', None),
        (wiki_client.CONTENT_JSON, '<html>不是 JSON</html>'.encode(), '响应体不是 JSON'),
        (wiki_client.CONTENT_HTML, '页面正文'.encode(), None),
        (wiki_client.CONTENT_HTML, b'\xff\xfe\xff', '响应体不是 UTF-8 文本'),
        (
            wiki_client.CONTENT_HTML,
            '<html>人机验证页</html>'.encode(),
            '返回的内容不是维基页面',
        ),
    ],
    ids=['JSON 正常', 'JSON 体不是 JSON', 'HTML 正常', 'HTML 不是 UTF-8', 'HTML 不是维基页面'],
)
def test_fetcher_body_parsing_by_kind(
    kind: str, content: bytes, expected_text: str | None
) -> None:
    """响应体按内容类型解析：JSON 走 response.json()，HTML 按 UTF-8 解码并认两个维基
    页面标记；解析不了的归「这次没取到」（WikiRequestError）。"""
    html_ok = kind == wiki_client.CONTENT_HTML and expected_text is None
    if html_ok:
        content = (
            '<html><div id="mw-parser-output">正文</div>'
            '<script>wgPageName = "x"</script></html>'.encode()
        )
    session = _FakeSession(_FakeResponse(200, content))
    fetcher = wiki_client.RequestsFetcher(sleep=lambda _seconds: None, session=session)

    if expected_text is None:
        body, raw = fetcher('https://wiki.example.com/page', kind)
        assert raw == content
        if kind == wiki_client.CONTENT_JSON:
            assert body == {'retcode': 0}
        else:
            assert 'mw-parser-output' in body
    else:
        with pytest.raises(wiki_client.WikiRequestError) as exc_info:
            fetcher('https://wiki.example.com/page', kind)
        assert expected_text in str(exc_info.value)


def test_fetcher_second_request_waits_for_min_interval() -> None:
    """距上一次请求结束不满最小间隔时，下一次请求前先睡够；第一次请求前不睡。

    注入一个不走的假时钟，两次请求之间的间隔恒为 0，要等待的时长就是最小间隔本身：
    断言是确定的，不依赖两次调用之间真实经过的时间。
    """
    sleep_requests: list[float] = []
    session = _FakeSession(_FakeResponse(200, b'{"retcode": 0}'))
    fetcher = wiki_client.RequestsFetcher(
        sleep=sleep_requests.append,
        session=session,
        monotonic=lambda: 1000.0,
    )

    fetcher('https://wiki.example.com/page', wiki_client.CONTENT_JSON)
    assert sleep_requests == []

    fetcher('https://wiki.example.com/page', wiki_client.CONTENT_JSON)
    assert len(sleep_requests) == 1
    assert sleep_requests[0] == pytest.approx(wiki_client.MIN_REQUEST_INTERVAL_SECONDS)


def test_fetcher_concurrent_requests_are_serialized() -> None:
    """两根线程同时调用时请求串行：任一时刻在途的请求至多一个。"""
    session = _FakeSession(_FakeResponse(200, b'{"retcode": 0}'), request_seconds=0.05)
    fetcher = wiki_client.RequestsFetcher(sleep=lambda _seconds: None, session=session)
    barrier = threading.Barrier(2)

    def _run() -> None:
        barrier.wait()
        fetcher('https://wiki.example.com/page', wiki_client.CONTENT_JSON)

    threads = [threading.Thread(target=_run) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert session.calls == 2
    assert session.max_in_flight == 1
