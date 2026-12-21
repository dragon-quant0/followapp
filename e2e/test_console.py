"""The admin console the server serves, in a browser: sign-in, language, the
Signals tab, members, plans with seats and the QR code, reports and their CSV."""

import csv
import io
import re
import struct

import pytest
from playwright.sync_api import expect

from conftest import CONSOLE, answer, console_request


def chinese(page):
    page.select_option("#lang", "zh")
    page.wait_for_load_state("load")
    expect(page.locator("#about-facts")).to_contain_text("数据修订号")


def test_a_tab_in_the_address_stays_hidden_until_the_session_is_known(page, target):
    held = []
    page.route("**/admin/console/session", lambda route: held.append(route))
    page.goto(target.base_url + "/console/#about")
    for _ in range(100):
        if held:
            break
        page.wait_for_timeout(50)
    assert held, "the page asked for no session"
    expect(page.locator("header strong")).to_be_visible()
    expect(page.locator("section#about")).to_be_hidden()
    expect(page.locator("#login-screen")).to_be_hidden()
    held[0].continue_()
    expect(page.locator("#login-screen")).to_be_visible()
    expect(page.locator("section#about")).to_be_hidden()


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
        console.fill("#watch-search", pinyin)
        console.click("#watch-suggest div[data-i='0']")
        console.click("#watch-form button[type=submit]")
        # the console's own dialog says what goes out before it does
        expect(console.locator("#dialog-text")).to_contain_text(code)
        answer(console)
        expect(console.locator("#toast")).to_contain_text("Watch list published")
        first = console.locator("#signal-rows tr").first
        # one label per ticket, not "watch · watch"
        expect(first.locator("td").nth(2)).to_have_text("watch")
        console.fill("#trade-search", pinyin)
        console.click("#trade-suggest div[data-i='0']")
        console.fill("input[name=position_pct]", "20")
        console.click("#trade-form button[type=submit]")
        answer(console)
        expect(console.locator("#position-rows")).to_contain_text(code)
        # published, the form is empty again, like the watch list's
        expect(console.locator("#trade-picked")).to_have_class(re.compile(r"\bnone\b"))
        expect(console.locator("input[name=position_pct]")).to_have_value("30")
        # the capital band stays open: it does not fold
        expect(console.locator("#signals .card.nofold > h3")).not_to_have_class(re.compile(r"\bfold\b"))
        row = console.locator("#position-rows tr", has_text=code)
        row.locator("button[data-fill=clear]").click()
        expect(console.locator("input[name=position_pct]")).to_have_value("0")
        console.click("#trade-form button[type=submit]")
        answer(console)
        expect(console.locator("#position-rows")).not_to_contain_text(code)
        expect(console.locator("#signal-rows tr").first.locator("td").nth(2)).to_have_text("clear")
    finally:
        target.published += [s["id"] for s in console_request(console, target, "GET", "/admin/signals?limit=20")
                             if s["id"] > before and s["code"] == code]


def test_a_ticket_goes_to_its_band_and_the_smaller_ones_ticked(console, target, publishes):
    held = {(p["band"], p["code"]) for p in console_request(console, target, "GET", "/admin/positions")}
    pinyin, code = next(s for s in TRADE_STOCKS if ("b2", s[1]) not in held and ("b3", s[1]) not in held)
    before = max([s["id"] for s in console_request(console, target, "GET", "/admin/signals?limit=1")] or [0])
    try:
        # the smallest band sends to no other; a larger one to the smaller ones only, not itself;
        # switching asks the server nothing (the console's data is at hand)
        expect(console.locator("#trade-bands input")).to_have_count(0)
        asked = []
        console.on("request", lambda r: asked.append(r.url) if "/admin/" in r.url and "/admin/overview" not in r.url else None)
        console.locator("#signal-bands [data-chip=b3]").click()
        expect(console.locator("#signal-bands [data-chip=b3]")).to_have_class("chip active")
        assert asked == []
        expect(console.locator("#trade-bands input")).to_have_count(2)
        expect(console.locator("#trade-bands input[value=b3], #trade-bands input[value=b4]")).to_have_count(0)
        console.locator("#trade-bands input[value=b2]").check()
        console.fill("#trade-search", pinyin)
        console.click("#trade-suggest div[data-i='0']")
        console.fill("input[name=position_pct]", "20")
        console.click("#trade-form button[type=submit]")
        answer(console)
        expect(console.locator("#position-rows")).to_contain_text(code)
        bands = {p["band"] for p in console_request(console, target, "GET", "/admin/positions") if p["code"] == code}
        assert {"b2", "b3"} <= bands
        if ("b1", code) not in held:
            console.locator("#signal-bands [data-chip=b1]").click()
            expect(console.locator("#position-rows")).not_to_contain_text(code)
            console.locator("#signal-bands [data-chip=b3]").click()
        # cleared in both again: a position's button starts from its band, b2 ticked by hand
        console.locator("#position-rows tr", has_text=code).locator("button[data-fill=clear]").click()
        console.locator("#trade-bands input[value=b2]").check()
        console.click("#trade-form button[type=submit]")
        answer(console)
        expect(console.locator("#position-rows")).not_to_contain_text(code)
        assert not [p for p in console_request(console, target, "GET", "/admin/positions?band=b2") if p["code"] == code]
    finally:
        target.published += [s["id"] for s in console_request(console, target, "GET", "/admin/signals?limit=20")
                             if s["id"] > before and s["code"] == code]


