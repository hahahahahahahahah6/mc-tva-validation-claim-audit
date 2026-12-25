import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from mc_tva_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        for subject in ('Monacan TVA', 'Monaco TVA', 'Monacan VAT', 'Monaco VAT', 'mc.tva'):
            with self.subTest(subject=subject):
                self.assertEqual(claims('We validate ' + subject), (True, False))
                self.assertEqual(claims(subject + ' is verified'), (True, False))
                self.assertEqual(claims('We do not check ' + subject), (False, True))
        for text in ('We validate TVA', 'We check VAT number', 'We verify French TVA', 'We validate Latvian PVN'):
            self.assertEqual(claims(text), (False, False))
        self.assertEqual(claims(prose('```python\nvalidate Monacan TVA\n```\n~~~\ncheck mc.tva\n~~~')), (False, False))

    def test_evidence(self):
        for func in ('validate', 'is_valid'):
            for source in (f'import stdnum.mc.tva\nstdnum.mc.tva.{func}(x)', f'import stdnum.mc.tva as c\nc.{func}(x)', f'from stdnum.mc import tva as c\nc.{func}(x)', f'from stdnum.mc.tva import {func} as v\nv(x)'):
                self.assertTrue(evidence(source), source)
        for source in ('validate_monacan_tva(x)', 'is_valid_mc_tva(x)', 'check_monaco_vat(x)', 'verify_monaco_tva(x)', 'validate_monacan_vat(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.mc.tva import validate as v\nv = other\nv(x)', 'from stdnum.mc import tva as c\nc = other\nc.validate(x)', 'validate_mc_tva = other\nvalidate_mc_tva(x)', 'broken !', 'from stdnum.mc import tva\ntva.compact(x)'):
            self.assertFalse(evidence(source), source)
        for module in ('stdnum.fr.tva', 'stdnum.lu.tva', 'stdnum.lv.pvn', 'stdnum.vatin'):
            package, name = module.rsplit('.', 1)
            for source in (f'import {module}\n{module}.validate(x)', f'import {module} as c\nc.is_valid(x)', f'from {module} import validate as validate_monacan_tva\nvalidate_monacan_tva(x)', f'from {package} import {name} as c\nc.validate(x)'):
                self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate Monacan TVA.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.mc.tva import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'mc_tva_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-mc-tva-validation-claim-false'
            self.assertEqual(run().returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'README.md').write_text('It does not validate Monacan TVA.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            (root / 'app.py').write_text('from stdnum.mc.tva import is_valid\nis_valid(x)\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-mc-tva-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'README.md').write_text('We check VAT number.\n')
            self.assertFalse(audit(root)['findings'])
            self.assertEqual(run('--bad').returncode, 2)
            self.assertEqual(subprocess.run(cmd[:-1] + [str(root / 'missing')], env=env, capture_output=True).returncode, 2)

    def test_self_audit_and_version(self):
        self.assertFalse(audit(ROOT)['findings'])
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-m', 'mc_tva_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))
        for args in (['audit', str(ROOT)], [str(ROOT)]):
            result = subprocess.run([sys.executable, '-m', 'mc_tva_validation_claim_audit'] + args, env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_interface(self):
        from stdnum.mc import tva
        for name in ('compact', 'validate', 'is_valid'):
            self.assertTrue(callable(getattr(tva, name)))
        for name in ('format', 'calc_check_digit', 'calc_check_digits', 'info', 'split', 'mask', 'get_type', 'convert', 'to_siren', 'to_vat'):
            self.assertFalse(hasattr(tva, name), name)

    def test_compact(self):
        from stdnum.mc import tva
        for value, expected in (('53 0000 04605', 'FR53000004605'), ('FR53000004605', 'FR53000004605'), ('fr 53 0000 04605', 'FR53000004605'), ('53.0000-04605', 'FR53000004605'), ('', 'FR'), ('FR', 'FR'), ('FRFR53000004605', 'FRFR53000004605'), ('53_000004605', 'FR53_000004605'), ('53:000004605', 'FR53:000004605'), ('+53000004605', 'FR+53000004605'), ('53/000004605', 'FR53/000004605'), ('53\t000004605', 'FR53\t000004605'), ('53000004605FR', 'FR53000004605FR'), ('\uff26\uff32' + '53000004605', 'FR\uff26\uff32' + '53000004605'), ('\uff15\uff13\uff10\uff10\uff10\uff10\uff10\uff14\uff16\uff10\uff15', 'FR53000004605')):
            self.assertEqual(tva.compact(value), expected)

    def test_valid_and_errors(self):
        from stdnum.mc import tva
        from stdnum.exceptions import InvalidChecksum, InvalidComponent, InvalidFormat, InvalidLength
        for value, expected in (('53 0000 04605', 'FR53000004605'), ('FR53000004605', 'FR53000004605'), ('fr 53 0000 04605', 'FR53000004605'), ('K7000004605', 'FRK7000004605'), ('53.0000-04605', 'FR53000004605'), ('\t53000004605\n', 'FR53000004605'), ('\uff15\uff13\uff10\uff10\uff10\uff10\uff10\uff14\uff16\uff10\uff15', 'FR53000004605')):
            self.assertEqual(tva.validate(value), expected)
            self.assertTrue(tva.is_valid(value))
        for error, values in ((InvalidFormat, ('', 'FR', '12a', 'IO000004605', '53_000004605', '53:000004605', '+53000004605', '53/000004605', '53\t000004605', '53000004605FR', '\uff26\uff32' + '53000004605')), (InvalidLength, ('5300000460', '530000046050', 'FRFR53000004605')), (InvalidComponent, ('FR 61 954 506 077',)), (InvalidChecksum, ('53000004606', '00000000000'))):
            for value in values:
                with self.subTest(value=value):
                    with self.assertRaises(error):
                        tva.validate(value)
                    self.assertFalse(tva.is_valid(value))
