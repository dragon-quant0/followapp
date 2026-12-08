"""The members' web app (the same code as the phone app, react-native-web) in a
phone-sized browser: login, swiping between the tabs, the trades, picks with a
position and their limit, refreshing the account, dragging the K-line, the plans."""

import re

import pytest
from playwright.sync_api import expect

from conftest import REMOTE_ACTION_MS, keep_screenshot

PHONE = {"width": 390, "height": 844}
# the plan the seats test puts on sale for a moment, and its seats when it has none
SEATS_PLAN = "vip"
SEATS_FOR_THE_TEST = 50
PRICE_FOR_THE_TEST = 999.0


@pytest.fixture
def member_page(browser, target, web_app, request):
    """A new member signed in to the web app in a phone-sized page."""
    api = target.console_api()
    account, password, _ = target.member(api)
    context = browser.new_context(viewport=PHONE, locale="zh-CN", timezone_id="Asia/Shanghai", has_touch=True)
    if target.remote:
        context.set_default_timeout(REMOTE_ACTION_MS)
    page = context.new_page()
    page.goto(web_app)
    page.get_by_placeholder("手机号或邮箱").fill(account)
    page.get_by_placeholder("密码").fill(password)
    page.get_by_text("登录", exact=True).click()
    expect(page.get_by_text("监控池", exact=True)).to_be_visible(timeout=20000)
    yield page
    keep_screenshot(request, page)
    context.close()


SWIPE_STEPS = 12


def finger(page, x, y, dx, dy=0):
    """A finger put down at (x, y) and moved by (dx, dy), as on a phone (Chromium's touch events)."""
    cdp = page.context.new_cdp_session(page)
    cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
    for step in range(1, SWIPE_STEPS + 1):
        cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [
            {"x": x + dx * step / SWIPE_STEPS, "y": y + dy * step / SWIPE_STEPS}]})
    cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    cdp.detach()


def swipe(page, dx):
    box = page.get_by_test_id("home-tabs").bounding_box()
    finger(page, box["x"] + box["width"] / 2 - dx / 2, box["y"] + box["height"] / 3, dx, 4)


def test_swiping_moves_between_the_tabs(member_page):
    page = member_page
    # the app opens on 跟仓; a swipe to the left goes to 自选, two to the right to 监控池
    expect(page.get_by_text("中国平安", exact=False).first).to_be_visible()
    swipe(page, -200)
    expect(page.get_by_text("还没有自选", exact=False)).to_be_visible()
    swipe(page, 200)
    swipe(page, 200)
    expect(page.get_by_text("比亚迪", exact=False).first).to_be_visible()
    expect(page.get_by_text("剩余", exact=False).first).to_be_visible()


def test_trade_steps_show_the_price_before_the_position(member_page):
    card = member_page.locator("div", has_text="中国平安").filter(has_text="加仓").last
    expect(card).to_be_visible()
    assert re.search(r"\d+\.\d\d\s*30%", card.inner_text()), card.inner_text()


def test_a_pick_asks_for_its_position_and_four_is_the_most(member_page):
    page = member_page
    page.get_by_text("监控池", exact=True).click()
    for n in range(4):
        page.get_by_text("☆ 自选").first.click()
        expect(page.get_by_test_id("pick-position")).to_be_visible()
        if n == 0:
            page.get_by_test_id("pick-position").fill("15")
        page.get_by_test_id("pick-confirm").click()
        expect(page.get_by_text("★ 已自选")).to_have_count(n + 1)
    messages = []
    page.once("dialog", lambda dialog: (messages.append(dialog.message), dialog.accept()))
    page.get_by_text("☆ 自选").first.click()
    expect(page.get_by_test_id("pick-position")).to_be_hidden()
    page.wait_for_timeout(500)
    assert messages and "最多 4 只" in messages[0], messages
    page.get_by_text("自选", exact=True).click()
    expect(page.get_by_text("自选平均（按仓位）")).to_be_visible()
    expect(page.get_by_text("仓位 15%", exact=False)).to_have_count(1)
    expect(page.get_by_text("仓位 30%", exact=False)).to_have_count(3)
    page.get_by_text("改仓位").first.click()
    page.get_by_test_id("pick-position").fill("12")
    page.get_by_test_id("pick-confirm").click()
    expect(page.get_by_text("仓位 12%", exact=False)).to_have_count(1)


def test_refreshing_the_account_says_when(member_page):
    page = member_page
    page.get_by_text("☰").click()
    page.get_by_text("我的账户").click()
    page.get_by_test_id("refresh-account").click()
    expect(page.get_by_text(re.compile(r"已刷新（\d\d:\d\d:\d\d）"))).to_be_visible()


def test_the_kline_drags_to_earlier_days(member_page):
    page = member_page
    page.get_by_text("中国平安", exact=False).first.click()
    first = page.get_by_test_id("kline-first-day")
    expect(first).to_have_text(re.compile(r"\d{4}-\d\d-\d\d"))
    before = first.inner_text()
    box = page.get_by_test_id("kline").bounding_box()
    finger(page, box["x"] + 30, box["y"] + box["height"] / 2, box["width"] - 60)
    expect(first).not_to_have_text(before)
    assert first.inner_text() < before
    page.get_by_text("最新").click()
    expect(first).to_have_text(before)


def test_the_plans_show_their_seats(member_page, target):
    # a plan on sale with seats for the test, as it was afterwards (a test server is shared)
    api = target.console_api()
    plan = next(p for p in api.get("/admin/plans").json() if p["tier"] == SEATS_PLAN)
    try:
        api.patch("/admin/plans/%s" % SEATS_PLAN, json={
            "enabled": True, "capacity": plan["capacity"] or SEATS_FOR_THE_TEST, "price": plan["price"] or PRICE_FOR_THE_TEST})
        page = member_page
        page.get_by_text("☰").click()
        page.get_by_text("开通 / 续费").click()
        expect(page.get_by_text("剩余名额", exact=False).first).to_be_visible()
    finally:
        api.patch("/admin/plans/%s" % SEATS_PLAN, json={key: plan[key] for key in ("enabled", "capacity", "price")})
