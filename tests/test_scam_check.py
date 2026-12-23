"""scam_check: fixed rules, exact quotes, few false alarms. No network, no real data/.
Run: python jarvis_cli.py test tests/test_scam_check.py
"""
import ast
import io
import json
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import scam_check as sc  # noqa: E402


@pytest.fixture(autouse=True)
def denylist(tmp_path, monkeypatch):
    p = tmp_path / "scam_companies.json"
    monkeypatch.setattr(sc, "DENYLIST", p)
    return p


def rules(text, **kw):
    return {f["rule"] for f in sc.check(text, **kw)["flags"]}


CLEAN = [
    "Benefits: health insurance, 401k and direct deposit. We interview on site. Weekly pay.",
    "We provide direct deposit. Interviews are held by video.",
    "Experience with signal processing and cryptography. You will interview with the team lead.",
    "Interview topics: analysis via signal processing, CI pipeline design.",
    "A background check is required. We will send you a background check link after the interview.",
    "We never ask for gift cards or payment. We will never ask you to pay a training fee, buy gift cards, or send money.",
    "Acme will never, under any circumstances, ask candidates to buy gift cards.",
    "There is no application fee. We do not charge a training fee.",
    "We do not conduct interviews over WhatsApp or Telegram.",
    "If anyone asks you to buy gift cards, report it to us.",
    "Investigate phishing, wire fraud and gift card scams. Detect attackers who trick staff to purchase gift cards.",
    "Analyze emails that ask users to send money by wire transfer to the vendor.",
    "Process wire transfers and cashier's checks for customers. Issue cashier's checks.",
    "Help customers buy cryptocurrency. Our exchange lets people buy and sell bitcoin.",
    "Interviews take two rounds. After you accept an offer you will complete a W-4 and provide your social security number.",
    "Our interview has two steps. If hired, you must provide your SSN and bank account for direct deposit.",
    "Interview process: phone, then onsite. Verify customer bank account details and provide clients their account number.",
    "Applicants must have a valid driver's license.",
    "Immediate start. Weekly pay. No experience needed. $18 per hour.",
    "Purchase office supplies and order equipment for the lab. We will reimburse travel.",
    "We pay certification and training fees. The company will buy your laptop.",
    "We will never ask you to pay $50 for a background check. You do not need to pay $20 for training.",
    "We pay $500 for your training. Acme will pay $75 for the background check and $1,000 for equipment.",
    "Pay: $25 per hour. We pay $30 an hour for training shifts. You will be paid $200 for the onboarding day.",
    "Duties: process refunds, send invoices over $500 for equipment orders, and pay vendors.",
    "Drivers pay $5 for parking on site.",
    "Contact customers via WhatsApp and email.",
    "Apply at https://boards.greenhouse.io/acme/jobs/1 or https://careers.acme.com/jobs?id=2",
]


@pytest.mark.parametrize("text", CLEAN)
def test_ordinary_text_has_no_flags(text):
    res = sc.check(text, company="Acme", sender="jo@acme.com")
    assert res["flags"] == []
    assert (res["risk_score"], res["band"]) == (0, "low")


