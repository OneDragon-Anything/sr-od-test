"""测试用的假取数回调与客户端工厂，服务层、收敛层、工具层的 wiki 测试共用。

不发真实网络请求：取数函数按地址返回 test/fixtures/wiki/ 里的样本；两份只有行迹
模块的详情样本（3121、7047）专供货币战争常规技能的测试；样本没有的角色现拼一份
（结构取自 detail_2300.json，行迹、星魂、晋阶三个模块原样沿用，标题与角色编号按
名单写），名单由内部新建的不带取数客户端的 CharacterService() 读。BWIKI 页面没有
样本的标题回黄泉那份角色页样本。要造故障的用例（接口对不上、解析不了、取不到、
页面不存在）自己注入只返回坏数据或只抛异常的取数函数，不用这里这份。
"""

import copy
import json
import urllib.parse
from pathlib import Path

from sr_od.services.character.character_service import CharacterService
from sr_od.services.wiki_client import BWIKI_BASE_URL, CONTENT_JSON, FetchFn, WikiClient

FIXTURES_DIR = Path(__file__).resolve().parents[1] / 'fixtures' / 'wiki'

_SYNTH_MODULE_SOURCE_ID = 2300
"""现拼详情时模块取自这份样本（样本裁剪时只留行迹、星魂、晋阶三个模块）。"""


def make_fake_wiki_fetch() -> tuple[FetchFn, list[str]]:
    """返回（取数函数, 调用记录）。每取一次往记录里追加一个地址；
    断言「这次查询没有取数」就看这份记录。"""
    calls: list[str] = []

    def fetch(url: str, kind: str) -> tuple[object, bytes]:
        calls.append(url)
        if kind == CONTENT_JSON:
            raw = _detail_raw(_content_id_of(url))
            return json.loads(raw.decode('utf-8')), raw
        raw = _bwiki_raw(_title_of(url))
        return raw.decode('utf-8'), raw

    return fetch, calls


def make_wiki_client(cache_dir: Path) -> WikiClient:
    """返回注入了 make_fake_wiki_fetch 那份取数函数、缓存目录是 cache_dir 的客户端。
    缓存文件不写进项目目录。"""
    fetch, _calls = make_fake_wiki_fetch()
    return WikiClient(fetch=fetch, cache_dir=cache_dir)


def _content_id_of(url: str) -> int:
    """官方详情地址 → 词条编号（query 里的 content_id）。"""
    params = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    return int(params['content_id'][0])


def _title_of(url: str) -> str:
    """BWIKI 页面地址 → 页面标题（引号转义还原）。"""
    return urllib.parse.unquote(url.removeprefix(BWIKI_BASE_URL))


def _detail_raw(content_id: int) -> bytes:
    """官方详情的原始字节：有样本用样本，没有的现拼一份。"""
    path = FIXTURES_DIR / f'detail_{content_id}.json'
    if path.is_file():
        return path.read_bytes()
    return _synth_detail_raw(content_id)


def _synth_detail_raw(content_id: int) -> bytes:
    """现拼一份官方详情：词条编号写请求的编号，标题写名单中文名，角色编号写名单
    avatar_id，三个模块原样取自样本。名单里没有这个词条编号时抛 ValueError。"""
    body = copy.deepcopy(
        json.loads((FIXTURES_DIR / f'detail_{_SYNTH_MODULE_SOURCE_ID}.json').read_bytes().decode('utf-8'))
    )
    roster = CharacterService()
    char = next(c for c in roster.characters if c.wiki_content_id == content_id)
    content = body['data']['content']
    content['id'] = content_id
    content['title'] = char.cn
    content['rpg_new_tmp_content']['base']['userInfo']['avatarId'] = str(char.avatar_id)
    return json.dumps(body, ensure_ascii=False).encode('utf-8')


def _bwiki_raw(title: str) -> bytes:
    """BWIKI 页面的原始字节：有样本用样本，没有的回黄泉那份角色页样本。"""
    path = FIXTURES_DIR / f'bwiki_char_{title}.html'
    if path.is_file():
        return path.read_bytes()
    if title == '惊魂夜':
        return (FIXTURES_DIR / 'bwiki_cone_惊魂夜.html').read_bytes()
    return (FIXTURES_DIR / 'bwiki_char_黄泉.html').read_bytes()
