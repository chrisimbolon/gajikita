"""
G26-1 (3 Des 2026): tarif per satuan. Anthony (rapat 27 Nov): "insentif kubikasi harus muncul kubikasinya".
HR sets "Kubikasi TM · m3 · Rp 6.000" on Pengaturan payroll; in Item manual the column takes 84,8 and the slip shows
"84,8 m3 · 508.800". Made-up people (test_item_grid's PT Contoh Item).
"""
from decimal import Decimal

from django.test import SimpleTestCase

from apps.core.models import AuditEntry
from apps.payroll import piece_rates as P
from apps.payroll.models import PayRunItem, PayRunLine
from apps.payroll.r1_compare import seegaji_amounts
from apps.payroll.tests import test_item_grid as base

SETTINGS = "/api/hr/payroll/settings/"
TM = {"label": "Kubikasi TM", "unit": "m3", "rate": "6.000"}


class PieceRateRuleTests(SimpleTestCase):
    def test_a_rate_is_named_once_and_kept(self):
        [r] = P.parse_rates([TM])
        self.assertEqual(r.as_json(), {"code": "kubikasi_tm", "label": "Kubikasi TM", "unit": "m3", "rate": "6000.00",
                                       "source": "manual", "operators": [], "eligible": []})      # G26-2
        [r] = P.parse_rates([{"code": "kubikasi_tm", "label": "Insentif Kubikasi", "unit": "m3", "rate": "6000.00"}])
        self.assertEqual((r.code, r.label), ("kubikasi_tm", "Insentif Kubikasi"))          # renamed, same items
        self.assertEqual(P.parse_rates([{"label": "Kubikasi", "unit": "m3", "rate": 6000}])[0].code, "kubikasi")
        self.assertEqual(P.parse_rates(None), [])
        self.assertEqual(set(P.by_code([TM])), {"kubikasi_tm"})
        self.assertEqual(P.by_code("rusak"), {})

    def test_what_hr_cannot_save(self):
        cases = [([{"unit": "m3", "rate": "6000"}], "isi nama"),
                 ([{"label": "Kubikasi TM", "rate": "6000"}], "isi satuannya"),
                 ([{**TM, "rate": "0"}], "lebih dari 0"),
                 ([{**TM, "rate": "enam ribu"}], "lebih dari 0"),
                 ([{**TM, "label": "Pinjaman"}], "sudah dipakai SeeGaji"),
                 ([{**TM, "label": "Lembur", "code": "overtime"}], "sudah dipakai SeeGaji"),
                 ([TM, {**TM, "label": "kubikasi tm"}], "dua tarif"),
                 ([TM] * 11, "Paling banyak"),
                 ({"label": "x"}, "tidak dikenal")]
        for raw, words in cases:
            with self.assertRaises(P.RateError, msg=words) as e:
                P.parse_rates(raw)
            self.assertIn(words, str(e.exception))

    def test_quantities(self):
        D = Decimal
        for raw, want in (("84,8", D("84.80")), ("84.8", D("84.80")), ("84,8 m3", D("84.80")), (" 116,8 ", D("116.80")),
                          ("1.234,5", D("1234.50")), ("77", D("77.00")), ("", D("0")), (None, D("0")), ("0", D("0.00"))):
            self.assertEqual(P.parse_quantity(raw, "m3"), want, raw)
        for raw in ("1.234", "84,825", "-1", "abc", "100000", "1.2,5", "8,4,8"):
            self.assertIsNone(P.parse_quantity(raw, "m3"), raw)

    def test_amount_and_words(self):
        self.assertEqual(P.amount(Decimal("84.8"), Decimal("6000")), Decimal("508800"))     # Syaiful, October
        self.assertEqual(P.amount(Decimal("27.55"), Decimal("6000")), Decimal("165300"))
        self.assertEqual(P.amount(Decimal("0.25"), Decimal("2")), Decimal("1"))             # half up, as the slip
        self.assertEqual((P.quantity_text(Decimal("84.80")), P.quantity_text(Decimal("100.00"))), ("84,8", "100"))


