# S-691：Windows 的 BM25 索引 mmap 阻断下一次重建

日期：2026-12-27 09:30（Asia/Shanghai）

基线：2.0.62（`c63866104`）。使用 Parallels `Windows 11` VM（Windows 11 ARM64
主机上的 x64 模拟环境），Python 3.12.10 AMD64；在 `C:\kb-win-test\np` 单独安装
numpy 2.3.5 做文件锁复现，未改系统 Python 和软件安装目录。

## 现象与复现

用 HEAD 的旧 `bm25_fast.py` 加载一份已保存的小索引：`load()` 固定
`np.load(..., mmap_mode='r')`；随后再对同一目录调用 `save()`，在 Windows
`os.replace(tmp, 旧 .npy)` 被拒绝：

```text
OLD_HEAD load_type= memmap
OLD_HEAD REBUILD_SAVE=FAIL PermissionError PermissionError(13, '拒绝访问。')
FIXED load_type= ndarray
FIXED REBUILD_SAVE=OK
```

旧/新模块对照脚本：`s691-bm25-windows-mmap-repro.py`；原始 Windows 输出：
`s691-bm25-windows-mmap-raw.txt`。另用同一 VM 的 Python 标准库 `mmap.mmap` 和
`numpy.load(..., mmap_mode='r')` 分别确认：映射打开时 `os.replace` 均
`PermissionError(13)`，映射关闭后（或内存加载时）成功。

## 根因

Windows 文件映射保持对目标文件的占用；`os.replace` 需要替换已有 `.npy`，无法
在映射仍打开时完成。BM25 的定时重建是在子进程里写临时文件、再覆盖父进程已
mmap 的旧索引；覆盖被拒导致构建子进程退出非零，父进程一直留在旧索引。修复前
在 `hybrid_search.build_via_subprocess()` 路径上就会出现“重建完成但保存失败”。

## 修法

`bm25_fast.py` 的索引读取按平台选择：

- Windows：`mmap_mode=None`，整块读入内存，加载后释放索引文件句柄；
- POSIX：保留 `mmap_mode='r'`，不增加常驻内存。

根 `bm25_fast.py` 修改后用 `kb-next/scripts/extract_kb_core.py --only bm25_fast.py`
重抽 `kb-next/src/kb_core/bm25.py`。回归
`kb-next/tests/product/test_bm25_windows_mmap_s691.py` 在 POSIX 上模拟 `os.name ==
'nt'`，断言加载数组不是 `np.memmap`、同目录再保存成功且检索分数不变。

## 边界

该证据验证的是真实 Windows 上的 numpy 索引加载/覆盖路径与库级回归；没有在
Windows 重新完成整套 2.0.63 安装或浏览器/GUI 流程。真正 x86-64 Windows、Windows 10
与完整日常 GUI 仍未验收，A-10 不关闭。
