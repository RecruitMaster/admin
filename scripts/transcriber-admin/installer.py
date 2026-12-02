"""Scoped, offline admin dashboard installer. Embedded by build.py."""
import fcntl, hashlib, json, os, shutil, signal, stat, subprocess, sys, tempfile, time
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

PAYLOAD = {}
RELEASE = 'transcriber-admin-v2'
INTEGRATOR = '// Add two well-defined integration points without executing application code.\n// All other bytes, custom routes, imports and sidebar entries remain unchanged.\n\'use strict\';\nconst fs = require(\'node:fs\');\nconst path = require(\'node:path\');\nfunction fail(message) {\n    throw new Error(message);\n}\nfunction router(source, ts) {\n    const file = ts.createSourceFile(\'index.ts\', source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TS);\n    if (file.parseDiagnostics.length) fail(\'Router TypeScript has syntax errors\');\n    const imports = file.statements.filter(ts.isImportDeclaration);\n    const names = new Set();\n    const visit = (n) => {\n        if (ts.isIdentifier(n)) names.add(n.text);\n        ts.forEachChild(n, visit);\n    };\n    visit(file);\n    const defaultExport = file.statements.filter((n) => ts.isExportAssignment(n) && !n.isExportEquals);\n    if (defaultExport.length !== 1 || !ts.isIdentifier(defaultExport[0].expression))\n        fail(\'Expected one exported Express router identifier\');\n    const target = defaultExport[0].expression.text;\n    let guard, routerFactory, expressName;\n    const transcriberImports = [];\n    for (const item of imports) {\n        if (!ts.isStringLiteral(item.moduleSpecifier)) continue;\n        const module = item.moduleSpecifier.text;\n        const bindings = item.importClause?.namedBindings;\n        if (module === \'express\') {\n            expressName = item.importClause?.name?.text;\n            if (bindings && ts.isNamespaceImport(bindings)) expressName = bindings.name.text;\n            if (bindings && ts.isNamedImports(bindings))\n                for (const element of bindings.elements)\n                    if ((element.propertyName || element.name).text === \'Router\') routerFactory = element.name.text;\n        }\n        if (\n            [\'@/api/auth/auth.middleware\', \'./auth/auth.middleware\'].includes(module) &&\n            bindings &&\n            ts.isNamedImports(bindings)\n        )\n            for (const element of bindings.elements)\n                if ((element.propertyName || element.name).text === \'checkSessionAndSetUser\') guard = element.name.text;\n        if ([\'./transcriber/route\', \'@/api/transcriber/route\'].includes(module)) {\n            if (!item.importClause?.name || item.importClause.isTypeOnly)\n                fail(\'Transcriber import must be a default runtime import\');\n            transcriberImports.push(item.importClause.name.text);\n        }\n    }\n    if (!guard) fail(\'Expected the existing authenticated session guard import\');\n    const declarations = file.statements\n        .filter(ts.isVariableStatement)\n        .flatMap((n) => [...n.declarationList.declarations]);\n    const declaration = declarations.filter((n) => ts.isIdentifier(n.name) && n.name.text === target);\n    const call = declaration[0]?.initializer;\n    const factory =\n        call &&\n        ts.isCallExpression(call) &&\n        ((ts.isIdentifier(call.expression) && call.expression.text === routerFactory) ||\n            (ts.isPropertyAccessExpression(call.expression) &&\n                ts.isIdentifier(call.expression.expression) &&\n                call.expression.expression.text === expressName &&\n                call.expression.name.text === \'Router\'));\n    if (declaration.length !== 1 || !factory) fail(\'Exported object is not an unambiguous Express Router\');\n    if (transcriberImports.length > 1) fail(\'Duplicate Transcriber imports\');\n    let alias = transcriberImports[0] || \'transcriber\';\n    if (!transcriberImports.length)\n        for (let suffix = 0; names.has(alias); suffix++) alias = \'transcriberBudgetRouter\' + (suffix || \'\');\n    const mounts = file.statements\n        .filter(ts.isExpressionStatement)\n        .map((n) => n.expression)\n        .filter(\n            (n) =>\n                ts.isCallExpression(n) &&\n                ts.isPropertyAccessExpression(n.expression) &&\n                ts.isIdentifier(n.expression.expression) &&\n                n.expression.expression.text === target &&\n                n.expression.name.text === \'use\' &&\n                n.arguments[0] &&\n                ts.isStringLiteralLike(n.arguments[0]) &&\n                [\'/settings/transcriber\', \'/settings/transcriber/\'].includes(n.arguments[0].text),\n        );\n    if (mounts.length > 1) fail(\'Duplicate /settings/transcriber route mounts\');\n    if (mounts.length) {\n        const args = mounts[0].arguments;\n        const guardAt = args.findIndex((n) => ts.isIdentifier(n) && n.text === guard);\n        const handlerAt = args.findIndex((n) => ts.isIdentifier(n) && n.text === alias);\n        if (!transcriberImports.length || args.length !== 3 || guardAt !== 1 || handlerAt !== 2)\n            fail(\'/settings/transcriber is already used by another or unguarded handler\');\n        return source;\n    }\n    const eol = source.includes(\'\\r\\n\') ? \'\\r\\n\' : \'\\n\';\n    const settingsMount = file.statements.find((n) => ts.isExpressionStatement(n) && ts.isCallExpression(n.expression) && ts.isPropertyAccessExpression(n.expression.expression) && ts.isIdentifier(n.expression.expression.expression) && n.expression.expression.expression.text === target && n.expression.expression.name.text === \'use\' && n.expression.arguments[0] && ts.isStringLiteralLike(n.expression.arguments[0]) && n.expression.arguments[0].text === \'/settings\');\n    const edits = [\n        { at: (settingsMount || defaultExport[0]).getStart(file), value: `${target}.use(\'/settings/transcriber\', ${guard}, ${alias});${eol}` },\n    ];\n    if (!transcriberImports.length) {\n        const last = imports.filter((item) => item.end <= declaration[0].getStart(file)).at(-1);\n        if (!last) fail(\'Router has no imports\');\n        const lineEnd = source.indexOf(\'\\n\', last.end);\n        const tail = source.slice(last.end, lineEnd < 0 ? source.length : lineEnd);\n        // Minified files can have executable statements on the import\'s line.\n        // Keep the new import before those statements in CommonJS output, while\n        // preserving ordinary trailing comments on formatted import lines.\n        const trailingOnly = /^[\\t ]*(?:\\/\\/[^\\r\\n]*|\\/\\*.*?\\*\\/[\\t ]*)?\\r?$/.test(tail) && !tail.includes(\'@ts-\');\n        const at = lineEnd >= 0 && trailingOnly ? lineEnd + 1 : last.end;\n        edits.push({ at, value: (at === last.end ? eol : \'\') + `import ${alias} from \'./transcriber/route\';${eol}` });\n    }\n    for (const edit of edits.sort((a, b) => b.at - a.at))\n        source = source.slice(0, edit.at) + edit.value + source.slice(edit.at);\n    const parsed = ts.createSourceFile(\'index.ts\', source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TS);\n    if (parsed.parseDiagnostics.length) fail(\'Generated router failed syntax validation\');\n    return source;\n}\nfunction attrs(tag) {\n    return Object.fromEntries(\n        [...tag.matchAll(/([\\w:-]+)\\s*=\\s*(?:"([^"]*)"|\'([^\']*)\')/g)].map((m) => [m[1].toLowerCase(), m[2] ?? m[3]]),\n    );\n}\nfunction sidebar(source, ejs) {\n    try {\n        ejs.compile(source, { filename: \'sidebar.ejs\' });\n    } catch {\n        fail(\'Sidebar EJS has syntax errors\');\n    }\n    const tokens = [\n        ...source.matchAll(/<%[\\s\\S]*?%>|<!--[\\s\\S]*?-->|<\\/?[a-z][\\w:-]*\\b(?:[^>"\']|"[^"]*"|\'[^\']*\')*>/gi),\n    ];\n    const stack = [],\n        candidates = [];\n    for (const token of tokens) {\n        if (/^<%|^<!--/.test(token[0])) continue;\n        if (/^<ul\\b/i.test(token[0])) {\n            const a = attrs(token[0]),\n                classes = (a.class || \'\').split(/\\s+/);\n            stack.push({\n                start: token.index,\n                target: a.id === \'accordionSidebar\' || (classes.includes(\'sidebar\') && classes.includes(\'navbar-nav\')),\n            });\n        } else if (/^<\\/ul\\s*>/i.test(token[0])) {\n            const open = stack.pop();\n            if (!open) fail(\'Sidebar list tags are unbalanced\');\n            if (open.target) candidates.push({ start: open.start, end: token.index });\n        }\n    }\n    if (stack.length || candidates.length !== 1) fail(\'Expected one balanced sidebar navigation list\');\n    const area = candidates[0],\n        content = source.slice(area.start, area.end);\n    const anchors = tokens.filter(\n        (t) =>\n            t.index >= area.start &&\n            t.index < area.end &&\n            /^<a\\b/i.test(t[0]) &&\n            [\'/settings/transcriber\', \'/settings/transcriber/\'].includes(attrs(t[0]).href),\n    );\n    const dynamicEntry = [...content.matchAll(/<%(?!#)[\\s\\S]*?%>/g)].some((m) =>\n        /(?:\\burl|["\']url["\'])\\s*:\\s*([\'"])\\/settings\\/transcriber\\/?\\1/.test(m[0]),\n    );\n    if (anchors.length > 1) fail(\'Duplicate Transcriber navigation links\');\n    if (anchors.length || dynamicEntry) return source;\n    const eol = source.includes(\'\\r\\n\') ? \'\\r\\n\' : \'\\n\';\n    const link = `<li class="nav-item"><a class="nav-link" href="/settings/transcriber"><i class="fas fa-microphone"></i><span>AI-транскрибатор</span></a></li>`;\n    const after = source.slice(0, area.end) + \'    \' + link + eol + source.slice(area.end);\n    try {\n        ejs.compile(after, { filename: \'sidebar.ejs\' });\n    } catch {\n        fail(\'Generated sidebar failed EJS syntax validation\');\n    }\n    return after;\n}\nmodule.exports = { router, sidebar };\nif (require.main === module) {\n    try {\n        const root = process.argv[2],\n            data = JSON.parse(fs.readFileSync(0, \'utf8\'));\n        if (typeof data.source !== \'string\') fail(\'Missing source\');\n        let source;\n        if (data.kind === \'router\')\n            source = router(data.source, require(path.join(root, \'node_modules/typescript/lib/typescript.js\')));\n        else if (data.kind === \'sidebar\') source = sidebar(data.source, require(path.join(root, \'node_modules/ejs\')));\n        else fail(\'Unknown integration point\');\n        process.stdout.write(JSON.stringify({ source }));\n    } catch (e) {\n        process.stdout.write(JSON.stringify({ error: e.message }));\n        process.exitCode = 1;\n    }\n}\n'
BUILD = 'tsc && tsc-alias && rm -rf dist/views && cp -r src/views dist/views'
INTEGRATIONS = {'src/api/index.ts': 'router', 'src/views/partials/sidebar.ejs': 'sidebar'}
# Only the immutable v1 controller may be replaced by this hotfix.
UPGRADE_SHA256 = {
    'src/api/transcriber/controller.ts': {'40f36b3b896cd49e98e413cafa412989c1b73102b6f14bd916e710e13b139e4b'},
}
EXPECTED = {
    'src/api/index.ts', 'src/views/partials/sidebar.ejs',
    'src/api/transcriber/budget.service.ts', 'src/api/transcriber/budget-values.ts',
    'src/api/transcriber/controller.ts', 'src/api/transcriber/route.ts',
    'src/views/settings-transcriber.ejs',
}