def test_a_quant_strategy_pauses_and_resumes(console, target, publishes):
    strategy = "e2e-quant%s" % target.run
    watch = {"items": [{"code": "600036.XSHG"}], "days": 1, "strategy": strategy, "bands": ["b1"]}
    target.published += [s["id"] for s in console_request(console, target, "POST", "/admin/watch", watch)["signals"]]
    console.reload()
    row = console.locator("#strategy-rows tr", has_text=strategy)
    expect(row).to_contain_text("publishing")
    row.locator("button").click()
    answer(console)
    expect(console.locator("#toast")).to_contain_text("Strategy paused")
    expect(row).to_contain_text("paused")
    refused = console.request.fetch(target.base_url + "/admin/watch", method="POST", data=watch, headers=CONSOLE)
    assert refused.status == 423
    row.locator("button").click()
    answer(console)
    expect(console.locator("#toast")).to_contain_text("Strategy resumed")
    expect(row).to_contain_text("publishing")


def test_tier_names_follow_the_language_and_dates_fit(demo_data, console, target):
    account, _, _ = target.member(tier="vip")
    console.reload()
    console.click("header nav button[data-tab=users]")
    row = console.locator("#user-rows tr", has_text=account)
    expect(row.locator("td").nth(3)).to_have_text("VIP")
    chinese(console)
    console.click("header nav button[data-tab=users]")
    labels = {plan["tier"]: plan["label"] for plan in console_request(console, target, "GET", "/admin/plans")}
    expect(row.locator("td").nth(3)).to_have_text(labels["vip"])
    date_cell = row.locator("td.date").first
    assert date_cell.evaluate("cell => getComputedStyle(cell).whiteSpace") == "nowrap"
    assert date_cell.bounding_box()["width"] >= 90


def test_a_resellers_key_is_made_and_revoked_in_its_panel(console, target):
    reseller, _, _ = target.member(tier="reseller")
    other, _, _ = target.member(tier="high")
    console.reload()
    console.click("header nav button[data-tab=users]")
    console.fill("#member-search", target.run)
    member = console.locator("#modal")
    # only a reseller's panel has the tab
    console.locator("#user-rows tr", has_text=other).locator("button[data-manage]").click()
    expect(member.locator("[data-member-tab=devices]")).to_be_visible()
    expect(member.locator("[data-member-tab=keys]")).to_have_count(0)
    console.locator("#modal-close").click()
    console.locator("#user-rows tr", has_text=reseller).locator("button[data-manage]").click()
    member.locator("[data-member-tab=keys]").click()
    expect(member.locator("#member-tab")).to_contain_text("no key yet")
    # the reseller's own band ticked; one more
    form = member.locator("#member-key-form")
    expect(form.locator("[name=band][value=b1]")).to_be_checked()
    form.locator("[name=band][value=b2]").check()
    form.locator("button[type=submit]").click()
    # shown once; OK saves the guide with the key, the bands and the members' address in it
    dialog = console.locator("#dialog")
    key = dialog.locator("[name=key]").input_value()
    assert key.startswith("fk_m_")
    with console.expect_download() as saved:
        console.locator("#dialog-ok").click()
    guide = open(saved.value.path(), encoding="utf-8").read()
    assert key in guide and "50万以下" in guide and "50–200万" in guide and "/ws?token=" in guide
    assert "github" not in guide.lower() and "/console" not in guide
    reseller_api = target.http({"Authorization": "Bearer " + key})
    assert reseller_api.get("/api/me").json()["bands"] == ["b1", "b2"]
    expect(member.locator("#member-tab tr", has_text=key[:10])).to_contain_text("50–200万")
    # other bands: a new key, the old one stops
    form.locator("[name=band][value=b1]").uncheck()
    form.locator("button[type=submit]").click()
    answer(console)
    newer = dialog.locator("[name=key]").input_value()
    console.locator("#dialog-cancel").click()
    assert reseller_api.get("/api/me").status_code == 401
    newer_api = target.http({"Authorization": "Bearer " + newer})
    assert newer_api.get("/api/me").json()["bands"] == ["b2"]
    row = member.locator("#member-tab tr", has_text=newer[:10])
    expect(member.locator("#member-tab tr", has_text=key[:10])).to_contain_text("revoked")
    row.locator("[data-revoke-member-key]").click()
    answer(console)
    expect(row).to_contain_text("revoked")
    assert newer_api.get("/api/me").status_code == 401
    # the audit trail stays inside the panel; a long detail opens on demand
    member.locator("[data-member-tab=audit]").click()
    opener = member.locator("#member-tab details.audit-detail summary").first
    expect(opener).to_be_visible()
    opener.click()
    expect(member.locator("#member-tab details.audit-detail pre").first).to_contain_text("bands")
    assert member.locator(".box-body").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    member.locator("[data-member-tab=keys]").click()
    # the guide again, without a key
    with console.expect_download() as again:
        member.locator("[data-reseller-guide]").click()
    keyless = open(again.value.path(), encoding="utf-8").read()
    assert key not in keyless and newer not in keyless and "管理员单独发给你" in keyless


