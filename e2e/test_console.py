"""The admin console the server serves, in a browser: sign-in, language, the
Signals tab, members, plans with seats and the QR code, reports and their CSV."""

import csv
import io
import struct

from playwright.sync_api import expect

from conftest import CONSOLE, console_request


def chinese(page):
    page.select_option("#lang", "zh")
    page.wait_for_load_state("load")
    expect(page.locator("#status")).to_contain_text("数据版本")


def test_sign_in_wrong_password_language_and_one_session(page, browser, target):
    page.goto(target.base_url + "/console/")
    expect(page.locator("#login-screen")).to_be_visible()
    page.fill("input[name=user]", "admin")
    page.fill("input[name=password]", "wrong-password")
    page.click("#login-form button[type=submit]")
    expect(page.locator("#login-message")).to_contain_text("Wrong user or password")
    page.fill("input[name=password]", target.console_password)
    page.click("#login-form button[type=submit]")
    expect(page.locator("#login-screen")).to_be_hidden()
    chinese(page)
    expect(page.locator("header nav button[data-tab=signals]")).to_have_text("信号")
    # no API keys in the console on the server, no strategy field
    expect(page.locator("header nav button[data-tab=keys]")).to_be_hidden()
    expect(page.locator("input[name=strategy]")).to_have_count(0)
    elsewhere = browser.new_context().new_page()
    elsewhere.goto(target.base_url + "/console/")
    elsewhere.fill("input[name=user]", "admin")
    elsewhere.fill("input[name=password]", target.console_password)
    elsewhere.click("#login-form button[type=submit]")
    expect(elsewhere.locator("#toast")).to_contain_text("signed out")
    page.click("header nav button[data-tab=users]")
    expect(page.locator("#login-message")).to_contain_text("在别处登录", timeout=20000)
    elsewhere.context.close()


def test_stock_suggestions_are_clickable(console):
    console.fill("#watch-search", "gzmt")
    expect(console.locator("#watch-suggest div[data-i='0']")).to_contain_text("贵州茅台")
    console.click("#watch-suggest div[data-i='0']")
    expect(console.locator("#watch-items")).to_contain_text("600519.XSHG")
    console.fill("#watch-search", "zzzzqx")
    expect(console.locator("#watch-suggest .empty")).to_contain_text("zzzzqx")
    console.fill("#trade-search", "ndsd")
    console.click("#trade-suggest div[data-i='0']")
    expect(console.locator("#trade-picked")).to_contain_text("宁德时代")
    expect(console.locator("input[name=position_pct]")).to_have_value("30")
    console.select_option("select[name=action]", "clear")
    expect(console.locator("input[name=position_pct]")).to_have_value("0")


# stocks the publishing test may use: the first one not held on the server (pinyin, code)
TRADE_STOCKS = [("byd", "002594.XSHE"), ("zsyh", "600036.XSHG"), ("gzmt", "600519.XSHG")]


def test_publish_watch_and_trade_tickets(console, target, publishes):
    held = {p["code"] for p in console_request(console, target, "GET", "/admin/positions")}
    pinyin, code = next(stock for stock in TRADE_STOCKS if stock[1] not in held)
    before = max([s["id"] for s in console_request(console, target, "GET", "/admin/signals?limit=1")] or [0])
    try:
        console.once("dialog", lambda dialog: dialog.accept())
        console.fill("#watch-search", pinyin)
        console.click("#watch-suggest div[data-i='0']")
        console.click("#watch-form button[type=submit]")
        expect(console.locator("#toast")).to_contain_text("Watch list published")
        first = console.locator("#signal-rows tr").first
        # one label per ticket, not "watch · watch"
        expect(first.locator("td").nth(2)).to_have_text("watch")
        console.fill("#trade-search", pinyin)
        console.click("#trade-suggest div[data-i='0']")
        console.fill("input[name=position_pct]", "20")
        console.once("dialog", lambda dialog: dialog.accept())
        console.click("#trade-form button[type=submit]")
        expect(console.locator("#position-rows")).to_contain_text(code)
        row = console.locator("#position-rows tr", has_text=code)
        row.locator("button[data-fill=clear]").click()
        expect(console.locator("input[name=position_pct]")).to_have_value("0")
        console.once("dialog", lambda dialog: dialog.accept())
        console.click("#trade-form button[type=submit]")
        expect(console.locator("#position-rows")).not_to_contain_text(code)
        expect(console.locator("#signal-rows tr").first.locator("td").nth(2)).to_have_text("clear")
    finally:
        target.published += [s["id"] for s in console_request(console, target, "GET", "/admin/signals?limit=20")
                             if s["id"] > before and s["code"] == code]


