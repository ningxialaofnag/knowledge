import shutil, pathlib
out=[]
out.append('2026-12-27 2.0.72 Windows cleanup')
def sz(p):
    return p.stat().st_size if p.is_file() else sum(f.stat().st_size for f in p.rglob('*') if f.is_file() and not f.is_symlink())
for p in [pathlib.Path(r'C:\kb-root60\系统数据\update\backups\20261227-170138-661e06'), pathlib.Path(r'C:\Users\kevin\kbwin-2072')]:
    if p.exists():
        n=sz(p); shutil.rmtree(p); out.append(f'REMOVED {p} bytes={n} exists_after={p.exists()}')
    else:
        out.append(f'NOT_FOUND {p}')
b=pathlib.Path(r'C:\kb-root60\系统数据\update\backups')
out.append('BACKUPS_LEFT='+','.join(sorted(x.name for x in b.iterdir())) if b.exists() else 'BACKUPS_DIR_MISSING')
out.append('TEMP_EXISTS='+str(pathlib.Path(r'C:\Users\kevin\kbwin-2072').exists()))
pathlib.Path(r'\\Mac\Home\kbwin-2072\cleanup-windows.txt').write_text('\n'.join(out)+'\n',encoding='utf-8')
print('\n'.join(out))
