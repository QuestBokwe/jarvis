#!/usr/bin/env python3
"""Scam and phishing signs in a recruiter message or job post. Fixed rules, offline, quotes the line behind each flag.

  python scripts/scam_check.py --file data/notes/vetting.txt --sender hr@acme.com --company "Acme Robotics"
  python scripts/scam_check.py --text "message"      (starts with a dash? write --text="-message")
  python scripts/scam_check.py --stdin               read the message from standard input
  add --json for {risk_score, band, flags: [{rule, severity, line_no, quote, why}], denylist, notes}

This is advice, not a verdict. "low" means no rule matched, which proves nothing: check the company yourself.
"medium" is any flag, "high" is a score of 50 or more. Each rule counts once: high 50, medium 25, low 10.
line_no is null when the evidence is --sender or --company, not a line. A phrase wrapped over two lines is
reported at its first line and quotes both. Exit 0 when the check ran, 2 for a usage error (nothing to read).

Links and senders: there is no public suffix list here, so the owner of a host is taken as the name before the
last dot (or before endings such as co.uk). That is an approximation: on shared hosting such as github.io the
"owner" is the host. A name that merely differs from the company is a note, not a flag (staffing agencies do it).

Optional denylist, your own file: data/scam_companies.json. A list, or {"companies": [list]}, where each item is a
company name or an object. Only one of name, domains or emails is needed:
  {"name": "Fake Co", "domains": ["fake-co.example"], "emails": ["hr@x.example"], "reason": "why", "source": "where"}
Also read: company or company_name for name, domain or website for domains, email for emails. Names are compared with
--company, domains and emails with the sender and the message. To use a public list (for example
OfficialRRA/job-scam-companies, data CC BY 4.0, keep its credit in "source"), export it to this shape. None is bundled.
The message is untrusted data: it is only matched and quoted, never followed, and no link is opened.
"""
import argparse
import html
import json
import re
import sys
import unicodedata
from bisect import bisect_right
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from jobkey import AGGREGATORS, EMPLOYER_ATS, norm_company  # noqa: E402

DENYLIST = ROOT / "data" / "scam_companies.json"
MAX_BYTES = 500_000
MAX_LIST_BYTES = 20_000_000
MAX_QUOTE = 300
PER_RULE = 5  # lines quoted per rule
POINTS = {"high": 50, "medium": 25, "low": 10}

FREEMAIL = {"gmail.com", "googlemail.com", "yahoo.com", "ymail.com", "outlook.com", "hotmail.com", "live.com", "msn.com",
            "aol.com", "icloud.com", "me.com", "proton.me", "protonmail.com", "gmx.com", "mail.com", "zoho.com", "yandex.com"}
KNOWN = set(AGGREGATORS) | set(EMPLOYER_ATS) | {
    "myworkdaysite.com", "workday.com", "recruitee.com", "rippling.com", "pinpointhq.com", "breezy.hr", "teamtailor.com",
    "paylocity.com", "paycomonline.net", "ultipro.com", "ukg.com", "adp.com", "jazzhr.com", "applytojob.com", "avature.net",
    "eightfold.ai", "phenompeople.com", "brassring.com", "governmentjobs.com", "gem.com", "calendly.com", "hirevue.com",
    "google.com", "microsoft.com", "zoom.us", "github.com", "youtube.com", "facebook.com", "instagram.com", "x.com",
    "twitter.com", "eeoc.gov", "dol.gov", "e-verify.gov"}
SECOND_LEVEL = {"co", "com", "org", "net", "gov", "ac", "edu"}  # co.uk, com.au
HIRING_WORDS = ("careers", "career", "jobs", "job", "hr", "hiring", "recruiting", "recruitment", "recruiter", "recruit",
                "talent", "apply", "onboarding", "offers", "offer", "interview", "employment")
GENERIC = {"american", "national", "general", "united", "global", "first", "north", "south", "west", "east", "advanced",
           "central", "data", "health", "home", "digital", "tech", "city", "state", "university", "bank"}

# Letters from other alphabets that look like Latin ones, so a swapped letter cannot hide a phrase.
LOOKS_LIKE = str.maketrans("\u0430\u0435\u043e\u0440\u0441\u0443\u0445\u0456\u0458\u0455\u0501\u04bb\u043a\u043c\u0442"
                           "\u03bf\u03b1\u03b5\u03b9\u03c1\u03bd\u0131", "aeopcyxijsdhkmtoaeipvi")
