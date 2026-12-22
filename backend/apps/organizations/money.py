"""
G38-2 (22 Des 2026) — taking the money out of an answer for Staf HR (tanpa uang).

Perlu Tinjau, Catatan HR, Lembur and the Log are built around rupiah (what a late day costs, what overtime pays).
Rather than a second version of every one of those answers, the views opened for Staf HR in G38-2 carry
NoMoneyForStaff: when the person asking is Staf HR, the answer passes through strip_money() before it leaves the
server, so the numbers never reach their browser (not hidden in the page: not sent).

strip_money():
  - drops every key whose NAME says money (MONEY_KEY: rupiah, money, amount, fine, rate, wage, allowance, bonus,
    delta, upah, ...), at any depth, whatever its value;
  - takes "Rp 12.000" (with "-Rp", "+Rp", "/menit", "per hari", a leading comma or brackets) out of every text;
  - leaves everything else alone: minutes, days, names, dates, counts.
A key or a sentence that slips through is caught by apps/organizations/tests/test_g38_2.py, which walks every
opened answer for a Staf HR and fails on "Rp", on any money key, and on the made-up people's wages and day rates.
"""
import re

from rest_framework.response import Response

from .permissions import is_staff

# a key that holds money, by its name (lower case): whole words or the end of the name
MONEY_KEY = re.compile(
    r"(^|_)(rupiah|money|amount|amounts|fine|fines|rate|rates|wage|wages|salary|allowance|allowances|bonus|delta|"
    r"upah|nominal|pay|paid_amount|net|gross|difference|pph21?|bpjs|thr|deduction|deductions)(_|$)"
    r"|^(fine_set|bonus_people)$"
)
# keys that look like money by name but hold no rupiah (kept)
NOT_MONEY = {"pay_as", "pay_type", "overtime_paid", "net_minutes", "rate_label",
             "pay"}                                     # overtime import: how many days are paid (a count)

_RP = re.compile(r"[,;]?\s*[-+\u2212]?\s*Rp\s?-?[\d.,]*\d(?:\s*(?:/|per)\s*[a-zA-Z\u00bd]+)?")


def money_key(name):
    k = str(name).lower()
    return k not in NOT_MONEY and bool(MONEY_KEY.search(k))


def strip_text(text):
    if "Rp" not in text:
        return text
    out = _RP.sub(" ", text)
    out = re.sub(r"\(\s*\)|\[\s*\]", " ", out)                     # brackets left empty
    out = re.sub(r"\s+([,.;:)\]])", r"\1", out)                      # no space before punctuation
    out = re.sub(r"([(\[])\s+", r"\1", out)
    out = re.sub(r"\s*·\s*(·\s*)+", " · ", out)                       # "a ·  · b"
    return re.sub(r"\s{2,}", " ", out).strip(" ,;·:")


def strip_money(value):
    """A copy of `value` without money (see the module text)."""
    if isinstance(value, dict):
        return {k: strip_money(v) for k, v in value.items() if not money_key(k)}
    if isinstance(value, (list, tuple)):
        return [strip_money(v) for v in value]
    if isinstance(value, str):
        return strip_text(value)
    return value


class NoMoneyForStaff:
    """Mix into an APIView opened for Staf HR: their JSON answers leave without money."""

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        if isinstance(response, Response) and is_staff(request) and isinstance(response.data, (dict, list)):
            response.data = strip_money(response.data)
        return response
