"""Release boundaries must exclude local state even when it exists beside code."""
import tempfile
import unittest
from pathlib import Path

from tools.privacy_check import audit
from tools.docker_release import prepare_context


class ReleaseTests(unittest.TestCase):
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
