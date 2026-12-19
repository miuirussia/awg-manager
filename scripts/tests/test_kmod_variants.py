import importlib.util
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('prepare_kmod_variants', ROOT / 'scripts/prepare-kmod-variants.py')
variants = importlib.util.module_from_spec(spec)
spec.loader.exec_module(variants)


class VariantTests(unittest.TestCase):
    def test_all_variants_match_audited_hash_and_change_only_kernel_marker(self):
        manifest = json.loads(variants.MANIFEST.read_text())
        self.assertEqual(len(manifest['modules']), 28)
        formats = set()
        for module in manifest['modules']:
            with self.subTest(module=module['path']):
                path = ROOT / module['path']
                original = path.read_bytes()
                formats.add(tuple(original[4:6]))
                result = variants.retarget(original, manifest['source_kernel'], manifest['target_kernel'])
                self.assertEqual(hashlib.sha256(result).hexdigest(), module['target_sha256'])
                self.assertEqual(len(original), len(result))
                self.assertEqual(sum(a != b for a, b in zip(original, result)), 1)
        self.assertEqual(formats, {(1, 1), (1, 2), (2, 1)})

    def test_package_patching_is_repeatable_and_preserves_originals(self):
        manifest = json.loads(variants.MANIFEST.read_text())
        candidates = variants.verified_sources(manifest)
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            source = directory / 'bundled/amneziawg-KN-1812.ko'
            source.parent.mkdir()
            original = (ROOT / 'prebuilt/kmod/amneziawg-KN-1812.ko').read_bytes()
            source.write_bytes(original)
            (source.parent / 'version').write_text('3.1.20260906\n')
            for _ in range(2):
                self.assertEqual(variants.patch_directory(directory, candidates, manifest['target_kernel']), 1)
            target = source.parent / manifest['target_kernel'] / source.name
            self.assertEqual(source.read_bytes(), original)
            self.assertEqual(target.read_bytes(), candidates[hashlib.sha256(original).hexdigest()])
            self.assertEqual((target.parent / 'version').read_text(), '3.1.20260906\n')
            self.assertEqual(len(list(directory.rglob('*.ko'))), 2)

    def test_unrecognized_packaged_module_causes_no_partial_outputs(self):
        manifest = json.loads(variants.MANIFEST.read_text())
        candidates = variants.verified_sources(manifest)
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            (directory / 'a.ko').write_bytes((ROOT / manifest['modules'][0]['path']).read_bytes())
            (directory / 'z.ko').write_bytes(b'unknown module')
            with self.assertRaisesRegex(ValueError, 'not an audited source'):
                variants.patch_directory(directory, candidates, manifest['target_kernel'])
            self.assertFalse((directory / manifest['target_kernel']).exists())

    def test_changed_source_requires_new_audit(self):
        manifest = json.loads(variants.MANIFEST.read_text())
        module = manifest['modules'][0]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / module['path']
            source.parent.mkdir(parents=True)
            source.write_bytes(b'changed source')
            with mock.patch.object(variants, 'ROOT', root):
                with self.assertRaisesRegex(ValueError, 'source changed'):
                    variants.verified_sources(manifest)

    def test_changed_expected_output_requires_new_audit(self):
        manifest = json.loads(variants.MANIFEST.read_text())
        manifest['modules'][0]['target_sha256'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'differs from the audited variant'):
            variants.verified_sources(manifest)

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
