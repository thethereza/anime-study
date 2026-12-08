"""Release boundaries must exclude local state even when it exists beside code."""
import tempfile
import unittest
from pathlib import Path

from tools.privacy_check import audit
from tools.docker_release import prepare_context,split_archive,join_archive


class ReleaseTests(unittest.TestCase):
    def test_image_parts_round_trip_and_detect_corruption(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);archive=root/'image.tar.gz'
            payload=b'original data '*180000;archive.write_bytes(payload)
            manifest=split_archive(archive,1)
            joined=join_archive(manifest,root/'loaded.tar.gz')
            self.assertEqual(joined.read_bytes(),payload)
            part=next(root.glob('*.part-*'));part.write_bytes(b'corrupted')
            with self.assertRaisesRegex(ValueError,'mismatch'):
                join_archive(manifest,root/'invalid.tar.gz')
            self.assertFalse((root/'invalid.tar.gz').exists())
            self.assertFalse((root/'invalid.tar.gz.partial').exists())

    def test_image_manifest_cannot_read_outside_its_directory(self):
        import json
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory)/'parts.json'
            p.write_text(json.dumps(dict(archive='image.tar.gz',sha256='',parts=[dict(file='../private')])))
            with self.assertRaisesRegex(ValueError,'Invalid part filename'):
                join_archive(p)

    def test_context_excludes_credentials_history_and_runtime_data(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)/'source';target=Path(directory)/'context'
            root.mkdir();target.mkdir()
            for name,content in [('README.md','Public documentation.'),('web.py','print("app")'),
                                 ('.env','not-for-publication'),('.git/config','private local config'),
                                 ('state/jobs.sqlite3','private job data'),('media/private.mp4','private video'),
                                 ('models/model.bin','private cache'),('docs/auth.json','private auth')]:
                p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(content)
            report=prepare_context(root,target)
            self.assertEqual(report['findings'],[])
            self.assertEqual(sorted(p.relative_to(target).as_posix() for p in target.rglob('*') if p.is_file()),
                             ['README.md','web.py'])

    def test_private_path_blocks_context_without_echoing_matched_value(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)/'source';target=Path(directory)/'context'
            root.mkdir();target.mkdir()
            private='/'+'home/'+'example-person/private'
            (root/'README.md').write_text(private)
            report=audit(root)
            self.assertEqual(len(report['findings']),1)
            self.assertNotIn(private,str(report))
            with self.assertRaisesRegex(ValueError,'Privacy check failed'):
                prepare_context(root,target)
            self.assertEqual(list(target.iterdir()),[])

    def test_file_symlink_is_not_copied_into_release(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)/'source';target=Path(directory)/'context'
            root.mkdir();target.mkdir()
            outside=Path(directory)/'private';outside.write_text('private runtime file')
            try:(root/'app.py').symlink_to(outside)
            except OSError:self.skipTest('File symlinks unavailable')
            with self.assertRaisesRegex(ValueError,'Privacy check failed'):
                prepare_context(root,target)


if __name__=='__main__':unittest.main()