SCAMS = [
    ("gift_cards", "Please buy two gift cards and keep the receipt."),
    ("gift_cards", "Do not worry, buy gift cards today."),
    ("gift_cards", "We do not require an interview, buy gift cards first."),
    ("gift_cards", "Our client needs you to purchase Apple gift cards."),
    ("check_deposit", "We will mail you a cashier's check for your home office."),
    ("check_deposit", "Deposit the check with your phone."),
    ("check_deposit", "Use mobile deposit and send me the receipt."),
    ("send_money", "Keep $300 and send the remaining funds by Zelle."),
    ("use_your_account", "You will receive payments into your personal bank account."),
    ("crypto_payment", "Convert it at a Bitcoin ATM, then send the bitcoin to our wallet."),
    ("upfront_fee", "You must pay a refundable training fee."),
    ("upfront_fee", "A registration fee of $45 applies."),
    ("upfront_fee", "Please send $50 for the background check."),  # these three scored 0 until 2026-12-22
    ("upfront_fee", "You must pay $50 for the background check before starting."),
    ("upfront_fee", "Send $50 via Zelle to begin."),
    ("upfront_fee", "To secure your slot you will need to pay us $1,250.00 through Cash App."),
    ("upfront_fee", "Pay a $30 deposit for your laptop."),
    ("upfront_fee", "Congratulations! Send $50 for the background check."),
    ("upfront_fee", "<b>Congratulations!</b>Send $50 for the background check."),  # no space left once the tags are gone
    ("buy_equipment", "You need to buy equipment from our approved vendor."),
    ("sensitive_info", "Send your SSN before the interview."),
    ("sensitive_info", "You have been selected. Provide your bank account and routing number."),
    ("sensitive_info", "To schedule the interview, text a photo of your driver's license."),
    ("sensitive_info", "Complete the W-4 and direct deposit form prior to your interview."),
    ("chat_app_interview", "The interview will be held on Telegram."),
    ("chat_app_interview", "Download Signal for your interview."),
    ("chat_app_interview", "Your interview is over Google Chat."),
    ("chat_app_contact", "Message our hiring manager on WhatsApp."),
    ("no_interview", "No interview required."),
    ("too_good", "Weekly pay! Earn up to $3,000 with simple tasks."),
    ("urgency", "Offer expires in 2 hours."),
]


@pytest.mark.parametrize("rule,text", SCAMS)
def test_scam_phrases(rule, text):
    res = sc.check("Hello,\n\n" + text)
    f = next(f for f in res["flags"] if f["rule"] == rule)
    assert (f["line_no"], f["quote"]) == (3, text)
    assert res["band"] != "low"


def test_fee_in_a_sentence_on_the_next_line():
    text = "You passed the screen.\nSend $75 via Zelle for onboarding."
    assert [f["quote"] for f in sc.check(text)["flags"] if f["rule"] == "upfront_fee"] == [text]


def test_full_check_scam_is_high_with_every_field():
    res = sc.check("Hi,\nWe will send you a check to cover equipment.\nBuy it from our approved vendor: a laptop.\n"
                   "Interview on Telegram only.", sender="acme.hr@gmail.com", company="Acme")
    assert res["band"] == "high" and res["risk_score"] == 100
    assert all(set(f) == {"rule", "severity", "line_no", "quote", "why"} for f in res["flags"])


@pytest.mark.parametrize("bad", ["g\u200bift c\u00adards", "\uff47\uff49\uff46\uff54 cards", "g\u0456ft cards", "gift\u00a0\u00a0cards",
                                 "g\u0131ft&nbsp;cards", "gi<b></b>ft cards", "g\u0301ift cards", "\u202egift cards"])
def test_hidden_characters_do_not_hide_a_phrase(bad):
    line = f"Buy {bad} now"
    f = sc.check("Hello\n" + line)["flags"][0]
    assert (f["rule"], f["line_no"], f["quote"]) == ("gift_cards", 2, line)


@pytest.mark.parametrize("text,quote", [
    ("Hi\nplease purchase some gift\ncards for us", "please purchase some gift\ncards for us"),
    ("Hi\r\nplease purchase some gift\r\ncards for us", "please purchase some gift\ncards for us"),
    ("> Hi\n> purchase some gift\n> cards", "> purchase some gift\n> cards"),
    ("Hi\npurchase some gift\n\ncards", "purchase some gift\n\ncards"),
])
def test_wrapped_phrase_reports_first_line_and_both_lines(text, quote):
    f = sc.check(text)["flags"][0]
    assert (f["line_no"], f["quote"]) == (2, quote)


def test_list_items_are_not_joined():
    assert rules("- We purchase\n- Gift cards as a yearly perk") == set()


def test_long_line_quote_is_a_short_exact_part():
    text = "word " * 5000 + "buy gift cards " + "word " * 5000
    f = sc.check(text)["flags"][0]
    assert f["quote"] in text and "buy gift cards" in f["quote"] and len(f["quote"]) <= sc.MAX_QUOTE