MARKS = str.maketrans({"\u2018": "'", "\u2019": "'", "\u02bc": "'", "\u201c": '"', "\u201d": '"', "\u2010": "-",
                       "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2014": "-", "\u2212": "-"})
TOKEN = re.compile(r"<[^<>\n]{1,300}>|&#?\w{1,10};|.", re.S)
BLOCK_TAG = re.compile(r"</?(?:br|p|div|td|tr|li|h\d)\b", re.I)
BULLET = re.compile(r"(?:[-*\u2022\u25cf\u25aa]|\d{1,2}[.)])\s")
URL = re.compile(r"\bhttps?://[^\s<>\"'\\)\]]{1,2000}", re.I)
DOMAIN = r"(?:[\w-]{1,63}\.){1,8}[^\W\d_][\w-]{1,23}(?![\w@-])"
HOST = re.compile(r"(?<![\w.-])" + DOMAIN)
EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]{1,64}@" + DOMAIN)

APP = r"(?:telegram|whats ?app|google (?:chat|hangouts?)|hangouts|wechat|signal(?! (?:process|integrity|path|analy|chain|" \
      r"detect|strength|intel|corps|gen|flow|theory|quality|level|condition|timing)))\b"
PRE_HIRE = r"\binterview|\bpre-?(?:hire|employment)|shortlist|\byou (?:have been|are|were) (?:selected|chosen)|" \
           r"\byour (?:application|resume)|\bto (?:proceed|apply)\b|\bnext step|\bapplication\b|\bhiring manager|\bapplicants?\b|" \
           r"\bbefore (?:\w+ ){0,3}offer"
SEND = r"\b(?:send|provide|submit|share|give|text|e-?mail|reply with|forward|upload|need|confirm|verify|enter|fill (?:out|in)|complete)\b"

# "Send $50 for the background check": the reader is told to pay an amount for part of being hired, or over a payment app
# (2026-12-22: scored 0). "Acme will pay $75 for training" and "pay $25 per hour" are not that.
PAY_AMOUNT = r"(?:(?:^|[.!?\n])\s*|, |\b(?:please|kindly|simply|just|you|you'll|you will|you to|must|should|need to|have to|required to|then|first) )" \
             r"(?:send|pay|wire|transfer|remit|submit) (?:(?:me|us|a|an|the|of|only|just|your|refundable|initial|small) ){0,4}" \
             r"\$ ?\d[\d,.]{0,12}(?:(?! per\b| an? (?:hour|day|week)|/ ?h).){0,40}?" \
             r"(?: (?:for|towards?|to cover) (?:(?:the|a|an|your|our) )?(?:\w{1,20} ){0,2}?(?:background|training|equipment|registration|" \
             r"application|onboarding|processing|screening|drug (?:test|screen)|credit check|certification|starter kit|laptop|computer|" \
             r"software|uniform|paperwork|visa)\b|" \
             r" (?:via|through|by|using|on|with) (?:zelle|cash ?app|venmo|paypal|western union|moneygram|apple pay|google pay|wire|bitcoin|crypto)\b)"

