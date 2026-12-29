#!/usr/bin/env python3
"""OCR 引擎 - 处理扫描件PDF/图片型Word"""
import os, sys, tempfile, shutil, signal, threading, time
import platform
os.environ['FLAGS_use_mkldnn'] = '0'
os.environ['FLAGS_enable_pir_api'] = '0'
os.environ.setdefault('OMP_NUM_THREADS', os.environ.get('OCR_THREADS', '6'))

# paddle/paddlex 的缓存目录必须在 import paddle **之前**钉死：cron 下 HOME 取自
# passwd 而目录可能不存在，paddle 会退到不可写的 /tmp/.cache/paddle，一次导入失败
# 就把整个进程的 OCR 打到永久半初始化（ADR-64 有完整事故链与实测复现）。
# 逻辑统一在 paddle_boot.py（它不 import 项目内任何模块），这里只负责先调用它。
import paddle_boot  # noqa: E402  —— 必须早于任何 paddle/paddleocr 导入
import plat  # noqa: E402  平台判定：macOS 走系统 Vision，不用 paddle

_PADDLE_CACHE = os.environ.get('PADDLE_HOME') or ''
import warnings
warnings.filterwarnings('ignore')

import rag_utils as ru

_ocr = None
# SIGALRM / alarm 只在 POSIX 有；Windows 上直接引用会 AttributeError，
# 导致扫描件 OCR 整份失败。没有闹钟时退回「每页前后看时间」的软超时。
_HAS_ALARM = hasattr(signal, 'SIGALRM') and hasattr(signal, 'alarm')
# 实测(i3-N305, PP-OCRv6_medium): 1 线程≈100s/页 → 6 线程≈43s/页，8 线程无增益。
# OCR 慢的真因是线程数被钉死在 1，不是模型太重。
THREADS = int(os.environ.get('OCR_THREADS', '6'))
# det 阶段会把长边统一缩到 960，所以 200dpi 与 150dpi 的最终识别分辨率一样，
# 但 150dpi 省掉约一半解码/缩放开销 => 再快约 25%，精度无损。
OCR_DPI = int(os.environ.get('RAG_OCR_DPI', '150'))


def ocr_backend():
    """扫描件 OCR 用哪个引擎。

    macOS   → Vision（ocr_mac.py，系统自带，不依赖 paddle）
    Linux aarch64/arm64 → RapidOCR（ONNX Runtime）。飞牛 ARM 版实测：
        paddlepaddle 3.2.2 加载模型时 SIGSEGV（SaveOrLoadPirParameters），
        3.1.1 模型能加载但 predict 时 SIGSEGV；RapidOCR 1.4.4 用已有
        onnxruntime，0.1s 加载模型、单页 0.8s 识别，稳定可用。
    其余（x86_64 Linux / Windows x64）→ PaddleOCR（原路径不变）。
    KB_OCR_BACKEND=paddle|rapidocr 可显式覆盖（排障用）。
    """
    override = (os.environ.get('KB_OCR_BACKEND') or '').strip().lower()
    if override in ('paddle', 'rapidocr'):
        return override
    if plat.IS_MAC:
        return 'vision'
    if plat.IS_LINUX and (platform.machine() or '').lower() in ('aarch64', 'arm64'):
        return 'rapidocr'
    return 'paddle'


class _RapidOCRAdapter:
    """把 RapidOCR 的 [[box, text, score], ...] 适配成 PaddleOCR.predict 的结构。"""

    def __init__(self, engine):
        self._engine = engine

    def predict(self, path):
        result, _elapse = self._engine(path)
        texts = []
        for item in result or []:
            if isinstance(item, (list, tuple)) and len(item) >= 3 and item[1]:
                texts.append(str(item[1]).strip())
        return [{'rec_texts': texts}]


def get_ocr():
    global _ocr
    if _ocr is None:
        if ocr_backend() == 'rapidocr':
            from rapidocr_onnxruntime import RapidOCR
            _ocr = _RapidOCRAdapter(RapidOCR())
            return _ocr
        # S-686：Windows ARM64 的 x64 模拟层没有 AVX。先在导入 Paddle 前挡住，
        # 否则 libpaddle.pyd 的初始化失败会把进程留在半初始化状态并触发
        # 0xC0000005 退出（实测扫描件上传后 app 服务直接消失）。
        problem = paddle_boot.runtime_problem()
        if problem:
            raise RuntimeError(problem)
        # 关键: paddle 不认 OMP_NUM_THREADS, 必须调用 core API
        try:
            import paddle.base.core as _pdcore
            _pdcore.set_num_threads(THREADS)
        except Exception:
            pass
        from paddleocr import PaddleOCR
        _ocr = PaddleOCR(
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_textline_orientation=False,
            lang='ch',
            enable_mkldnn=False,
        )
    return _ocr


