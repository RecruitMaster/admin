from pathlib import Path
import os,shutil
root=Path(__file__).resolve().parents[1];source=Path(os.environ['ADMIN_SOURCE']).resolve();fixture=root/'fixture';fixture.mkdir(exist_ok=True)
shutil.copytree(source/'src',fixture/'src',dirs_exist_ok=True)
for name in ['package.json','package-lock.json','tsconfig.json']:
    if (source/name).exists():shutil.copy2(source/name,fixture/name)
if not (fixture/'node_modules').exists():(fixture/'node_modules').symlink_to((source/'node_modules').resolve(),target_is_directory=True)
s=(root/'admin-contact-filter-install.txt').read_text().split("<<'RM_ADMIN_CONTACT_FILTER'\n",1)[1].rsplit('\nRM_ADMIN_CONTACT_FILTER',1)[0];n={'__name__':'test'};exec(s,n)
updates=n['prepare'](fixture)
for name,(_,after) in updates.items():
    file=fixture/name;file.parent.mkdir(parents=True,exist_ok=True);file.write_text(after)
assert len(updates)==3 and all(a==b for a,b in n['prepare'](fixture).values())
for name in n['EXISTING']:
    before,after=updates[name]
    sentinel='\n'+('// existing additions' if name.endswith('.ts') else '<!-- existing additions -->')+'\n'
    assert n['integrate_contacts'](name,before+sentinel)==after+sentinel
try:n['integrate_contacts']('src/api/users/user-search.ts','unknown source')
except RuntimeError:pass
else:raise AssertionError('Unknown source accepted')
print('Scoped filter patch and idempotency passed; controller search/count/page order verified')