# rule, severity, pattern, also needed in the same sentence, also needed nearby, reason
RULES = [(r, s, re.compile(p), n and re.compile(n), c and re.compile(c), w) for r, s, p, n, c, w in [
    ("gift_cards", "high",
     r"\b(?:buy|purchase|pick up|pay)\b.{0,50}\bgift ?cards?\b|\b(?:send|text|e-?mail|scratch)\b.{0,40}\b(?:codes?|photos?|"
     r"pictures?|numbers?)\b.{0,40}\bgift ?cards?\b|\bgift ?cards?\b.{0,40}\b(?:send|text|e-?mail) (?:me|us)\b", None, None,
     "Employers do not ask applicants to buy gift cards. The money cannot be recovered."),
    ("check_deposit", "high",
     r"\bdeposit(?:ing)? (?:the|this|that|our|your|a|an)\b.{0,40}\bchecks?\b|"
     r"\b(?:send|mail|issue|e-?mail|overnight)(?:ing)? you\b.{0,40}(?<!background )(?<!reference )(?<!credit )\bchecks?\b(?! ?-?(?:in|list))|"
     r"\byou(?:'ll| will| would)? (?:receive|get|be (?:sent|mailed|issued))\b.{0,40}\b(?:cashier'?s|certified|company|payroll|paper|"
     r"e-?) ?checks?\b|\bchecks? (?:to|that will|which will) (?:cover|purchase|buy|fund|pay for)\b|"
     r"\b(?:via|using|through|by|with|make|do|use) (?:a |your )?mobile deposit\b", None, None,
     "Fake check pattern: the check bounces later and the bank takes the money back from you."),
    ("send_money", "high",
     r"\b(?:send|pay|wire|transfer|forward|return|refund|remit|make)\b.{0,60}\b(?:wire transfer|bank transfer|zelle|cash ?app|venmo|"
     r"western union|moneygram|funds|money|balance|remaining|excess|difference)\b",
     r"\b(?:fees?|remaining|excess|left ?over|difference|rest of|refundable|back to|to (?:me|us|our vendor|the vendor))\b", None,
     "Asks you to send or pass on money. An employer pays you, not the other way around."),
    ("use_your_account", "high",
     r"\b(?:receive|accept|process|deposit)\b.{0,40}\b(?:funds|payments?|money|transfers?)\b.{0,40}\byour (?:own |personal )?(?:bank )?account\b",
     None, None, "Moving other people's money through your account is money mule work, which is a crime."),
    ("crypto_payment", "high",
     r"\b(?:buy|purchase|send|deposit|pay|transfer|convert)\b(?!,? (?:and |or )?(?:sell|trade)).{0,50}\b(?:bitcoins?|btc|usdt|ethereum|"
     r"crypto(?:currency)?)\b", None, None, "Asks for a payment or purchase in cryptocurrency, which cannot be reversed."),
    ("upfront_fee", "high",
     r"\b(?:pay|paying|send|submit|remit|requires?|required|charge|upfront|refundable)\b.{0,50}\b(?:training|registration|application|"
     r"processing|onboarding|background check|equipment|enrollment|admin(?:istrative|istration)?|starter kit) (?:fees?|deposit|costs?)\b|"
     r"\b(?:training|registration|application|processing|onboarding|background check|equipment|enrollment|starter kit) (?:fee|deposit)s? "
     r"(?:of \$|is \$|(?:is |are )?(?:required|refundable|due|must|will be (?:refunded|reimbursed)))|" + PAY_AMOUNT, None, None,
     "Asks you to pay to get the job. Real employers do not charge applicants."),
    ("buy_equipment", "high",
     r"\b(?:buy|purchase|order|pay for)\b.{0,50}\b(?:equipment|laptop|computer|macbook|software|home office|office supplies|workstation)\b",
     r"\byour (?:own )?(?:home |work |office )*(?:equipment|laptop|computer|macbook|software|workstation)|\b(?:approved|certified|our) "
     r"vendor|\breimburse|\b(?:must|need to|required to|have to)\b|\bbefore (?:you |your )?(?:start|training|first)|\bwith the (?:check|funds)",
     None, "Asks you to buy your own work equipment, often the second half of a fake check scam."),
    ("sensitive_info", "high",
     SEND + r".{0,70}(?:\bssn\b|\bsocial security\b|\bbank (?:account|details|info\w*|login)|\baccount number|\brouting number|\bw-?4\b|"
     r"\bdirect deposit (?:form|info\w*|details)|\byour direct deposit\b)|"
     r"\b(?:photos?|pictures?|cop(?:y|ies)|scans?|images?|front and back|send|upload|text|e-?mail)\b.{0,40}\bdriver'?s? licen[sc]e",
     None, PRE_HIRE, "Asks for identity or bank details before an offer. Real employers collect these after you accept."),
    ("chat_app_interview", "high",
     r"\b(?:via|on|over|through|using|by|download|install|add|to) (?:the |your )?" + APP + r"|\b" + APP + r" (?:text |chat |video )?interview",
     r"\binterview|\bdownload\b|\binstall\b", None,
     "Interview on a chat app. Real interviews use a call, video or a meeting with a named person."),
    ("chat_app_contact", "medium",
     r"\b(?:via|on|over|through|using|by|to) (?:the |your |my |our )?" + APP + r"|\b" + APP + r"(?: id| username| handle| number)?:? ?[@+]|"
     r"\b(?:t|wa)\.me/",
     r"\b(?:contact|message|text|add|reach|write|dm|chat with) (?:out |to )?(?:me|us|him|her|them|the|our|mr|ms|mrs|hr|hiring)\b|"
     r"\bhiring manager|\brecruiter|[@+]|\.me/", None,
     "Moves the conversation to a private chat app, away from any company system."),
    ("text_only_interview", "medium",
     r"\b(?:text|chat|e-?mail|messag\w{1,6})[- ](?:based |only )?(?:job )?interview|\binterview\b.{0,40}\b(?:via|by|over|through) (?:text|chat|"
     r"e-?mail|instant messag\w{1,4})\b", None, None, "An interview by text only, so you never see or hear who is hiring."),
    ("no_interview", "medium",
     r"\bno (?:job )?interviews?\b(?! (?:feedback|prep|slots?|questions?|travel|expenses?|notes?|dates?|experience))|"
     r"\bwithout (?:an |any )?interviews?\b", None, None, "Offers a job with no interview."),
    ("too_good", "medium",
     r"\b(?:easy money|easy (?:work|job|tasks?)|simple tasks?|guaranteed (?:income|pay|earnings)|unlimited (?:income|earnings?)|"
     r"earn (?:up to |over )?\$ ?\d|financial freedom)", None,
     r"\b(?:weekly pay|paid weekly|daily pay|paid daily|immediate start|start (?:immediately|today)|no (?:experience|skills?)|per (?:day|week)|"
     r"weekly|a (?:day|week))\b", "Big money claims with little asked in return."),
    ("urgency", "low",
     r"\boffer expires? (?:in|within|today|tonight)\b|\b(?:slot|spot|position) will be (?:given|forfeited)|\blimited (?:slots|spots) "
     r"(?:left|available|remaining)|\bact (?:now|fast)\b", None, None, "Pressure to decide before you can check."),
]]
UNGUARDED = {"no_interview", "too_good", "urgency"}