def run(args, **kw):
    return subprocess.run(args, check=True, **kw)

def safe(file):
    if any(p.is_symlink() for p in [file, *file.parents]):
        raise RuntimeError('Symlink target refused: ' + str(file))

def identity():
    try:
        rows = json.loads(run(['pm2', 'jlist'], capture_output=True, text=True, timeout=20).stdout)
    except Exception:
        raise RuntimeError('Unable to identify the existing PM2 admin application') from None
    found = []
    for row in rows:
        env = row.get('pm2_env', {})
        root = Path(env.get('pm_cwd', '/nonexistent'))
        if not (root/'src/api/index.ts').is_file() or not (root/'src/views/partials/sidebar.ejs').is_file():
            continue
        safe(root/'package.json')
        package = json.loads((root/'package.json').read_text())
        if not all(x in package.get('dependencies', {}) for x in ['express', 'typeorm', 'ejs']):
            continue
        if not row.get('pid') or Path('/proc/' + str(row['pid'])).stat().st_uid != 0:
            raise RuntimeError('Expected the existing root-run admin process')
        scripts = package.get('scripts', {})
        if scripts.get('build') != BUILD:
            raise RuntimeError('Unrecognized admin build command; nothing changed')
        found.append({'root': str(root.resolve()), 'id': row['pm_id'], 'name': row['name'],
                      'status': env.get('status'), 'uptime': env.get('pm_uptime')})
    if len(found) != 1 or found[0]['status'] != 'online':
        raise RuntimeError('Expected exactly one online PM2 admin application')
    return found[0]

