EXISTING = ['src/api/users/user-search.ts', 'src/views/partials/user-search.ejs']

def integrate_contacts(name, source):
    def once(old, new):
        nonlocal source
        if new in source:
            if source.count(new) != 1:
                raise RuntimeError('Duplicate contact filter integration: ' + name)
            return
        if source.count(old) != 1:
            raise RuntimeError('Contact filter anchor differs; nothing forced: ' + name)
        source = source.replace(old, new, 1)

    if name.endswith('user-search.ts'):
        once("import type { Request } from 'express';", "import type { Request } from 'express';\nimport { applyContactFilter, parseContactFilter, ContactFilter } from './user-contact-filter';")
        once('export type UserSearch = { search: string; role: string };', 'export type UserSearch = { search: string; role: string; contacts?: ContactFilter };')
        once('return { search, role };', 'return { search, role, contacts: parseContactFilter(query.contacts) };')
        once('    if (filters.role) builder.andWhere', '    applyContactFilter(builder, filters.contacts);\n    if (filters.role) builder.andWhere')
        once("    if (filters.role) params.set('role', filters.role);", "    if (filters.role) params.set('role', filters.role);\n    if (filters.contacts) params.set('contacts', filters.contacts);")
    elif name.endswith('user-search.ejs'):
        once('<div class="form-group col-md-7">', '<div class="form-group col-md-5">')
        anchor='<div class="form-group col-md-2"><button type="submit"'
        added='''<div class="form-group col-md-2">
            <label for="user-search-contacts">Контакты</label>
            <select id="user-search-contacts" name="contacts" class="form-control" aria-describedby="user-contact-help">
                <option value="" <%= !filters.contacts ? 'selected' : '' %>>Все</option>
                <option value="yes" <%= filters.contacts === 'yes' ? 'selected' : '' %>>Есть контакты</option>
                <option value="no" <%= filters.contacts === 'no' ? 'selected' : '' %>>Нет контактов</option>
            </select>
        </div>
        '''+anchor
        once(anchor, added)
        once('    <% if (filters.search || filters.role) { %>', '''    <p id="user-contact-help" class="small text-muted">Контакты: телефон, мессенджеры или отдельный контактный email. Почта для входа не учитывается.</p>
    <% if (filters.search || filters.role || filters.contacts) { %>''')
    else:
        raise RuntimeError('Unexpected contact filter path')
    return source

def prepare(root):
    updates = {}
    for name, item in PAYLOAD.items():
        if hashlib.sha256(item['body'].encode()).hexdigest() != item['sha']:
            raise RuntimeError('Payload checksum mismatch')
        file = safe(root, name)
        before = file.read_text() if file.is_file() else None
        if before is not None and before != item['body']:
            raise RuntimeError('Existing contact filter module differs; nothing overwritten: ' + name)
        updates[name] = (before, item['body'])
    for name in EXISTING:
        file = safe(root, name)
        if not file.is_file():raise RuntimeError('Required admin search module missing: ' + name)
        before = file.read_text(); updates[name] = (before, integrate_contacts(name, before))
    # Verify that filtering precedes both total count and page retrieval.
    controller = safe(root, 'src/api/users/users.controller.ts').read_text()
    markers = ['applyUserSearch(builder, filters)', 'builder.getCount()', 'builder.getMany()']
    if any(controller.count(marker) != 1 for marker in markers):
        raise RuntimeError('Unknown users search pipeline; nothing changed')
    positions = [controller.index(marker) for marker in markers]
    if positions != sorted(positions):raise RuntimeError('Unexpected filter/count/page order')
    return updates