NOT = r"(?:\b(?:never|not|cannot)|n't)(?:,? under any circumstances,?)? (?!worry|delay|hesitate|wait|tell|miss|forget)"
NOT_THIS = re.compile(NOT + r"(?:\w+ ){0,2}$")
NOT_ASK = re.compile(NOT + r"(?:\w+ ){0,2}?(?:ask|request|requir|charg|collect|demand|solicit|accept|want|expect|conduct|hold|do|use|interview|"
                     r"contact|communicat|reach)\w{0,4}\b")
NEW_CLAIM = re.compile(r"\b(?:but|just|only|however|instead|simply|please|then|must|until|unless|so|is|are|will|download)\b|"
                       r"\byou(?:'ll| need| have)\b|\band (?:ask|need|require)|\b(?:message|text|contact|add) (?:me|us|him|her|the)\b")
NONE_OF = re.compile(r"\b(?:no|without|zero) (?:(?!experience|interview|problem|worries)\w+ )?$")
WARNING = re.compile(r"\b(?:if (?:anyone|someone|a recruiter|you are (?:ever )?asked)|beware|be wary|report (?:any|anyone))\b")
WE_PAY = re.compile(r"\b(?:we|company|employer|firm)(?:'ll| will| also| fully| may){0,3} $")
DUTY = re.compile(r"\b(?:(?:investigat|detect|analy[sz]|triag|prevent|identif|educat|monitor|mitigat|respond|assist|allow|enabl|trick|convinc|"
                  r"reconcil)\w{0,6}|lets?|help(?:s|ing)? (?!us|me)|support(?:s|ing)? (?:customers|clients|users|members)|"
                  r"process(?:ing)? (?:payroll|payments|wires?|vendor))\b")
OTHERS = re.compile(r"\b(?:customer|client|patient|member|user|employee|vendor|student)s?\b")
AFTER_OFFER = re.compile(r"\b(?:after|upon|once|following|if|when)\b.{0,40}\b(?:offer|hired?|accept\w{0,5}|start|onboard\w{0,3}|employment)\b|"
                         r"\bfirst day\b|\bnew hires?\b|\bpost-offer\b")
BEFORE_OFFER = re.compile(r"\b(?:before|prior to|ahead of)\b.{0,25}\b(?:interview|offer|hir)|\bto (?:schedule|proceed|qualify|be considered)\b|"
                          r"\bpre-?hire")
REAL_CALL = re.compile(r"(?<!no )(?<!not )\b(?:phone|zoom|video call|google meet|teams|in[- ]person|on-?site)\b")
HIRING = re.compile(r"\b(?:hiring|recruit\w{0,6}|hr|human resources|talent|position|job|interview|role|vacancy|our company|on behalf)\b")
REACH = re.compile(r"\b(?:contact|send|reply|reach|apply|submit|hr|recruit\w{0,6}|hiring)\b|\be-?mail (?:me|us|your|the|him|her|to)\b")
ACT = re.compile(r"\b(?:apply|click|verify|log ?in|sign in|form|upload|portal|register|confirm|fill)\b")


def _fold_char(ch, _seen={}):
    """One character as matching sees it: NFKC, lower case, no accents, no invisible format characters."""
    if ch not in _seen:
        s = unicodedata.normalize("NFD", unicodedata.normalize("NFKC", ch).translate(MARKS).lower()).translate(LOOKS_LIKE)
        _seen[ch] = "".join(" " if c.isspace() or unicodedata.category(c) == "Cc" else c for c in s
                            if unicodedata.category(c) not in ("Cf", "Mn", "Me"))
    return _seen[ch]


