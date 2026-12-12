"""游戏配置 MCP 工具(game_config_tools)的行为测试:update_game_config 改语言后的同步动作。"""

from unittest.mock import MagicMock

from mcp.server import MCPServer

from one_dragon.utils import i18_utils
from sr_od.backend.mcp.game_config_tools import register_game_config_tools


def test_update_game_config_lang_refreshes_default_language(monkeypatch) -> None:
    """update_game_config(key='lang') 之后,程序里带翻译的文字的默认语言跟着换成新值。

    期望表现:在游戏画面上找文字时拿来对照的文字按默认语言翻译(画面建档里各文字区域要找的文字、
    代码里写死的对照文字都是),所以配置里的语言换了,默认语言要一起换。
    故障形态:只改配置和找窗口用的标题、不刷新默认语言时,对照文字还是原来的语言;
    「界面英文 + 配置 cn」时按 SwitchLanguageOp 的文件说明先调本工具校正配置,这一步就达不到目的。
    """
    # 默认语言是模块级全局变量:先设成 cn 再改,测试结束由 monkeypatch 还原,不污染别的测试
    monkeypatch.setattr(i18_utils, '_default_lang', 'cn')
    backend = MagicMock()  # 改语言会写配置文件,用假后端,不碰真实配置
    mcp = MCPServer('test_game_config_tools')
    register_game_config_tools(mcp, backend)
    tool = mcp._tool_manager._tools['update_game_config']
    fn = getattr(tool, 'fn', None) or getattr(tool, 'func', None)

    fn(key='lang', value='en')

    assert i18_utils.get_default_lang() == 'en'