def reset_ocr():
    """丢弃坏掉的引擎实例，并清掉半初始化的 paddle 模块，下次重新 import。"""
    global _ocr
    _ocr = None
    for name in [k for k in list(sys.modules)
                 if k == 'paddle' or k.startswith('paddle.')
                 or k.startswith('paddleocr') or k.startswith('paddlex')]:
        sys.modules.pop(name, None)


def release_ocr():
    """OCR 队列跑完后释放引擎内存（实测 PaddleOCR 实例约 1.1GB）。

    留着重用只会让批量入库进程的 RSS 一直停在高位（实测 2.4GB -> 3.6GB），
    而 OCR 是一批一批来的，下次要用时重新加载 ~10 秒完全值得。
    """
    global _ocr
    _ocr = None
    try:
        import gc
        gc.collect()
    except Exception:       # noqa: BLE001
        pass
    try:
        ru.malloc_trim()
    except Exception:       # noqa: BLE001
        pass


def ocr_image(path):
    """识别单张图片。

    macOS 上不碰 paddle：paddlepaddle 没有 arm64 轮子，走系统自带的 Vision 框架
    （见 ocr_mac.py）。上层 ocr_pdf / ocr_docx 只认这个函数，所以这里分派一次就够。
    """
    if plat.IS_MAC:
        try:
            import ocr_mac
            return ocr_mac.ocr_image(path)
        except TimeoutError:
            raise
        except Exception as e:                 # noqa: BLE001
            ru.log.warning('Vision OCR 失败 %s: %s', os.path.basename(path), str(e)[:120])
            return ''
    try:
        ocr = get_ocr()
        results = ocr.predict(path)
        lines = []
        for r in results:
            for t in (r.get('rec_texts') or []):
                if t and t.strip():
                    lines.append(t.strip())
        return '\n'.join(lines)
    except TimeoutError:
        # ocr_pdf / ocr_docx 的总超时是在 predict 里面炸出来的，必须放行给外层收尾。
        # 2026-12-07 审计：以前被下面的 except Exception 吞成空串，外层循环接着跑后面的页，
        # 而闹钟已经响过 —— 之后的页完全不限时（实测设计 180 秒，单份跑了 390 秒）。
        raise
    except Exception as e:
        ru.log.warning('OCR 图片失败 %s: %s', os.path.basename(path), str(e)[:120])
        return ''


def _alarm_handler(signum, frame):
    raise TimeoutError('OCR 超时')


def _ocr_budget(n_pages: int) -> int:
    """一份文档的 OCR 总超时：按页给预算，不再「一份一律 180 秒」。

    2026-12-12 审计：固定 180 秒对 30~40 页的扫描件必然不够（实测密排一页 45~90 秒，
    30 页要 20 分钟以上），于是每天十几份 PDF 走到「OCR 超时，返回已识别部分」，
    正文只剩前几页；下次重跑又从第 0 页重新开始，永远补不全，知识页最终判「内容不足」被搁置。
    现在 base 仍是 `RAG_OCR_TIMEOUT`（默认 180），但按页放宽（`RAG_OCR_PER_PAGE`，
    默认 30 秒/页），上限 `RAG_OCR_TIMEOUT_MAX`（默认 1200 秒 = 20 分钟），
    既让 30 页扫描件能跑完，也不让单份无限期占着 CPU。
    """
    base = int(os.environ.get('RAG_OCR_TIMEOUT', '180'))
    if base <= 0:
        return 0
    per = int(os.environ.get('RAG_OCR_PER_PAGE', '30'))
    cap = int(os.environ.get('RAG_OCR_TIMEOUT_MAX', '1200'))
    return max(base, min(cap, int(n_pages) * per))