def test_running_costs_come_out_of_the_revenue_before_it_is_shared(console):
    console.click("header nav button[data-tab=shares]")
    form = console.locator("#cost-form")
    form.locator("[name=name]").fill("e2e 服务器")
    form.locator("[name=kind]").select_option("prepaid")
    form.locator("[name=amount]").fill("500")
    form.locator("button[type=submit]").click()
    row = console.locator("#cost-rows tr", has_text="e2e 服务器")
    expect(row).to_contain_text("/ 500.00")
    expect(console.locator("#share-report")).to_contain_text("Running costs")
    # added this month: it may go
    row.locator("[data-delete-cost]").click()
    answer(console)
    expect(row).to_have_count(0)


def test_the_members_badge_counts_what_was_not_seen_and_one_device_shows_the_plans(console, target):
    member, password, _ = target.member()
    phone = target.http().post("/api/login", json={"account": member, "password": password, "device_id": "e2e-plans-phone",
                                                   "device_name": "e2e", "platform": "android"}).json()
    assert phone["user"]["show_plans"] is False
    visitor = target.http()
    account = "demo-e2e-%s-badge@example.org" % target.run
    assert visitor.post("/api/applications", json={"account": account, "band": "b1"}).status_code == 202
    console.reload()
    console.click("header nav button[data-tab=signals]")
    badge = console.locator("#users-badge .badge")
    expect(badge).to_be_visible()
    console.click("header nav button[data-tab=users]")
    expect(badge).to_have_count(0)
    # still pending in the tab, no more in the badge, also after a reload
    expect(console.locator("#application-rows tr", has_text=account)).to_be_visible()
    console.click("header nav button[data-tab=signals]")
    console.reload()
    expect(console.locator("#about-facts")).to_contain_text("Data revision")
    expect(badge).to_have_count(0)
    # 开通 / 续费 on one device of a member
    console.click("header nav button[data-tab=users]")
    console.fill("#member-search", member)
    console.locator("#user-rows tr", has_text=member).locator("button[data-manage]").click()
    panel = console.locator("#modal")
    panel.locator("[data-member-tab=devices]").click()
    panel.locator("[data-plans-device=e2e-plans-phone]").click()
    expect(console.locator("#toast")).to_contain_text("shown on this device")
    me = target.http({"Authorization": "Bearer " + phone["token"]}).get("/api/me").json()
    assert me["show_plans"] is True
    panel.locator("[data-plans-device=e2e-plans-phone]").click()
    expect(console.locator("#toast")).to_contain_text("hidden on this device")
    console.locator("#modal-close").click()


