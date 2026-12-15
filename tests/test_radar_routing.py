import unittest

from rodar_agente import CATEGORIAS_ARTIGOS


class RadarRoutingTests(unittest.TestCase):
    def test_hardware_gadgets_are_not_selected_for_evergreen_articles(self):
        self.assertNotIn("Hardware", CATEGORIAS_ARTIGOS)
        self.assertTrue(any(category == "Open Source" for category in CATEGORIAS_ARTIGOS))


if __name__ == "__main__":
    unittest.main()
