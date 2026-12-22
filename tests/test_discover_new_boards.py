"""Links on the newer job systems turn into watchlist entries that ats_adapters.py can read."""
import pytest

import ats_adapters
import discover


@pytest.mark.parametrize("url,ats,slug", [
    ("https://acme.bamboohr.com/careers/42", "bamboohr", "acme"), ("https://ACME.bamboohr.com", "bamboohr", "acme"),
    ("https://acme-co.recruitee.com/o/analyst", "recruitee", "acme-co"), ("https://acme.pinpointhq.com/", "pinpoint", "acme"),
    ("https://acme.breezy.hr/p/abc123-analyst", "breezy", "acme"), ("https://ats.rippling.com/acme/jobs/1-2", "rippling", "acme"),
    ("https://ats.rippling.com/en-GB/acme/jobs", "rippling", "acme")])
def test_new_boards_are_recognized(url, ats, slug):
    e = discover.parse(url)
    assert e == {"ats": ats, "slug": slug}
    assert ats_adapters.ADAPTERS[ats][1].fullmatch(slug)


@pytest.mark.parametrize("url", [
    "https://www.bamboohr.com/pricing", "https://app.breezy.hr/signin", "https://bamboohr.com/careers", "https://api.recruitee.com/x",
    "https://acme.bamboohr.com.evil.example/careers", "https://evil.example/acme.breezy.hr", "ftp://acme.breezy.hr/p/1",
    "https://a.b.pinpointhq.com/x", "https://ats.rippling.com/", "https://ats.rippling.com/en-GB"])
def test_other_addresses_are_not(url):
    assert discover.parse(url) is None