def integrate(root, name, before):
    if name not in INTEGRATIONS or not isinstance(before, str):
        raise RuntimeError('Missing integration source: ' + name)
    with tempfile.TemporaryDirectory(prefix='rm-transcriber-integrator-') as temp:
        helper = Path(temp)/'integrate.cjs'
        helper.write_text(INTEGRATOR)
        result = subprocess.run(['node', str(helper), str(root)],
                                input=json.dumps({'kind': INTEGRATIONS[name], 'source': before}),
                                capture_output=True, text=True, timeout=30)
        try:
            data = json.loads(result.stdout)
        except Exception:
            raise RuntimeError(name + ': integration helper failed; nothing changed') from None
        if result.returncode != 0 or 'error' in data:
            raise RuntimeError(name + ': ' + str(data.get('error', 'integration failed')))
        if not isinstance(data.get('source'), str):
            raise RuntimeError(name + ': invalid integration result')
        return data['source']

def changes(root):
    if set(PAYLOAD) != EXPECTED:
        raise RuntimeError('Incomplete or unexpected installer payload')
    result = {}
    for name, body in PAYLOAD.items():
        target = root/name
        safe(target)
        before = target.read_text() if target.is_file() else None
        if name in INTEGRATIONS:
            after = integrate(root, name, before)
        else:
            after = body
            if before is not None and before != after:
                digest = hashlib.sha256(target.read_bytes()).hexdigest()
                if digest not in UPGRADE_SHA256.get(name, set()):
                    raise RuntimeError('Existing dashboard file differs: ' + name)
        result[name] = (before, after)
    return result