def fold(s):
    return "".join(map(_fold_char, s))


def plain(s):
    """For the terminal: no control characters, escape codes or direction overrides."""
    s = "".join(" " if c in "\n\t" else c for c in s if c in "\n\t" or unicodedata.category(c) not in ("Cc", "Cf", "Cs", "Zl", "Zp"))
    return " ".join(s.split())


class Message:
    """The text, plus one folded string where wrapped lines are joined and every character knows where it came from.
    A newline in the folded string is a real break: a list item, or a blank line unless the sentence clearly goes on."""

    def __init__(self, text):
        self.text = re.sub(r"\r\n?", "\n", text)
        self.lines = self.text.split("\n")
        self.starts, at = [], 0
        for line in self.lines:
            self.starts.append(at)
            at += len(line) + 1
        buf, where, blank = [], [], False

        def put(s, i):
            for c in s:
                if c != " " or (buf and buf[-1] not in " \n"):
                    buf.append(c)
                    where.append(i)
        for line, start in zip(self.lines, self.starts):
            skip = len(line) - len(line.lstrip(" \t>|"))
            if not line[skip:].strip():
                blank = True
                continue
            ended = len(buf) > 1 and buf[-2] in ".!?:;"
            if buf and (BULLET.match(line, skip) or (blank and (ended or not line[skip].islower()))):
                buf.append("\n")
                where.append(start)
            blank = False
            for m in TOKEN.finditer(line, skip):
                t = m[0]
                if len(t) == 1:
                    put(_fold_char(t), start + m.start())
                elif t[0] == "&":
                    put(fold(html.unescape(t)), start + m.start())
                elif BLOCK_TAG.match(t):
                    put(" ", start + m.start())
            put(" ", start + len(line))
        self.folded, self.where = "".join(buf), where

    def sentences(self):
        at = 0
        for m in re.finditer(r"\n|[.!?;](?=\s)", self.folded):
            yield at, self.folded[at:m.start()]
            at = m.end()
        yield at, self.folded[at:]

    def quote(self, first, last):
        """-> (line number, exact text). Whole lines when short, else the part around the match."""
        a, b = bisect_right(self.starts, first) - 1, bisect_right(self.starts, last) - 1
        lo, hi = self.starts[a], self.starts[b] + len(self.lines[b])
        if hi - lo > MAX_QUOTE:
            lo = max(lo, first - 60)
            hi = min(hi, lo + MAX_QUOTE)
        return a + 1, self.text[lo:hi].strip()


def _excused(s, a, b):
    """True when the sentence says the opposite (we never ask for...), warns about it, or lists it as a job duty."""
    pre = s[max(0, a - 160):a]
    if NOT_THIS.search(pre) or NONE_OF.search(pre) or WARNING.search(pre):
        return True
    if WE_PAY.search(pre) and re.match(r"pay|buy|purchase|order", s[a:a + 10]):
        return True  # the employer pays. "We will mail you a check" is not that
    asks = list(NOT_ASK.finditer(pre))
    if asks:
        rest = pre[asks[-1].end():]
        # "we do not require an interview, buy ..." is a new instruction; "never ask you to pay, buy ..." is a list
        if not NEW_CLAIM.search(rest) and not (rest.rstrip().endswith(",") and " to " not in rest):
            return True
    duty = list(DUTY.finditer(pre))
    return bool(duty) and not re.search(r",|\byou", pre[duty[-1].end():])


def phrase_flags(msg):
    out = []
    counts, seen = {}, set()
    for at, s in msg.sentences():
        for rule, sev, pat, need, near, why in RULES:
            if counts.get(rule, 0) >= PER_RULE:
                continue
            for m in pat.finditer(s):
                a, b = m.span()
                around = s[max(0, a - 200):b + 200]
                if need and not need.search(around):
                    continue
                if near and not near.search(msg.folded[max(0, at + a - 400):at + b + 400]):
                    continue
                if rule not in UNGUARDED and _excused(s, a, b):
                    continue
                if rule == "sensitive_info" and (OTHERS.search(m[0]) or (AFTER_OFFER.search(around) and not BEFORE_OFFER.search(around))):
                    continue
                level = "medium" if rule == "chat_app_interview" and REAL_CALL.search(around) else sev
                line_no, quote = msg.quote(msg.where[at + a], msg.where[at + b - 1])
                if (rule, line_no) in seen:
                    continue
                seen.add((rule, line_no))
                out.append(dict(rule=rule, severity=level, line_no=line_no, quote=quote, why=why))
                counts[rule] = counts.get(rule, 0) + 1
                if counts[rule] >= PER_RULE:
                    break
    if any(f["rule"] == "chat_app_interview" for f in out):  # one app, one flag
        lines = {f["line_no"] for f in out if f["rule"] == "chat_app_interview"}
        out = [f for f in out if f["rule"] != "chat_app_contact" or f["line_no"] not in lines]
    return out


