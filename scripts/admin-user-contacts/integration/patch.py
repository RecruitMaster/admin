import re

EXISTING = ['src/api/users/users.controller.ts', 'src/api/users/activity.ts',
            'src/views/users.ejs', 'src/views/recruiter-activity.ejs']

def integrate_contacts(name, source):
    def once(old, new):
        nonlocal source
        if new in source:
            if source.count(new) != 1:
                raise RuntimeError('Duplicate contact integration: ' + name)
            return
        if source.count(old) != 1:
            raise RuntimeError('Contact integration anchor differs; nothing forced: ' + name)
        source = source.replace(old, new, 1)

    if name.endswith('users.controller.ts'):
        once("import AppDataSource from '@/config/database';", "import AppDataSource from '@/config/database';\nimport { readAdminUserContacts } from './user-contacts';")
        once("res.render('users', {", "res.render('users', {\n            adminContactMap: await readAdminUserContacts(AppDataSource, users.map(user => user.id)),")
    elif name.endswith('activity.ts'):
        once("import AppDataSource from '@/config/database';", "import AppDataSource from '@/config/database';\nimport { readAdminUserContacts } from './user-contacts';")
        once("res.render('recruiter-activity', {", "res.render('recruiter-activity', {\n            adminContacts: (await readAdminUserContacts(AppDataSource, [id])).get(id),")
    elif name.endswith('/users.ejs'):
        header = '<th class="sorting" data-name="email">Email</th>'
        once(header, header + '\n<th data-admin-contacts>Контакты</th>')
        cell = '<td><%= u.email %></td>'
        once(cell, cell + '\n<td><%- include(\'partials/user-contacts\', { contacts: adminContactMap.get(u.id), showEmail: false }) %></td>')
        # Derive the empty-row span from the actual headers, preserving prior columns.
        heads = re.findall(r'<thead\b[^>]*>(.*?)</thead>', source, re.S)
        if len(heads) != 1:
            raise RuntimeError('Expected one users table header')
        columns = len(re.findall(r'<th\b', heads[0]))
        source = re.sub(r'(<td\s+colspan=")[0-9]+("[^>]*>\s*Ничего не найдено\.)',
                        lambda m: m[1] + str(columns) + m[2], source)
    elif name.endswith('/recruiter-activity.ejs'):
        marker = '<!-- admin-user-contacts-v1 -->'
        if marker not in source:
            pattern = r'(<h1\b[^>]*>[^\n]*?<%= recruiter\.name %></h1>)'
            if len(re.findall(pattern, source)) != 1:
                raise RuntimeError('Recruiter heading differs; nothing forced')
            source = re.sub(pattern, lambda m: m[1] + '\n' + marker + '\n<div class="card p-3 mb-3" aria-label="Контакты рекрутера"><%- include(\'partials/user-contacts\', { contacts: adminContacts, showEmail: true }) %></div>', source, count=1)
        elif source.count(marker) != 1 or 'contacts: adminContacts, showEmail: true' not in source:
            raise RuntimeError('Incomplete recruiter contact integration')
    else:
        raise RuntimeError('Unexpected integration file')
    return source

def prepare(root):
    updates = {}
    for name, item in PAYLOAD.items():
        if hashlib.sha256(item['body'].encode()).hexdigest() != item['sha']:
            raise RuntimeError('Payload checksum mismatch')
        file = safe(root, name)
        before = file.read_text() if file.is_file() else None
        if before is not None and before != item['body']:
            raise RuntimeError('Existing contact module differs; nothing overwritten: ' + name)
        updates[name] = (before, item['body'])
    for name in EXISTING:
        file = safe(root, name)
        if not file.is_file():
            raise RuntimeError('Required admin module missing: ' + name)
        before = file.read_text()
        updates[name] = (before, integrate_contacts(name, before))
    return updates
