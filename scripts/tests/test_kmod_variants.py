import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('prepare_kmod_variants', ROOT / 'scripts/prepare-kmod-variants.py')
variants = importlib.util.module_from_spec(spec)
spec.loader.exec_module(variants)


class VariantTests(unittest.TestCase):
    def test_all_shipped_variants_change_only_kernel_marker(self):
        manifest = json.loads(variants.MANIFEST.read_text())
        self.assertEqual(len(manifest['modules']), 28)
        formats = set()
        for module in manifest['modules']:
            with self.subTest(module=module['path']):
                path = ROOT / module['path']
                original = path.read_bytes()
                formats.add(tuple(original[4:6]))
                target = path.parent / manifest['target_kernel'] / path.name
                result = variants.retarget(original, manifest['source_kernel'], manifest['target_kernel'])
                self.assertEqual(target.read_bytes(), result)
                self.assertEqual(len(original), len(result))
                self.assertEqual(sum(a != b for a, b in zip(original, result)), 1)
        self.assertEqual(formats, {(1, 1), (1, 2), (2, 1)})

    def test_signed_module_is_refused(self):
        original = (ROOT / 'prebuilt/kmod/amneziawg-KN-1812.ko').read_bytes()
        with self.assertRaisesRegex(ValueError, 'signed modules'):
            variants.retarget(original + b'~Module signature appended~\n', '4.9-ndm-5', '4.9-ndm-6')

    def test_wrong_source_kernel_is_refused(self):
        original = (ROOT / 'prebuilt/kmod/amneziawg-KN-1812.ko').read_bytes()
        with self.assertRaisesRegex(ValueError, 'source vermagic'):
            variants.retarget(original, '4.9-ndm-4', '4.9-ndm-6')

    def test_missing_vermagic_is_refused(self):
        original = (ROOT / 'prebuilt/kmod/amneziawg-KN-1812.ko').read_bytes()
        with self.assertRaisesRegex(ValueError, 'source vermagic'):
            variants.retarget(original.replace(b'vermagic=', b'no-magic='), '4.9-ndm-5', '4.9-ndm-6')


if __name__ == '__main__':
    unittest.main()