@pytest.mark.parametrize("unit", ["a", "buy ", "send your ", "never ask ", "<", "a.", "a-", "(", "http://", "x@", "deposit the ", "&", "no ",
                                  "buy gift cards ", "we never ask for gift cards ", "\n", "- a\n", "http://a.b/ "])
def test_long_hostile_input_stays_fast(unit):
    start = time.perf_counter()
    sc.check(unit * (200_000 // len(unit)), company="Acme Robotics")
    assert time.perf_counter() - start < 15


def test_size_cap_is_reported():
    res = sc.check("a " * sc.MAX_BYTES)
    assert "Only the first" in res["notes"][0]


def test_other_interview_channels_lower_the_severity():
    one = sc.check("Interview on WhatsApp.")["flags"][0]
    two = sc.check("Interview by phone or on WhatsApp.")["flags"][0]
    assert (one["severity"], two["severity"]) == ("high", "medium")


# senders and links

def test_freemail_sender():
    f = sc.check("We are hiring.", sender="Acme HR <acme.hr@gmail.com>")["flags"][0]
    assert (f["rule"], f["line_no"]) == ("freemail_sender", None)
    f = sc.check("From: Acme HR <acme@outlook.com>\nWe have a job for you.")["flags"][0]
    assert (f["rule"], f["line_no"]) == ("freemail_sender", 1)
    assert rules("Lunch on Sunday?", sender="mom@gmail.com") == set()


def test_own_address_in_headers_is_not_a_contact():
    assert rules("From: hr@acme.com\nTo: me@gmail.com\nThanks for applying.", company="Acme") == set()
    assert rules("Send your resume to acme.hr@gmail.com") == {"freemail_contact"}


@pytest.mark.parametrize("host,severity", [
    ("acme.com.evil.io", "high"), ("linkedin.com.evil.io", "high"), ("acrne-careers.com", "high"), ("acrne.com", "high"),
    ("acme-careers.com", "medium"), ("acmejobs.net", "medium"), ("acme.evil.io", "low")])
def test_lookalike_hosts(host, severity):
    for text, kw in ((f"See https://{host}/x", {}), (f"See {host} for more", {}), ("Hello", {"sender": f"hr@{host}"})):
        f = next(f for f in sc.check(text, company="Acme, Inc.", **kw)["flags"] if f["rule"] == "lookalike_domain")
        assert f["severity"] == severity


@pytest.mark.parametrize("company,host", [("Initech Systems", "initceh.com"), ("Microsoft", "rnicrosoft.com"), ("Microsoft", "microsft.com"),
                                          ("PayPal", "paypa1.com"), ("Acme Robotics", "acmerobotlcs.com")])
def test_misspelled_names(company, host):
    assert "lookalike_domain" in rules(f"https://{host}/", company=company)


@pytest.mark.parametrize("host", ["acme.com", "careers.acme.com", "www.acme.co.uk", "acme.io", "acmerobotics.com", "acme-robotics.com",
                                  "acme.greenhouse.io", "jobs.lever.co", "jobs.ashbyhq.com", "acme.wd5.myworkdayjobs.com", "ar.com",
                                  "unrelated.org"])
def test_real_hosts_are_not_flagged(host):
    assert rules(f"Apply: https://{host}/acme", company="Acme Robotics LLC") == set()


def test_company_can_be_a_domain():
    assert rules("https://jobs.acme.com/", company="acme.com") == set()
    assert "lookalike_domain" in rules("https://acrne.com/", company="acme.com")


def test_other_link_tricks():
    assert "punycode" in rules("https://xn--pple-43d.com/")
    assert {"punycode", "lookalike_domain"} <= rules("https://xn--pple-43d.com/", company="Apple")
    assert "hidden_link_owner" in rules("https://acme.com@evil.io/")
    assert "ip_link" in rules("http://10.0.0.1/form")
    assert rules("Click to verify: http://forms.example.org/a") == {"insecure_link"}
    assert rules("http://other.org/", company="Acme") == {"insecure_link"}
    assert rules("http://www.acme.com/", company="Acme") == set()
    assert rules("http://[bad/ https://ok.org/") == set()


def test_unrelated_sender_is_a_note_not_a_flag():
    res = sc.check("Hello", sender="jo@bigstaffing.com", company="Acme")
    assert res["flags"] == [] and any("staffing" in n for n in res["notes"])


# denylist

def test_denylist_shapes(denylist):
    items = ["Fake Co", {"name": "Bad Jobs LLC", "domains": ["https://www.bad-jobs.example/x"], "reason": "fake checks", "source": "a list"},
             {"company_name": "Other", "email": "HR@gmail.com"}, {"website": "gmail.com"}, 7, None]
    for data in (items, {"companies": items}):
        denylist.write_text(json.dumps(data), encoding="utf-8")
        assert rules("hello", company="Fake Company") == {"denylist"}
        res = sc.check("one\nsee https://apply.bad-jobs.example/")
        assert [(f["rule"], f["line_no"]) for f in res["flags"]] == [("denylist", 2)]
        assert "fake checks" in res["flags"][0]["why"] and "a list" in res["flags"][0]["why"]
        assert "denylist" in rules("hello", sender="hr@gmail.com")
        assert "denylist" not in rules("hello", sender="someone@gmail.com")
        assert "checked 3" in res["denylist"]


@pytest.mark.parametrize("raw", ["", "{", "3", '{"a": 1}', "[" * 100_000, "\x00"],
                         ids=["empty", "cut", "number", "wrong_object", "deep", "nul"])
def test_broken_denylist_is_reported_not_fatal(denylist, raw):
    denylist.write_text(raw, encoding="utf-8")
    assert "not used" in sc.check("hello")["denylist"]


def test_missing_denylist():
    assert "not set up" in sc.check("hello")["denylist"]


# command line

def test_cli_json_and_text(capsys):
    assert sc.main(["--text", "Buy gift cards", "--json"]) == 0
    res = json.loads(capsys.readouterr().out)
    assert res["band"] == "high" and res["flags"][0]["quote"] == "Buy gift cards"
    assert sc.main(["--text", "Hello there"]) == 0
    out = capsys.readouterr().out
    assert "LOW" in out and "No rule matched" in out and "safe" not in out.lower() and "legit" not in out.lower()


def test_cli_strips_terminal_codes(capsys):
    assert sc.main(["--text", "Buy \x1b[31mgift cards\x07 \u202e\x9b2J"]) == 0
    out = capsys.readouterr().out
    assert not any(c in out for c in "\x1b\x07\x9b\u202e")


def test_cli_file_and_stdin(tmp_path, capsys, monkeypatch):
    p = tmp_path / "m.txt"
    for raw in (b"\xff\xfe" + "buy gift cards".encode("utf-16-le"), b"\xef\xbb\xbfbuy gift cards \xff"):
        p.write_bytes(raw)
        assert sc.main(["--file", str(p)]) == 0
        assert "gift_cards" in capsys.readouterr().out
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"buy gift cards")))
    assert sc.main(["--stdin"]) == 0
    assert "gift_cards" in capsys.readouterr().out


def test_cli_usage_errors(tmp_path, capsys):
    for argv in ([], ["--text", "a", "--stdin"], ["--nope"]):
        with pytest.raises(SystemExit) as e:
            sc.main(argv)
        assert e.value.code == 2
    assert sc.main(["--file", str(tmp_path / "none.txt")]) == 2
    assert sc.main(["--file", str(tmp_path)]) == 2
    assert sc.main(["--text", "  "]) == 2
    assert capsys.readouterr().err


@pytest.mark.parametrize("name", ["scam_check.py", "sponsor_check.py"])
def test_no_network_imports(name):
    allowed = {"argparse", "bisect", "csv", "difflib", "html", "json", "pathlib", "re", "sys", "unicodedata", "urllib.parse", "jobkey", "rapidfuzz"}
    found = set()
    for node in ast.walk(ast.parse((ROOT / "scripts" / name).read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            found.add(node.module)
    assert found <= allowed