def test_a_quant_strategy_pauses_and_resumes(console, target, publishes):
    strategy = "e2e-quant%s" % target.run
    watch = {"items": [{"code": "600036.XSHG"}], "days": 1, "strategy": strategy}
    target.published += [s["id"] for s in console_request(console, target, "POST", "/admin/watch", watch)["signals"]]
    console.reload()
    row = console.locator("#strategy-rows tr", has_text=strategy)
    expect(row).to_contain_text("publishing")
    console.once("dialog", lambda dialog: dialog.accept())
    row.locator("button").click()
    expect(console.locator("#toast")).to_contain_text("Strategy paused")
    expect(row).to_contain_text("paused")
    refused = console.request.fetch(target.base_url + "/admin/watch", method="POST", data=watch, headers=CONSOLE)
    assert refused.status == 423
    console.once("dialog", lambda dialog: dialog.accept())
    row.locator("button").click()
    expect(console.locator("#toast")).to_contain_text("Strategy resumed")
    expect(row).to_contain_text("publishing")


def test_tier_names_follow_the_language_and_dates_fit(demo_data, console, target):
    account, _, _ = target.member(console.request, tier="vip")
    console.reload()
    console.click("header nav button[data-tab=users]")
    row = console.locator("#user-rows tr", has_text=account)
    expect(row.locator("select[data-tier] option:checked")).to_have_text("VIP")
    chinese(console)
    console.click("header nav button[data-tab=users]")
    labels = {plan["tier"]: plan["label"] for plan in console_request(console, target, "GET", "/admin/plans")}
    expect(row.locator("select[data-tier] option:checked")).to_have_text(labels["vip"])
    date_cell = row.locator("td.date").first
    assert date_cell.evaluate("cell => getComputedStyle(cell).whiteSpace") == "nowrap"
    assert date_cell.bounding_box()["width"] >= 90


def bmp(side):
    """A side x side BMP (not PNG or JPEG), for the QR upload."""
    row = bytes([0, 0, 0] * side)
    pixels = row * side
    header = struct.pack("<2sIHHI", b"BM", 54 + len(pixels), 0, 0, 54)
    info = struct.pack("<IiiHHIIiiII", 40, side, side, 1, 24, 0, len(pixels), 2835, 2835, 0, 0)
    return header + info + pixels


def test_plans_have_seats_and_any_picture_is_a_qr_code(console, target, tmp_path):
    # the server's own QR code and vip seats come back afterwards (a test server is shared)
    settings = console_request(console, target, "GET", "/admin/settings")
    vip_before = next(p for p in console_request(console, target, "GET", "/admin/plans") if p["tier"] == "vip")
    try:
        console.click("header nav button[data-tab=plans]")
        vip = console.locator("#plan-rows tr[data-plan=vip]")
        vip.locator("input[name=capacity]").fill("3")
        vip.locator("button[data-save-plan=vip]").click()
        expect(console.locator("#toast")).to_contain_text("saved")
        expect(console.locator("#plan-rows tr[data-plan=vip] td").nth(6)).to_contain_text("/ 3")
        picture = tmp_path / "qr.bmp"
        picture.write_bytes(bmp(1200))
        console.set_input_files("#qr-file", str(picture))
        expect(console.locator("#qr-preview")).to_be_visible()
        source = console.locator("#qr-preview").get_attribute("src")
        assert source.startswith(("data:image/png;base64,", "data:image/jpeg;base64,")) and len(source) < 400_000
        console.click("#settings-form button[type=submit]")
        expect(console.locator("#toast")).to_contain_text("Settings saved")
    finally:
        console_request(console, target, "PATCH", "/admin/settings", {"payment_qr": settings["payment_qr"]})
        console_request(console, target, "PATCH", "/admin/plans/vip", {"capacity": vip_before["capacity"]})


def test_reports_show_the_demo_revenue_and_csv_follows_the_language(demo_data, console):
    chinese(console)
    console.click("header nav button[data-tab=reports]")
    expect(console.locator("#report-head")).to_contain_text("付款笔数")
    revenue = [cell for cell in console.locator("#report-rows tr td:nth-child(2)").all_inner_texts()[:-1]
               if float(cell or 0) > 0]
    assert len(revenue) >= 4
    with console.expect_download() as download:
        console.click("#report-csv")
    assert download.value.suggested_filename.startswith("收入汇总-")
    text = open(download.value.path(), encoding="utf-8-sig").read()
    head = next(csv.reader(io.StringIO(text)))
    assert head[:4] == ["月份", "收入", "付款笔数", "新会员"]
    assert any(cell.startswith("等级 ") for cell in head)
    assert "合计" in text