class PieceRateGridTests(base.ItemGridTests):
    def set_rates(self, rates, status=200):
        r = self.client.patch(SETTINGS, {"piece_rates": rates}, format="json")
        self.assertEqual(r.status_code, status, r.data)
        return r.data

    def item(self, line, code="kubikasi_tm"):
        return PayRunItem.objects.get(line_id=line, code=code)

    def test_settings_keep_the_rate(self):
        d = self.set_rates([TM])
        self.assertEqual(d["settings"]["piece_rates"],
                         [{"code": "kubikasi_tm", "label": "Kubikasi TM", "unit": "m3", "rate": "6000.00",
                           "source": "manual", "operators": [], "eligible": []}])                 # G26-2
        self.assertIn("Tarif per satuan", AuditEntry.objects.get(action="payroll.settings").summary)
        self.assertIn("sudah dipakai SeeGaji", str(self.set_rates([{**TM, "label": "Pinjaman"}], status=400)))

    def test_quantity_in_m3_on_the_slip(self):
        self.set_rates([TM])
        g = self.client.get(self.url).data
        col = next(c for c in g["columns"] if c["code"] == "kubikasi_tm")
        self.assertEqual((col["label"], col["unit"], col["rate"], col["kind"]), ("Kubikasi TM", "m3", "6000.00", "earning"))
        self.assertEqual([c["code"] for c in g["columns"]],                                # G26-1b: empty rupiah
                         ["insentif_bpjs_kesehatan", "kubikasi_tm", "insentif_lainnya", "pinjaman",  # Kubikasi hidden,
                          "potongan_lainnya"])                                                     # m3 in its place
        before = self.net(self.andi)
        g = self.save(cells=[{"line": self.andi, "code": "kubikasi_tm", "quantity": "84,8"}],
                      columns=[{"code": "kubikasi_tm", "recurring": True}])                  # never "tiap bulan"
        x = self.item(self.andi)
        self.assertEqual((x.quantity, x.unit, x.rate, x.amount, x.recurring, x.label),
                         (Decimal("84.80"), "m3", Decimal("6000"), Decimal("508800"), False, "Kubikasi TM"))
        self.assertEqual(self.net(self.andi), before + Decimal("508800"))
        self.assertEqual((g["rows"][0]["qty"], g["rows"][0]["rate_used"]),
                         ({"kubikasi_tm": "84.80"}, {"kubikasi_tm": "6000.00"}))
        result = PayRunLine.objects.get(pk=self.andi).result
        e = next(e for e in result["earnings"] if e["code"] == "kubikasi_tm")
        self.assertEqual((e["label"], e["amount"], e["quantity"], e["unit"]), ("Kubikasi TM", "508800", "84.80", "m3"))
        self.assertEqual(seegaji_amounts(result)["piece"], Decimal("508800"))                 # Daftar gaji, R1
        audit = AuditEntry.objects.get(action="payroll.item_grid")
        self.assertIn("84,8 m3 x Rp 6,000 = Rp 508,800", audit.summary)
        self.assertEqual((audit.data["quantity"], audit.data["rate"]), ("84.80", "6000.00"))

    def test_refusals_change_nothing(self):
        self.set_rates([TM])
        r = self.client.post(self.url, {"cells": [{"line": self.andi, "code": "kubikasi_tm", "amount": "508800"}]},
                             format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("diisi jumlah m3", r.data["message"])
        r = self.client.post(self.url, {"cells": [{"line": self.andi, "code": "kubikasi_tm", "quantity": "1.234"}]},
                             format="json")
        self.assertIn("bukan jumlah m3", r.data["message"])
        self.assertFalse(PayRunItem.objects.exists())

    def test_a_new_rate_keeps_what_was_entered_until_typed_again(self):
        self.set_rates([TM])
        self.save(cells=[{"line": self.andi, "code": "kubikasi_tm", "quantity": "84,8"}])
        self.set_rates([{"code": "kubikasi_tm", "label": "Kubikasi TM", "unit": "m3", "rate": "6500"}])
        self.assertEqual(self.item(self.andi).amount, Decimal("508800"))
        g = self.client.get(self.url).data
        self.assertEqual((next(c for c in g["columns"] if c["code"] == "kubikasi_tm")["rate"],
                          g["rows"][0]["rate_used"]["kubikasi_tm"]), ("6500.00", "6000.00"))
        g = self.save(cells=[{"line": self.andi, "code": "kubikasi_tm", "quantity": "84.8"}])
        self.assertEqual((g["changed"], self.item(self.andi).amount), (1, Decimal("551200")))
        self.assertEqual(self.save(cells=[{"line": self.andi, "code": "kubikasi_tm", "quantity": "84,8"}])["changed"], 0)
        self.save(cells=[{"line": self.andi, "code": "kubikasi_tm", "quantity": ""}])     # empty removes
        self.assertFalse(PayRunItem.objects.exists())

    def test_the_rupiah_kubikasi_stays_while_it_has_amounts(self):                      # G26-1b
        self.save(cells=[{"line": self.budi, "code": "kubikasi", "amount": "663000"}])     # Amsar, October
        self.set_rates([TM])
        codes = [c["code"] for c in self.client.get(self.url).data["columns"]]
        self.assertEqual(codes[:3], ["insentif_bpjs_kesehatan", "kubikasi", "kubikasi_tm"])
        self.save(cells=[{"line": self.budi, "code": "kubikasi", "amount": ""}])
        self.assertNotIn("kubikasi", [c["code"] for c in self.client.get(self.url).data["columns"]])

    def test_named_kubikasi_it_takes_the_standard_column(self):
        self.save(cells=[{"line": self.budi, "code": "kubikasi", "amount": "462000"}])     # typed in rupiah before
        self.set_rates([{"label": "Kubikasi", "unit": "m3", "rate": "6000"}])
        g = self.client.get(self.url).data
        self.assertEqual([c["code"] for c in g["columns"]],
                         ["insentif_bpjs_kesehatan", "kubikasi", "insentif_lainnya", "pinjaman", "potongan_lainnya"])
        self.assertEqual(g["columns"][1]["unit"], "m3")
        self.assertEqual((g["rows"][1]["cells"], g["rows"][1]["qty"]), ({"kubikasi": "462000.00"}, {}))   # no m3 yet
        self.save(cells=[{"line": self.budi, "code": "kubikasi", "quantity": "77"}])
        x = self.item(self.budi, "kubikasi")
        self.assertEqual((x.quantity, x.amount), (Decimal("77.00"), Decimal("462000")))
        self.assertTrue(AuditEntry.objects.filter(action="payroll.item_grid",
                                                  summary__contains="Kubikasi Rp 462,000 -> 77 m3 x Rp 6,000").exists())


for _name in [n for n in dir(base.ItemGridTests) if n.startswith("test_")]:
    setattr(PieceRateGridTests, _name, None)