def write(file, body, attrs=None):
    safe(file)
    file.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=file.parent, prefix='.' + file.name)
    try:
        with os.fdopen(fd, 'w') as stream:
            if attrs:
                os.fchmod(stream.fileno(), stat.S_IMODE(attrs.st_mode))
                os.fchown(stream.fileno(), attrs.st_uid, attrs.st_gid)
            else:
                os.fchmod(stream.fileno(), 0o644)
            stream.write(body)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, file)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

def health(installed=False):
    for attempt in range(10):
        try:
            paths = ['/auth/login'] + (['/settings/transcriber'] if installed else [])
            for path in paths:
                request = Request('https://admin.recruitmaster.net' + path,
                                  headers={'Cache-Control': 'no-cache', 'Accept': 'text/html'})
                try:
                    with urlopen(request, timeout=4) as response:
                        if response.status != 200:
                            raise RuntimeError('Login check failed')
                        if path != '/auth/login' and '/auth/login' not in response.url:
                            raise RuntimeError('Protected page accepted an unauthenticated request')
                except HTTPError as error:
                    if not (path != '/auth/login' and error.code == 403):
                        raise
            return
        except Exception:
            if attempt == 9:
                raise RuntimeError('Admin login or protected-route health check failed') from None
            time.sleep(1)

def fingerprint(root):
    result = {}
    source = root/'src'
    safe(source)
    for file in source.rglob('*'):
        safe(file)
        if file.is_file():
            result[str(file.relative_to(root))] = hashlib.sha256(file.read_bytes()).hexdigest()
    for file in [root/'package.json', *root.glob('tsconfig*.json')]:
        safe(file)
        result[str(file.relative_to(root))] = hashlib.sha256(file.read_bytes()).hexdigest()
    return result

