import unittest

from radar.images import RadarImageError, buscar_imagem_item, buscar_imagens_radar


class RadarImagesTests(unittest.TestCase):
    def test_accepts_only_image_metadata_matching_the_exact_product(self):
        def fake_get(url, **kwargs):
            class Response:
                def raise_for_status(self):
                    pass
                def json(self):
                    return {"results": [
                        {"url": "https://img.example/generic.jpg", "title": "Modern smartphone", "license": "by"},
                        {"url": "https://img.example/phone.jpg", "title": "Samsung Galaxy S26 Ultra front view",
                         "alt": "Samsung Galaxy S26 Ultra smartphone", "license": "by", "creator": "Photographer", "license_url": "https://creativecommons.org/licenses/by/4.0/"},
                    ]}
            return Response()

        result = buscar_imagem_item("Samsung Galaxy S26 Ultra", "Samsung Galaxy S26 Ultra product photo", fake_get)
        self.assertEqual(result["produto"], "Samsung Galaxy S26 Ultra")
        self.assertEqual(result["imagem_url"], "https://img.example/phone.jpg")

    def test_rejects_generic_image_when_exact_model_is_not_identified(self):
        def fake_get(url, **kwargs):
            class Response:
                def raise_for_status(self):
                    pass
                def json(self):
                    return {"results": [{"url": "https://img.example/generic.jpg", "title": "Modern smartphone"}]}
            return Response()

        with self.assertRaises(RadarImageError):
            buscar_imagem_item("Samsung Galaxy S26 Ultra", "smartphone", fake_get)

    def test_requires_one_image_for_each_distinct_visual_item(self):
        calls = []
        def fake_get(url, **kwargs):
            query = kwargs["params"]["q"]
            calls.append(query)
            name = query.split(" product photo")[0]
            class Response:
                def raise_for_status(self):
                    pass
                def json(self):
                    return {"results": [{
                        "url": "https://img.example/" + str(len(calls)) + ".jpg",
                        "title": name,
                        "alt": name, "license": "by",
                    }]}
            return Response()

        items = [
            {"nome": "Phone Alpha", "consulta": "Phone Alpha product photo"},
            {"nome": "Phone Beta", "consulta": "Phone Beta product photo"},
            {"nome": "Phone Gamma", "consulta": "Phone Gamma product photo"},
            {"nome": "Phone Delta", "consulta": "Phone Delta product photo"},
        ]
        images = buscar_imagens_radar(items, http_get=fake_get)
        self.assertEqual(len(images), 4)
        self.assertEqual(len(calls), 4)

    def test_rejects_noncommercial_license(self):
        def fake_get(url, **kwargs):
            class Response:
                def raise_for_status(self):
                    pass
                def json(self):
                    return {"results": [{
                        "url": "https://img.example/noncommercial.jpg",
                        "title": "Samsung Galaxy S26 Ultra",
                        "license": "by-nc",
                    }]}
            return Response()

        with self.assertRaises(RadarImageError):
            buscar_imagem_item("Samsung Galaxy S26 Ultra", "Samsung Galaxy S26 Ultra", fake_get)

    def test_rejects_duplicate_visual_items(self):
        items = [{"nome": "Phone Alpha"}, {"nome": "Phone Alpha"}]
        with self.assertRaises(RadarImageError):
            buscar_imagens_radar(items, http_get=lambda *args, **kwargs: None)


if __name__ == "__main__":
    unittest.main()
