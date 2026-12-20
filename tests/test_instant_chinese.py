"""Chinese instant commands: local shortcuts, scrolling, tabs, zoom, click,
repeat and open, matched without a model and still decided by the safety gate."""

import asyncio
import pytest

from brain_host import as_brain_host
from test_instant import NoNetwork, ack, client, send, until

from freefall import instant
from freefall.server import routines
from freefall.tasks.routines import Routine, Step

MAC = {
    "find": ("cmd", "f"),
    "back": ("cmd", "["),
    "forward": ("cmd", "]"),
    "reload": ("cmd", "r"),
    "new_tab": ("cmd", "t"),
    "undo": ("cmd", "z"),
}
OTHER = {
    "find": ("control", "f"),
    "back": ("alt", "left"),
    "forward": ("alt", "right"),
    "reload": ("control", "r"),
    "new_tab": ("control", "t"),
    "undo": ("control", "z"),
}


@pytest.mark.parametrize(
    "text, name",
    [
        ("查找", "find"),
        ("打开查找栏", "find"),
        ("页内查找。", "find"),
        ("请帮我刷新一下", "reload"),
        ("刷新页面", "reload"),
        ("重新加载", "reload"),
        ("后退", "back"),
        ("返回上一页", "back"),
        ("前进", "forward"),
        ("新标签页", "new_tab"),
        ("打开新标签页", "new_tab"),
        ("新建标签", "new_tab"),
        ("撤销", "undo"),
        ("撤回上一步。", "undo"),
    ],
)
def test_chinese_shortcuts_map_per_platform(text, name):
    mac = instant.match(text, platform="macos", app="Safari")
    win = instant.match(text, platform="windows", app="chrome.exe")
    assert mac is not None and mac.kind == "press" and mac.keys == MAC[name], text
    assert win is not None and win.kind == "press" and win.keys == OTHER[name], text


@pytest.mark.parametrize("text", ["查找", "刷新", "后退", "前进", "新标签页", "打开查找栏"])
def test_chinese_browser_shortcuts_skip_non_browser(text):
    assert instant.match(text, platform="macos", app="Xcode") is None
    assert instant.match(text, platform="macos", app="Mail") is None
    assert instant.match(text, platform="macos", app=None) is None


def test_chinese_undo_works_globally():
    got = instant.match("撤销", platform="macos", app="Xcode")
    assert got is not None and got.keys == ("cmd", "z")


@pytest.mark.parametrize(
    "text, kind, dy, pages",
    [
        ("往下滑", "scroll", instant.DEFAULT_NOTCHES * instant.NOTCH_PX, 0.0),
        ("向下滚动", "scroll", instant.DEFAULT_NOTCHES * instant.NOTCH_PX, 0.0),
        ("往上滑一下", "scroll", -instant.DEFAULT_NOTCHES * instant.NOTCH_PX, 0.0),
        ("往下滑一点", "scroll", instant.NOTCH_PX, 0.0),
        ("往下滑很多", "scroll", 8 * instant.NOTCH_PX, 0.0),
        ("向下滚5格", "scroll", 5 * instant.NOTCH_PX, 0.0),
        ("往上滑三下", "scroll", -3 * instant.NOTCH_PX, 0.0),
        ("往下翻页", "scroll", 0, 1.0),
        ("下翻半页", "scroll", 0, 0.5),
        ("向上翻两页", "scroll", 0, -2.0),
    ],
)
def test_chinese_scroll_and_page_scroll(text, kind, dy, pages):
    got = instant.match(text, platform="macos", app="Safari")
    assert got is not None and got.kind == kind, text
    assert got.dy == dy and got.pages == pages, (text, got)


def test_chinese_tabs_zoom_click_repeat_open():
    assert instant.match("下一个标签页", platform="macos", app="Safari").keys == ("control", "tab")
    assert instant.match("切换到上一个标签", platform="macos", app="Safari").keys == ("control", "shift", "tab")
    assert instant.match("放大页面", platform="macos", app="Safari").keys == ("cmd", "=")
    assert instant.match("缩小", platform="windows", app="chrome.exe").keys == ("control", "-")

    click = instant.match("点一下", platform="macos")
    assert click is not None and click.kind == "click" and click.count == 1 and click.button == "left"
    dbl = instant.match("双击", platform="macos")
    assert dbl is not None and dbl.kind == "click" and dbl.count == 2
    rclick = instant.match("右键点击", platform="macos")
    assert rclick is not None and rclick.kind == "click" and rclick.button == "right"

    rep = instant.match("再来一次", last_scroll=(10.0, 0, 360), now=15.0)
    assert rep is not None and rep.kind == "repeat" and rep.scale == 1.0
    rep_half = instant.match("再滑一点", last_scroll=(10.0, 0, 360), now=15.0)
    assert rep_half is not None and rep_half.kind == "repeat" and rep_half.scale == 0.5

    op_app = instant.match("打开微信", platform="macos")
    assert op_app is not None and op_app.kind == "open" and op_app.text == "微信"
    op_url = instant.match("打开 github.com", platform="macos")
    assert op_url is not None and op_url.kind == "open" and op_url.text == "https://github.com"


@pytest.mark.parametrize(
    "text",
    [
        "查找张三",
        "打开设置并开启深色模式",
        "刷新页面然后关闭",
        "撤销最近三次修改",
        "打开新标签页访问百度",
        "「撤销」",
        "打开微信给张三发消息",
        "转发这封邮件",
    ],
)
def test_chinese_ambiguous_or_multi_step_go_to_model(text):
    assert instant.match(text, platform="macos", app="Safari") is None


def test_chinese_instant_runs_without_model(monkeypatch):
    as_brain_host(monkeypatch, "macos")
    net = NoNetwork(monkeypatch)

    async def run():
        async with client("background") as (ws, s):
            await send(ws, "client.state", held=[], frontmost_app="Safari")
            await send(ws, "input.text.append", text="请帮我刷新一下。")
            c = (await until(ws, "computer.commands"))["cmds"][0]
            assert c["line"] == "press cmd+r"
            await ack(ws, c)
            await until(ws, "task.updated", state="done")
            await asyncio.wait_for(s.job, 1)

    asyncio.run(run())
    assert net.calls == []


def test_chinese_routine_trigger():
    r = Routine("check mail", "Mail", (Step("press", "AXButton", "Refresh"),))
    cat = {"晨间巡检": r}
    assert routines.match(cat, "运行 晨间巡检") is r
    assert routines.match(cat, "运行晨间巡检。") is r
    assert routines.match(cat, "run 晨间巡检") is r