def main():
    if sys.argv[1:] not in [[], ['--check']]:
        raise RuntimeError('Usage: installer [--check]')
    if os.geteuid() != 0:
        raise RuntimeError('Run as root')
    for sig in [signal.SIGINT, signal.SIGTERM, signal.SIGHUP]:
        signal.signal(sig, lambda *_: (_ for _ in ()).throw(RuntimeError('Interrupted')))
    lock = open('/run/recruitmaster-admin-transcriber-install.lock', 'a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    app = identity()
    root = Path(app['root'])
    safe(root/'dist')
    if not (root/'dist/index.js').is_file():
        raise RuntimeError('Existing admin build required')
    updates = changes(root)
    health()
    if sys.argv[1:] == ['--check']:
        print('Preflight OK: admin sources compatible. No changes or restarts.')
        return
    if all(before == after for before, after in updates.values()) and (root/'dist'/('.' + RELEASE)).is_file():
        health(True)
        print('Already installed: ' + RELEASE)
        return
    before_tree = fingerprint(root)
    stage = Path(tempfile.mkdtemp(prefix='.admin-transcriber-build-', dir=root.parent))
    backup = None
    touched = False
    moved = False
    originals = {}
    try:
        shutil.copytree(root/'src', stage/'src')
        for file in [root/'package.json', *root.glob('tsconfig*.json')]:
            shutil.copy2(file, stage/file.name)
        (stage/'node_modules').symlink_to(root/'node_modules', target_is_directory=True)
        for name, (_, after) in updates.items():
            write(stage/name, after)
        run(['npm', '--ignore-scripts', 'run', 'build'], cwd=stage, timeout=600)
        for name in ['index.js', 'api/index.js', 'api/transcriber/route.js',
                     'api/transcriber/controller.js', 'api/transcriber/budget.service.js',
                     'api/transcriber/budget-values.js', 'views/settings-transcriber.ejs']:
            if not (stage/'dist'/name).is_file():
                raise RuntimeError('Staged admin build incomplete')
        (stage/'dist'/('.' + RELEASE)).write_text('v1\n')
        for file in [stage/'dist', *(stage/'dist').rglob('*')]:
            file.chmod(0o755 if file.is_dir() else 0o644)
        if identity() != app or fingerprint(root) != before_tree:
            raise RuntimeError('Admin source or process changed during build; nothing published')
        backup = Path(tempfile.mkdtemp(prefix='.before-admin-transcriber-', dir=root.parent))
        backup.chmod(0o700)
        originals = {name: ((root/name).stat() if (root/name).exists() else None) for name in updates}
        for name, (before, _) in updates.items():
            if before is not None:
                write(backup/'source'/name, before)
        (backup/'manifest.json').write_text(json.dumps({'release': RELEASE, 'paths': list(updates),
                                                     'newPaths': [name for name, (before, _) in updates.items() if before is None]}, indent=2))
        touched = True
        for name, (_, after) in updates.items():
            write(root/name, after, originals[name])
        (root/'dist').rename(backup/'dist')
        moved = True
        (stage/'dist').rename(root/'dist')
        run(['pm2', 'restart', str(app['id'])], capture_output=True, timeout=45)
        health(True)
        print('Installed: ' + RELEASE + '. Open https://admin.recruitmaster.net/settings/transcriber')
        print('Limits, users, recordings, ledger, ATS backend and OpenAI unchanged. Only admin restarted.')
        print('Backup: ' + str(backup))
    except BaseException:
        if touched:
            for name, (before, _) in updates.items():
                if before is None:
                    (root/name).unlink(missing_ok=True)
                else:
                    write(root/name, before, originals[name])
        if moved:
            if (root/'dist').exists():
                shutil.rmtree(root/'dist')
            (backup/'dist').rename(root/'dist')
            run(['pm2', 'restart', str(app['id'])], capture_output=True, timeout=45)
            health()
            print('Previous admin restored. Backup: ' + str(backup), file=sys.stderr)
        raise
    finally:
        shutil.rmtree(stage, ignore_errors=True)

if __name__ == '__main__':
    try:
        main()
    except subprocess.CalledProcessError:
        print('Admin transcriber installation stopped: a build or process command failed; see the preceding output.', file=sys.stderr)
        sys.exit(1)
    except Exception as error:
        print('Admin transcriber installation stopped: ' + str(error), file=sys.stderr)
        sys.exit(1)