def test_members_are_filtered_blacklisted_and_deleted(console, target):
    vip, _, _ = target.member(tier="vip")
    other, _, other_id = target.member(tier="high")
    console.reload()
    console.click("header nav button[data-tab=users]")
    # a card folds to its title and opens again
    title = console.locator("#users .card h3", has_text="Members")
    title.click()
    expect(console.locator("#user-rows")).to_be_hidden()
    title.click()
    expect(console.locator("#user-rows")).to_be_visible()
    # the tier and the words narrow the list
    console.fill("#member-search", target.run)
    console.select_option("#member-tier", "vip")
    expect(console.locator("#user-rows tr", has_text=vip)).to_be_visible()
    expect(console.locator("#user-rows tr", has_text=other)).to_have_count(0)
    console.select_option("#member-tier", "")
    row = console.locator("#user-rows tr", has_text=other)
    expect(row).to_be_visible()
    # the member's panel: one button in the row; the title and × on top, tabs, the profile saved
    row.locator("button[data-manage]").click()
    member = console.locator("#modal")
    expect(member.locator("#modal-title")).to_contain_text(other)
    member.locator("#member-form [name=name]").fill("改过的名字")
    member.locator("#member-form button[type=submit]").click()
    expect(console.locator("#toast")).to_contain_text("Saved")
    expect(row).to_contain_text("改过的名字")
    member.locator("[data-member-tab=payments]").click()
    expect(member.locator("#member-tab")).to_contain_text("Where they come from")
    member.locator("[data-member-tab=profile]").click()
    # blacklisted, in the console's own dialog (a reason): under its state button, its email on the blacklist
    member.locator("[data-block-member]").click()
    answer(console, note="e2e")
    expect(console.locator("#toast")).to_contain_text("On the blacklist")
    console.locator("#modal-close").click()
    expect(member).to_be_hidden()
    console.locator("#member-states [data-chip=blocked]").click()
    expect(row).to_contain_text("blacklisted")
    expect(console.locator("#user-rows tr", has_text=vip)).to_have_count(0)
    listed = console.locator("#block-rows tr", has_text=other)
    expect(listed).to_be_visible()
    # deleted once its number is typed (a wrong one is refused in the dialog): gone from the
    # members, still on the blacklist
    row.locator("button[data-manage]").click()
    member.locator("[data-delete-member]").click()
    console.locator("#dialog [name=number]").fill("0")
    console.locator("#dialog-ok").click()
    expect(console.locator("#dialog-error")).to_contain_text("does not match")
    answer(console, number=other_id)
    expect(console.locator("#toast")).to_contain_text("Member deleted")
    expect(member).to_be_hidden()
    expect(row).to_have_count(0)
    expect(listed).to_be_visible()
    listed.locator("button[data-unblock]").click()
    answer(console)
    expect(console.locator("#toast")).to_contain_text("Taken off the blacklist")
    expect(listed).to_have_count(0)


def test_a_partner_added_by_hand_is_deleted_by_hand(console, target):
    name = "e2e-partner-%s" % target.run
    console.click("header nav button[data-tab=partners]")
    console.fill("#partner-form input[name=name]", name)
    console.select_option("#partner-form select[name=kind]", "team")
    console.click("#partner-form button[type=submit]")
    row = console.locator("#partner-rows tr", has_text=name)
    expect(row).to_be_visible()
    row.locator("button[data-delete-partner]").click()
    answer(console)
    expect(console.locator("#toast")).to_contain_text("Partner deleted")
    expect(row).to_have_count(0)
    # the header line leaves out the address the browser shows anyway
    expect(console.locator("#status")).not_to_contain_text(target.base_url.split("//")[1])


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
        expect(console.locator("#plans-save")).to_be_disabled()
        vip.locator("input[name=capacity]").fill("3")
        expect(console.locator("#plans-dirty")).to_contain_text("1 changed")
        console.locator("#plans-save").click()
        expect(console.locator("#toast")).to_contain_text("Plans saved")
        expect(console.locator("#plans-save")).to_be_disabled()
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
    # the demo's payments are of today (a payment is of the day it is recorded)
    assert len(revenue) >= 1
    with console.expect_download() as download:
        console.click("#report-csv")
    assert download.value.suggested_filename.startswith("收入汇总-")
    text = open(download.value.path(), encoding="utf-8-sig").read()
    head = next(csv.reader(io.StringIO(text)))
    assert head[:4] == ["月份", "收入", "付款笔数", "新会员"]
    assert any(cell.startswith("等级 ") for cell in head)
    assert "合计" in text


def test_the_revenue_share_split_and_its_read_only_link(console, target, browser):
    if target.remote:
        pytest.skip("a split stays for good: not on a real server")
    console.click("header nav button[data-tab=shares]")
    for n, (name, pct) in enumerate([("管理者", 55), ("甲", 20), ("乙", 25)]):
        if n:
            console.click("#share-add")
        row = console.locator("#share-rows .share-row").nth(n)
        row.locator("[name=holder]").fill(name)
        row.locator("[name=pct]").fill(str(pct))
    expect(console.locator("#share-save")).to_be_enabled()
    console.click("#share-save")
    answer(console)
    expect(console.locator("#toast")).to_contain_text("Split saved")
    expect(console.locator("#share-history")).to_contain_text("管理者 55%")
    console.fill("#viewer-form input[name=name]", "甲")
    console.click("#viewer-form button[type=submit]")
    link = console.locator("#dialog [name=link]").input_value()
    assert "/console/share#k=fk_s_" in link
    answer(console)
    viewer = browser.new_context(locale="zh-CN").new_page()
    viewer.goto(link)
    expect(viewer.locator("#share-report")).to_contain_text("分成基数")
    expect(viewer.locator("#share-history")).to_contain_text("管理者 55%")
    expect(console.locator("#viewer-rows")).to_contain_text("甲")
