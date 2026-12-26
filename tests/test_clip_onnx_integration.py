"""Smoke test da inferência real CLIP; executado explicitamente pelo CI."""
import os
import unittest
from urllib.request import urlopen

from services import clip_visual_validation as clip


@unittest.skipUnless(
    os.getenv("DIGITALTECH_CLIP_INTEGRATION_TESTS") == "1",
    "Ative DIGITALTECH_CLIP_INTEGRATION_TESTS=1 para baixar os pesos CLIP.",
)
class ClipOnnxIntegrationTests(unittest.TestCase):
    def test_real_onnx_model_scores_tiger_photo_above_unrelated_server_prompt(self):
        sample_url = (
            "https://huggingface.co/datasets/Xenova/transformers.js-docs/"
            "resolve/main/tiger.jpg"
        )
        with urlopen(sample_url, timeout=45) as response:
            image_bytes = response.read(12 * 1024 * 1024 + 1)
        self.assertGreater(len(image_bytes), 0)
        self.assertLessEqual(len(image_bytes), 12 * 1024 * 1024)

        runtime = clip._obter_runtime()
        tiger_score, server_score = runtime.similarities(
            image_bytes,
            ["A photograph of a tiger in the wild.", "A photograph of a computer server rack."],
        )
        self.assertGreater(
            tiger_score,
            server_score,
            msg=(
                "CLIP não distinguiu a foto de tigre do descritor de servidor: "
                f"tiger={tiger_score:.5f}, server={server_score:.5f}"
            ),
        )


if __name__ == "__main__":
    unittest.main()
