import hashlib, json, os
from pathlib import Path
base=next(p for p in Path('C:/kb60').iterdir() if p.is_dir())
files=['app.py','upload_handler.py','fast_compile.py','night_worker.py','knot.py','doc_pipeline.py','config.py','CHANGELOG.md','README.md','README.en.md','docs/安装-Windows.md','kb-next/builtin/extensions.json','kb-next/pyproject.toml','kb-next/src/kb_core/__init__.py','kb-next/src/langbot/__init__.py','kb-next/src/langbot/pkg/product/version.py','kb-next/src/langbot/pkg/product/settings/legacy_projection.py','mac/KBShell','paddle_boot.py','windows/install_paths.py','windows/setup.py','windows/uninstall.py','windows/autostart.py','windows/build_zip.py','kb-next/tests/product/test_step12b_projection_data_root.py','kb-next/tests/product/test_windows_uninstall_no_setup_s706.py','hybrid_search.py','kb-next/src/kb_core/retrieval.py','templates/main.html','kb-next/tests/kb_core/test_retrieval_qa.py','kb-next/tests/product/test_search_excerpt_s708.py','kb-next/src/langbot/pkg/plugin/connector.py','kb-next/tests/product/test_plugin_runtime_debug_port_s710.py','kb-next/tests/product/test_windows_setup_python_arch_s711.py']
out={'base':str(base),'files':{}}
for f in files:
 p=base/f
 if not p.exists(): out['files'][f]={'exists':False}; continue
 h=hashlib.sha256(p.read_bytes()).hexdigest()
 out['files'][f]={'exists':True,'sha256':h,'size':p.stat().st_size}
meta=base/'.kb-release.json'
if meta.exists():
 out['release_meta']=json.loads(meta.read_text(encoding='utf-8'))
out['root_pointer']=(Path('C:/Users/kevin/AppData/Roaming')/'知识中枢'/'知识存储位置.txt').read_text(encoding='utf-8').strip()
Path(r'\\Mac\Home\kbwin-2072\installed-hashes-windows.json').write_text(json.dumps(out,ensure_ascii=False,indent=1),encoding='utf-8')
print('WROTE',len(files),'files')