def under(host, domains):
    parts = host.split(".")
    return any(".".join(parts[i:]) in domains for i in range(len(parts)))


def owner(host):
    """-> (labels before the owner name, owner name, whole owner domain). See the note on public suffixes above."""
    parts = host.split(".")
    n = 3 if len(parts) > 2 and len(parts[-1]) == 2 and parts[-2] in SECOND_LEVEL else 2
    return parts[:-n], parts[-n] if len(parts) >= n else parts[0], ".".join(parts[-n:])


def readable(host):
    """xn-- names as the letters a person would see."""
    out = []
    for p in host.split("."):
        try:
            out.append(p.encode("ascii").decode("idna") if p.startswith("xn--") else p)
        except UnicodeError:
            out.append(p)
    return ".".join(out)


def shape(s):
    """Names that look the same get the same shape: acrne and acme, paypa1 and paypal."""
    return s.replace("rn", "m").replace("vv", "w").translate(str.maketrans("01i345", "olleas"))


def one_edit(a, b):
    """One letter added, dropped, changed, or two neighbours swapped."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]:
        i += 1
    return a[i + 1:] == b[i:] or a[i:] == b[i + 1:] or a[i + 1:] == b[i + 1:] or \
        (a[i:i + 2] == b[i:i + 2][::-1] and a[i + 2:] == b[i + 2:])


class Company:
    """Names a company's own domain could have. A domain works too: --company acme.com."""

    def __init__(self, name):
        name = fold((name or "")[:200]).strip()
        if re.fullmatch(r"[\w-]+(?:\.[\w-]+)+", name):
            name = owner(name)[1].replace("-", " ")
        words = norm_company(name).split()
        self.full = "".join(words)
        self.keys = [self.full] if len(self.full) >= 3 else []
        if len(words) > 1 and len(words[0]) >= 4 and words[0] not in GENERIC:
            self.keys.append(words[0])
        every = re.findall(r"[a-z0-9]+", name)
        self.own = {self.full, "".join(every), words[0] if words else "", "".join(w[0] for w in every) if len(every) > 1 else ""} - {""}

    def owns(self, host):
        name = owner(host)[1].replace("-", "")
        return name in self.own or (len(name) >= 4 and self.full.startswith(name))

    def imitation(self, host):
        """-> (severity, reason) when the host only looks like this company."""
        if not self.keys or self.owns(host):
            return None
        subs, name, dom = owner(fold(readable(host)))
        core = "".join(p for p in name.split("-") if p not in HIRING_WORDS)
        for w in HIRING_WORDS:
            if len(core) - len(w) >= 3:
                core = core.removesuffix(w).removeprefix(w)
        for k in self.keys:
            if shape(core) == shape(k):
                if core != k or fold(readable(host)) != host:
                    return "high", f"{dom} is written to look like the company name but is spelled differently."
                return "medium", f"{dom} is the company name plus a hiring word. Anyone can buy that: compare it with the official site."
            if len(k) >= 5 and one_edit(core, k):
                return ("high" if len(k) >= 7 else "medium"), f"{dom} is one letter away from the company name."
        if any(s.replace("-", "") in self.keys for s in subs):
            return "low", f"The company name is only a prefix here. The site belongs to {dom}."
        return None


def borrowed(host):
    """acme.com.evil.io: a full domain placed in front of the real owner."""
    subs = owner(host)[0]
    return "com" in subs[1:] or any(f".{d}." in f".{host}" for d in KNOWN)


