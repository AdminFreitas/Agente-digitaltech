import unittest

from pipeline.gerar_radar import _item_visual_valido


class RadarVisualQueryTests(unittest.TestCase):
    def test_accepts_specific_framework_logo_query(self):
        self.assertTrue(_item_visual_valido(
            "NestJS",
            "NestJS framework logo",
            "A atualização apresenta o NestJS e explica sua arquitetura modular.",
        ))

    def test_accepts_hardware_board_query(self):
        self.assertTrue(_item_visual_valido(
            "ESP32",
            "ESP32 development board photo",
            "O ESP32 é usado como controlador no protótipo descrito.",
        ))

    def test_accepts_named_app_interface_query(self):
        self.assertTrue(_item_visual_valido(
            "GlowGuide AI",
            "GlowGuide AI app interface screenshot",
            "O GlowGuide AI é o aplicativo analisado nesta atualização.",
        ))

    def test_rejects_repository_slug(self):
        self.assertFalse(_item_visual_valido(
            "GeethanjaliM25/GENERATIVE-AI",
            "GeethanjaliM25/GENERATIVE-AI repository screenshot",
            "O projeto de IA generativa foi publicado no GitHub.",
        ))

    def test_rejects_query_identical_to_item_name(self):
        self.assertFalse(_item_visual_valido(
            "NestJS AI Playground",
            "NestJS AI Playground",
            "O NestJS AI Playground é apresentado no texto.",
        ))

    def test_rejects_generic_ai_concept_as_visual_subject(self):
        self.assertFalse(_item_visual_valido(
            "Generative AI",
            "Generative AI illustration",
            "A inteligência artificial generativa está em expansão.",
        ))

    def test_rejects_visual_name_absent_from_body(self):
        self.assertFalse(_item_visual_valido(
            "NestJS",
            "NestJS framework logo",
            "A atualização trata de bancos de dados vetoriais.",
        ))


    def test_rejects_ambiguous_product_photo_for_software_tool(self):
        self.assertFalse(_item_visual_valido(
            "Stylus",
            "Stylus product photo",
            "A atualização descreve o Stylus como ferramenta de software.",
        ))

    def test_accepts_physical_product_photo_with_hardware_context(self):
        self.assertTrue(_item_visual_valido(
            "ESP32",
            "ESP32 development board product photo",
            "O ESP32 é uma placa de desenvolvimento usada no protótipo.",
        ))


if __name__ == "__main__":
    unittest.main()
