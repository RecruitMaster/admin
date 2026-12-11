from pathlib import Path
import shutil,json,os
root=Path(__file__).resolve().parents[1]
source=Path(os.environ['ADMIN_SOURCE']).resolve()
fixture=root/'fixture'
fixture.mkdir(exist_ok=True)
shutil.copytree(source/'src',fixture/'src',dirs_exist_ok=True)
for name in ['package.json','package-lock.json','tsconfig.json']:
    if (source/name).exists():shutil.copy2(source/name,fixture/name)
if not (fixture/'node_modules').exists():(fixture/'node_modules').symlink_to(source/'node_modules',target_is_directory=True)
installer=(root/'admin-user-contacts-install.txt').read_text().split("<<'RM_ADMIN_CONTACTS'\n",1)[1].rsplit('\nRM_ADMIN_CONTACTS',1)[0]
ns={'__name__':'test'};exec(installer,ns)
updates=ns['prepare'](fixture)
assert len(updates)==6
for name,(_,after) in updates.items():
    file=fixture/name;file.parent.mkdir(parents=True,exist_ok=True);file.write_text(after)
assert all(a==b for a,b in ns['prepare'](fixture).values())
# An unrelated cumulative release survives the scoped integration byte-for-byte.
for name in ns['EXISTING']:
    original=updates[name][0]
    sentinel='\n'+('// preserved production additions' if name.endswith('.ts') else '<!-- preserved production additions -->')+'\n'
    assert ns['integrate_contacts'](name,original+sentinel)==updates[name][1]+sentinel
# Support the current tabbed card heading and the older activity heading.
card='src/views/recruiter-activity.ejs'
old=updates[card][0].replace('Журнал действий:', 'Карточка рекрутера:')
assert 'Карточка рекрутера:' in ns['integrate_contacts'](card,old)
# Fail closed on drift; no full-file replacements.
try:ns['integrate_contacts']('src/views/users.ejs',updates['src/views/users.ejs'][0].replace('<%= u.email %>','EMAIL_CHANGED'))
except RuntimeError:pass
else:raise AssertionError('Unknown email cell was accepted')
print('Scoped integration, idempotency and drift checks passed')