def link_flags(msg, sender, company):
    """-> (flags, notes, hosts {host: (line_no, quote)}, emails {address: ...})"""
    flags, notes, hosts, emails, seen = [], [], {}, {}, set()
    co = Company(company)

    def add(rule, sev, spot, why, key):
        if (rule, key) not in seen and sum(r == rule for r, _ in seen) < PER_RULE:
            seen.add((rule, key))
            flags.append(dict(rule=rule, severity=sev, line_no=spot[0], quote=spot[1], why=why))

    def look(host, spot):
        if host in hosts:
            return
        hosts[host] = spot
        if any(p.startswith("xn--") for p in host.split(".")) or not host.isascii():
            add("punycode", "medium", spot, f"{plain(host)} uses non-English letters (shown as {plain(readable(host))}), a way to copy a known name.", host)
        if borrowed(host):
            add("lookalike_domain", "high", spot, f"A known name is placed in front. The site belongs to {owner(host)[2]}.", host)
        elif not under(host, KNOWN | FREEMAIL):
            hit = co.imitation(host)
            if hit:
                add("lookalike_domain", hit[0], spot, hit[1], host)

    if not sender:
        for n, line in enumerate(msg.lines[:30], 1):
            m = re.match(r"[\s>*]{0,10}from:", line, re.I) and EMAIL.search(clean_line(line))
            if m:
                sender, spot = m[0], (n, line.strip()[:MAX_QUOTE])
                break
    else:
        spot = (None, sender[:MAX_QUOTE])
        m = EMAIL.search(clean_line(sender[:1000]))
        if not m:
            notes.append("--sender is not an email address, so the sender was not checked.")
        sender = m[0] if m else ""
    if sender:
        sender = sender.lower()
        emails[sender] = spot
        host = sender.rpartition("@")[2]
        look(host, spot)
        if host in FREEMAIL:
            if company or HIRING.search(msg.folded):
                add("freemail_sender", "medium", spot, f"Writes about a job from a free {host} address that anyone can open, not a company one.", host)
        elif co.keys and not under(host, KNOWN) and not co.owns(host) and not any(f["rule"] == "lookalike_domain" for f in flags):
            notes.append(f"The sender's domain ({plain(host)}) does not contain the company name. Normal for a staffing agency: ask who they work for.")

    for n, raw in enumerate(msg.lines, 1):
        if "." not in fold(raw):
            continue
        line = clean_line(raw)

        def spot_of(text):
            if len(raw) <= MAX_QUOTE:
                return n, raw.strip()
            i = max(0, raw.lower().find(text.lower()) - 60)
            return n, raw[i:i + MAX_QUOTE].strip()
        for m in URL.finditer(line):
            try:
                u = urlsplit(m[0])
                host = (u.hostname or "").strip(".")
            except ValueError:
                continue
            if not host:
                continue
            spot = spot_of(host)
            look(host, spot)
            if "@" in u.netloc:
                add("hidden_link_owner", "high", spot, f"The part before @ is a decoy. The link opens {plain(host)}.", host)
            if re.fullmatch(r"[\d.]+", host) or ":" in host:
                add("ip_link", "medium", spot, "The link goes to a bare number address instead of a named site.", host)
            elif u.scheme.lower() == "http" and not under(host, KNOWN) and not co.owns(host) and \
                    (co.keys or ACT.search(fold(line[max(0, m.start() - 150):m.start()]))):
                add("insecure_link", "low", spot, "The link is not encrypted (http, not https). Do not type personal details there.", host)
        for m in EMAIL.finditer(line):
            addr = m[0].lower()
            if addr in emails:
                continue
            emails[addr] = spot_of(m[0])
            host = addr.rpartition("@")[2]
            around = fold(line[max(0, m.start() - 150):m.end() + 60])
            if host in FREEMAIL and REACH.search(around) and "wrote:" not in around and not re.match(r"[\s>*]*(?:to|b?cc):", around):
                add("freemail_contact", "medium", emails[addr], f"Applications or replies go to a free {host} address.", addr)
        for m in HOST.finditer(line):
            look(m[0].lower(), spot_of(m[0]))
    if not co.keys:
        notes.append("Add --company to compare links and the sender with the company name.")
    return flags, notes, hosts, emails


def clean_line(line):
    s = unicodedata.normalize("NFKC", line)
    return "".join(c for c in s if unicodedata.category(c) != "Cf")


