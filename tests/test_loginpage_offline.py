import unittest

from ui import loginpage


class LoginPageTest(unittest.TestCase):
    def test_croatian(self):
        h = loginpage.html("/natjecanje", "", "", (), "https://memesonar.app", "hr")
        # 8.12. (revizija, USKLADI-ODGOVORI): "Zatraži pristup" / "#pristup" (the weekly report box) and "Samo za
        # gledanje" became "Rani pristup" to the pricing page's early-access form and "zajednička lozinka za gledanje"
        for s in ("Dobro došao natrag", "Prijavi se", "zajedničku lozinku za gledanje", "60 dana", "Rani pristup",
                  "https://memesonar.app/hr/cijene#cekanje-forma", 'name=next value="/natjecanje"', "action=/prijava",
                  "autocomplete=current-password", "translate=no", "/jezik?l=en"):
            self.assertIn(s, h)
        self.assertNotIn("#pristup", h)

    def test_english_error_and_escaping(self):
        h = loginpage.html("/", '"><x>', "Pogrešno ime ili lozinka.", ("Ivan",), "", "en")
        for s in ("Welcome back", "Wrong name or password.", "shared viewing password", "Early access",
                  "/pricing#cekanje-forma", "Passwords are not set yet for: Ivan", "<html lang=en"):   # 8.12., see above
            self.assertIn(s, h)
        self.assertNotIn("#pristup", h)
        self.assertNotIn('"><x>', h)


if __name__ == "__main__":
    unittest.main()