def ocr_pdf(path, max_pages=40):
    """OCR PDF 扫描件: 转图 -> 识别(主线程下带总超时保护)"""
    import pymupdf as fitz
    out = []
    tmpdir = tempfile.mkdtemp(prefix='ocr_')
    doc = None
    old_handler = None
    timeout = 0
    armed = False
    t0 = time.time()
    in_main = threading.current_thread() is threading.main_thread()
    try:
        doc = fitz.open(path)
        n = min(len(doc), max_pages)
        # 页数只有打开文档才知道，所以闹钟必须在这里才上（原先是打开前按 180 秒上）。
        timeout = _ocr_budget(n)
        if _HAS_ALARM and in_main and timeout > 0:
            old_handler = signal.signal(signal.SIGALRM, _alarm_handler)
            signal.alarm(timeout)
            armed = True
        for i in range(n):
            # 闹钟可能在 paddle 内部被它自己的 except 吞掉；每页开头再对一次表，
            # 「整份不超过 timeout 秒」就不依赖信号一定送达。
            if time.time() - t0 > timeout:
                raise TimeoutError('OCR 超时')
            page = doc[i]
            pix = page.get_pixmap(dpi=OCR_DPI)
            img = os.path.join(tmpdir, f'p{i}.png')
            pix.save(img)
            try:
                txt = ocr_image(img)
                if txt:
                    out.append(txt)
            finally:
                try:
                    os.unlink(img)
                except OSError:
                    pass
    except TimeoutError:
        ru.log.warning('OCR PDF 超时(%ss), 返回已识别部分: %s', timeout, os.path.basename(path))
    except Exception as e:
        ru.log.warning('OCR PDF 失败 %s: %s', os.path.basename(path), str(e)[:120])
    finally:
        if armed:
            signal.alarm(0)
            if old_handler is not None:
                signal.signal(signal.SIGALRM, old_handler)
        if doc is not None:
            doc.close()
        shutil.rmtree(tmpdir, ignore_errors=True)
    return '\n\n'.join(out)


def ocr_docx(path, max_images=30):
    """OCR Word 里的图片(主线程下带总超时保护)"""
    out = []
    tmpdir = tempfile.mkdtemp(prefix='ocr_')
    old_handler = None
    timeout = 0
    armed = False
    t0 = time.time()
    in_main = threading.current_thread() is threading.main_thread()
    try:
        import zipfile
        with zipfile.ZipFile(path) as z:
            imgs = [n for n in z.namelist() if n.startswith('word/media/') and
                    n.lower().endswith(('.png', '.jpg', '.jpeg', '.bmp'))][:max_images]
            timeout = _ocr_budget(len(imgs))
            if _HAS_ALARM and in_main and timeout > 0:
                old_handler = signal.signal(signal.SIGALRM, _alarm_handler)
                signal.alarm(timeout)
                armed = True
            for i, name in enumerate(imgs):
                if time.time() - t0 > timeout:      # 同 ocr_pdf：不依赖闹钟一定送达
                    raise TimeoutError('OCR 超时')
                data = z.read(name)
                if len(data) < 3000:  # 跳过小图标
                    continue
                ext = os.path.splitext(name)[1]
                img = os.path.join(tmpdir, f'img{i}{ext}')
                with open(img, 'wb') as f:
                    f.write(data)
                try:
                    txt = ocr_image(img)
                    if txt:
                        out.append(txt)
                finally:
                    try:
                        os.unlink(img)
                    except OSError:
                        pass
        return '\n\n'.join(out)
    except TimeoutError:
        ru.log.warning('OCR Word 超时(%ss), 返回已识别部分: %s', timeout, os.path.basename(path))
        return '\n\n'.join(out)
    except Exception as e:
        ru.log.warning('OCR Word 失败 %s: %s', os.path.basename(path), str(e)[:120])
        return ''
    finally:
        if armed:
            signal.alarm(0)
            if old_handler is not None:
                signal.signal(signal.SIGALRM, old_handler)
        shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == '__main__':
    import time
    p = sys.argv[1]
    t0 = time.time()
    ext = os.path.splitext(p)[1].lower()
    if ext == '.pdf':
        r = ocr_pdf(p, 3)
    elif ext in ('.docx', '.doc'):
        r = ocr_docx(p)
    else:
        r = ocr_image(p)
    print(f'耗时{time.time() - t0:.1f}s, 识别字符数:{len(r)}')
    print('预览:', r[:300])