def load_denylist():
    """-> (entries, status line). A missing or broken file is reported, never fatal."""
    try:
        if DENYLIST.stat().st_size > MAX_LIST_BYTES:
            return [], f"{DENYLIST.name} is larger than 20 MB, not used"
        data = json.loads(DENYLIST.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return [], f"not set up (optional: data/{DENYLIST.name})"
    except (OSError, ValueError, RecursionError) as e:
        return [], f"{DENYLIST.name} could not be read ({type(e).__name__}), not used"
    if isinstance(data, dict):
        data = data.get("companies")
    if not isinstance(data, list):
        return [], f"{DENYLIST.name} is not a list of companies, not used"

    def strings(item, *keys):
        for k in keys:
            v = item.get(k)
            for x in v if isinstance(v, list) else [v]:
                if isinstance(x, str) and x.strip():
                    yield x.strip()[:300]
    out = []
    for item in data:
        item = {"name": item} if isinstance(item, str) else item
        if not isinstance(item, dict):
            continue
        doms = {re.sub(r"^(?:https?://)?(?:www\.)?", "", d.lower()).split("/")[0] for d in strings(item, "domains", "domain", "website")}
        e = {"names": {norm_company(n) for n in strings(item, "name", "company", "company_name")} - {""},
             "domains": {d for d in doms if "." in d and d not in KNOWN and d not in FREEMAIL},
             "emails": {x.lower() for x in strings(item, "emails", "email")},
             "why": ". ".join([next(strings(item, "reason"), "")] + [f"Source: {s}" for s in strings(item, "source")][:1]).strip(". ")}
        if e["names"] or e["domains"] or e["emails"]:
            out.append(e)
    return out, f"checked {len(out)} entries" + (f", skipped {len(data) - len(out)} unreadable" if len(data) > len(out) else "")


def denylist_flags(entries, company, hosts, emails):
    name, out = norm_company((company or "")[:200]), []
    for e in entries:
        spot = None
        if name and name in e["names"]:
            spot = (None, company[:MAX_QUOTE])
        spot = next((emails[x] for x in e["emails"] if x in emails), spot)
        if e["domains"]:
            spot = next((s for h, s in hosts.items() if under(h, e["domains"])), spot)
        if spot and len(out) < PER_RULE:
            out.append(dict(rule="denylist", severity="high", line_no=spot[0], quote=spot[1],
                            why="On your own list of reported scams" + (f": {e['why'][:300]}" if e["why"] else ".")))
    return out


def check(text, sender="", company=""):
    msg = Message(text[:MAX_BYTES])
    links, notes, hosts, emails = link_flags(msg, sender, company)
    entries, status = load_denylist()
    flags = phrase_flags(msg) + links + denylist_flags(entries, company, hosts, emails)
    flags.sort(key=lambda f: (-POINTS[f["severity"]], f["line_no"] or 0))
    worst = {}
    for f in flags:
        worst[f["rule"]] = max(worst.get(f["rule"], 0), POINTS[f["severity"]])
    score = min(100, sum(worst.values()))
    if len(text) > MAX_BYTES:
        notes.insert(0, f"Only the first {MAX_BYTES:,} characters were checked. Read the rest yourself.")
    return {"risk_score": score, "band": "high" if score >= 50 else "medium" if flags else "low",
            "flags": flags, "denylist": status, "notes": notes}


def decode(raw):
    """Bytes to text. Files saved by Windows tools are sometimes UTF-16."""
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", "replace")
    return raw.decode("utf-8-sig", "replace")


def report(res):
    out = [f"Risk: {res['band'].upper()} ({res['risk_score']}/100), {len(res['flags'])} flag(s)"]
    for f in res["flags"]:
        where = f"line {f['line_no']}" if f["line_no"] else "given"
        out += [f"[{f['severity'].upper()}] {f['rule']} ({where}): \"{plain(f['quote'])}\"", f"    {plain(f['why'])}"]
    if not res["flags"]:
        out.append("No rule matched. That does not clear it: look the company up and contact it through its official site.")
    else:
        out.append("These are signs, not proof. Check the company through its official site before you reply.")
    return "\n".join(out + [f"Denylist: {res['denylist']}"] + [f"Note: {n}" for n in res["notes"]])


def main(argv):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--file", metavar="PATH")
    src.add_argument("--stdin", action="store_true")
    src.add_argument("--text")
    ap.add_argument("--sender", default="", metavar="EMAIL")
    ap.add_argument("--company", default="", metavar="NAME")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.text is not None:
        text = a.text
    else:
        try:
            if a.stdin:
                raw = sys.stdin.buffer.read(MAX_BYTES * 4 + 1)
            else:
                with open(a.file, "rb") as f:
                    raw = f.read(MAX_BYTES * 4 + 1)
        except (OSError, ValueError) as e:
            print(f"Cannot read {plain(a.file or 'standard input')}: {getattr(e, 'strerror', None) or e}", file=sys.stderr)
            return 2
        text = decode(raw)
    if not text.strip():
        print("There is no text to check.", file=sys.stderr)
        return 2
    res = check(text, a.sender.strip(), a.company.strip())
    print(json.dumps(res, indent=2) if a.json else report(res))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
