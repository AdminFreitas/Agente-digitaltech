import runpy
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch


class RadarEntrypointTests(unittest.TestCase):
    def test_distribuidor_adiciona_raiz_do_projeto_ao_sys_path(self):
        fake_social = types.ModuleType("social")
        fake_social.__path__ = []
        fake_distribution = types.ModuleType("social.radar_distribution")
        fake_distribution.distribuir_radar = lambda **kwargs: {"ok": True}
        fake_social.radar_distribution = fake_distribution

        script = Path(__file__).resolve().parents[1] / "scripts" / "rodar_distribuicao_radar.py"
        project_root = str(script.resolve().parents[1])
        with patch.dict(sys.modules, {
            "social": fake_social,
            "social.radar_distribution": fake_distribution,
        }), patch("builtins.print"), patch.object(sys, "argv", [str(script)]):
            runpy.run_path(str(script), run_name="__main__")
        self.assertIn(project_root, sys.path)

    def test_workflow_define_modelo_free_funcional_como_padrao(self):
        workflow = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "gerar-radar.yml"
        content = workflow.read_text(encoding="utf-8")
        self.assertIn('OPENROUTER_MODEL: "nvidia/nemotron-3.5-lightning:free"', content)
        self.assertNotIn('OPENROUTER_MODEL: "baidu/ernie-5.5-flash-preview:free"', content)


if __name__ == "__main__":
    unittest.main()
