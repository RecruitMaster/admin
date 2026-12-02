"""Regression checks use temporary dashboards and mocked PM2; never production."""
import importlib.util, json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

folder = Path(__file__).resolve().parent
root = folder.parents[1]
spec = importlib.util.spec_from_file_location('installer', folder/'installer.py')
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)

def baseline(name):
    return subprocess.check_output(['git', 'show', 'c050a02:' + name], cwd=root, text=True)

class IntegrationTests(unittest.TestCase):
    def test_composed_router_preserves_features_and_order(self):
        before = baseline('src/api/index.ts').replace("const router: Router = Router();", "const router: Router = Router();\n// custom deployment feature")
        before = before.replace('export default router;', "router.use('/vacancies', checkSessionAndSetUser, vacancies);\nrouter.use('/seo', checkSessionAndSetUser, seo);\nexport default router;")
        after = installer.integrate(root, 'src/api/index.ts', before)
        self.assertIn("router.use('/settings/transcriber', checkSessionAndSetUser, transcriber);", after)
        self.assertLess(after.index("router.use('/settings/transcriber'"), after.index("router.use('/settings',"))
        self.assertIn("router.use('/seo', checkSessionAndSetUser, seo);", after)
        self.assertIn("router.use('/vacancies', checkSessionAndSetUser, vacancies);", after)
        self.assertIn('// custom deployment feature', after)
        removed = after.replace("import transcriber from './transcriber/route';\n", '').replace("router.use('/settings/transcriber', checkSessionAndSetUser, transcriber);\n", '')
        self.assertEqual(removed, before)
        self.assertEqual(installer.integrate(root, 'src/api/index.ts', after), after)

    def test_renamed_minified_router_and_guard(self):
        before = "import {Router as Factory} from 'express';import {checkSessionAndSetUser as guard} from './auth/auth.middleware';const r=Factory();r.get('/main',()=>{});export default r;"
        after = installer.integrate(root, 'src/api/index.ts', before)
        self.assertIn("r.use('/settings/transcriber', guard, transcriber);", after)
        self.assertEqual(installer.integrate(root, 'src/api/index.ts', after), after)

    def test_reject_conflicting_or_unguarded_routes(self):
        for route in ["router.use('/settings/transcriber', other);", "router.use('/settings/transcriber', checkSessionAndSetUser, other);", "router.use('/settings/transcriber', checkSessionAndSetUser, transcriber, other);"]:
            source = baseline('src/api/index.ts').replace('export default router;', route+'\nexport default router;')
            with self.assertRaises(RuntimeError):
                installer.integrate(root, 'src/api/index.ts', source)

    def test_composed_sidebar_preserved_and_idempotent(self):
        before = baseline('src/views/partials/sidebar.ejs').replace('</ul>', '<li><a href="/seo">SEO</a></li><li><a href="/vacancies">Вакансии</a></li></ul>')
        after = installer.integrate(root, 'src/views/partials/sidebar.ejs', before)
        self.assertIn('href="/settings/transcriber"', after)
        self.assertIn('AI-транскрибатор', after)
        self.assertIn('<a href="/seo">SEO</a>', after)
        self.assertIn('<a href="/vacancies">Вакансии</a>', after)
        self.assertEqual(installer.integrate(root, 'src/views/partials/sidebar.ejs', after), after)

    def test_reject_ambiguous_or_broken_sidebar(self):
        source = baseline('src/views/partials/sidebar.ejs')
        for bad in [source+source, source.replace('</ul>', ''), '<% invalid ?? ; %>'+source]:
            with self.assertRaises(RuntimeError):
                installer.integrate(root, 'src/views/partials/sidebar.ejs', bad)

class InstallTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='admin-installer-test-')
        self.addCleanup(self.temp.cleanup)
        self.app = Path(self.temp.name)/'admin'
        for name in ['src/api/index.ts', 'src/views/partials/sidebar.ejs']:
            file = self.app/name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(baseline(name))
        (self.app/'src/keep.ts').write_text('// keep custom code\n')
        (self.app/'package.json').write_text(json.dumps({'scripts': {'build': installer.BUILD}}))
        (self.app/'tsconfig.json').write_text('{}')
        (self.app/'dist').mkdir()
        (self.app/'dist/index.js').write_text('old build\n')
        (self.app/'node_modules').symlink_to(root/'node_modules', target_is_directory=True)
        self.lock_file = tempfile.TemporaryFile('w+')
        self.addCleanup(self.lock_file.close)
        self.payload = {name: ('integration' if name in installer.INTEGRATIONS else '// synthetic staged file\n') for name in installer.EXPECTED}
        self.payload['src/views/settings-transcriber.ejs'] = '<h1>settings</h1>'
        self.calls = []
        self.fail_restart = False
        self.mutate_during_build = False
        self.state = {'root': str(self.app), 'id': 12, 'name': 'rm-admin', 'status': 'online', 'uptime': 1}
        self.patches = [
            mock.patch.object(installer, 'PAYLOAD', self.payload),
            mock.patch.object(installer, 'identity', return_value=self.state),
            mock.patch.object(installer, 'health'),
            mock.patch.object(installer, 'run', side_effect=self.fake_run),
            mock.patch.object(installer.os, 'geteuid', return_value=0),
            mock.patch.object(installer, 'open', return_value=self.lock_file, create=True),
            mock.patch.object(installer.signal, 'signal'),
        ]
        for patch in self.patches:
            patch.start()
            self.addCleanup(patch.stop)

    def fake_run(self, args, **kw):
        self.calls.append(args)
        if args[:3] == ['npm', '--ignore-scripts', 'run']:
            stage = Path(kw['cwd'])
            for name in ['index.js', 'api/index.js', 'api/transcriber/route.js', 'api/transcriber/controller.js', 'api/transcriber/budget.service.js', 'api/transcriber/budget-values.js', 'views/settings-transcriber.ejs']:
                file = stage/'dist'/name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text('new build\n')
            if self.mutate_during_build:
                (self.app/'src/keep.ts').write_text('// concurrent change\n')
        elif args[:2] == ['pm2', 'restart'] and self.fail_restart:
            self.fail_restart = False
            raise RuntimeError('restart test failure')
        return subprocess.CompletedProcess(args, 0)

    def invoke(self, check=False):
        with mock.patch.object(sys, 'argv', ['installer']+(['--check'] if check else [])):
            installer.main()

    def test_check_does_not_modify_or_restart(self):
        original = installer.fingerprint(self.app)
        self.invoke(True)
        self.assertEqual(installer.fingerprint(self.app), original)
        self.assertEqual(self.calls, [])
        self.assertEqual((self.app/'dist/index.js').read_text(), 'old build\n')

    def test_publish_backup_and_no_other_process_restart(self):
        self.invoke()
        self.assertEqual((self.app/'dist/index.js').read_text(), 'new build\n')
        self.assertEqual((self.app/'src/keep.ts').read_text(), '// keep custom code\n')
        self.assertEqual([c for c in self.calls if c[:1] == ['pm2']], [['pm2', 'restart', '12']])
        backups = list(self.app.parent.glob('.before-admin-transcriber-*'))
        self.assertEqual(len(backups), 1)
        self.assertEqual((backups[0]/'dist/index.js').read_text(), 'old build\n')
        self.assertEqual((backups[0].stat().st_mode & 0o777), 0o700)
        self.calls.clear()
        self.invoke()
        self.assertEqual(self.calls, [])

    def test_restart_failure_restores_source_and_build(self):
        original = installer.fingerprint(self.app)
        self.fail_restart = True
        with self.assertRaisesRegex(RuntimeError, 'restart test failure'):
            self.invoke()
        self.assertEqual(installer.fingerprint(self.app), original)
        self.assertEqual((self.app/'dist/index.js').read_text(), 'old build\n')
        self.assertEqual([c for c in self.calls if c[:1] == ['pm2']], [['pm2', 'restart', '12'], ['pm2', 'restart', '12']])

    def test_source_changes_during_build_prevent_publication(self):
        self.mutate_during_build = True
        with self.assertRaisesRegex(RuntimeError, 'changed during build'):
            self.invoke()
        self.assertEqual((self.app/'dist/index.js').read_text(), 'old build\n')
        self.assertEqual((self.app/'src/keep.ts').read_text(), '// concurrent change\n')
        self.assertFalse(any(c[:1] == ['pm2'] for c in self.calls))

    def test_exact_v1_controller_upgrade_and_check_only(self):
        for name, body in self.payload.items():
            file = self.app/name
            file.parent.mkdir(parents=True, exist_ok=True)
            if name in installer.INTEGRATIONS or name == 'src/api/transcriber/controller.ts':
                file.write_bytes(subprocess.check_output(['git', 'show', '21598d789f3a12bb9819b40b7de970ee8d0a3a37:' + name], cwd=root))
            else:
                file.write_text(body)
        controller = self.app/'src/api/transcriber/controller.ts'
        self.payload['src/api/transcriber/controller.ts'] = (root/'src/api/transcriber/controller.ts').read_text()
        self.assertIn("res.set('Referrer-Policy', 'same-origin');", self.payload['src/api/transcriber/controller.ts'])
        (self.app/'dist/.transcriber-admin-v1').write_text('v1\n')
        before = installer.fingerprint(self.app)
        self.invoke(True)
        self.assertEqual(installer.fingerprint(self.app), before)
        self.assertEqual(self.calls, [])
        changes = installer.changes(self.app)
        self.assertEqual([name for name, (old, new) in changes.items() if old != new], ['src/api/transcriber/controller.ts'])
        self.invoke()
        self.assertEqual(controller.read_text(), self.payload['src/api/transcriber/controller.ts'])
        self.assertTrue((self.app/'dist/.transcriber-admin-v2').is_file())
        self.calls.clear()
        self.invoke()
        self.assertEqual(self.calls, [])

    def test_modified_v1_controller_upgrade_is_refused(self):
        file = self.app/'src/api/transcriber/controller.ts'
        file.parent.mkdir(parents=True, exist_ok=True)
        old = subprocess.check_output(['git', 'show', '21598d789f3a12bb9819b40b7de970ee8d0a3a37:src/api/transcriber/controller.ts'], cwd=root)
        file.write_bytes(old + b'\n// unreviewed local change\n')
        with self.assertRaisesRegex(RuntimeError, 'Existing dashboard file differs'):
            self.invoke(True)
        self.assertEqual(file.read_bytes(), old + b'\n// unreviewed local change\n')
        self.assertEqual(self.calls, [])

    def test_unreviewed_newfile_collision_is_not_overwritten(self):
        file = self.app/'src/api/transcriber/controller.ts'
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text('deployed custom controller\n')
        with self.assertRaisesRegex(RuntimeError, 'Existing dashboard file differs'):
            self.invoke(True)
        self.assertEqual(file.read_text(), 'deployed custom controller\n')
        self.assertEqual(self.calls, [])

if __name__ == '__main__':
    unittest.main(verbosity=2)
