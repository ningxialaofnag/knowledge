#!/usr/bin/env python3
"""文件上传处理: 收件箱 + 自动入库 + 版本覆盖

安全约束: 文件名净化、扩展名白名单、单文件大小上限、目录必须位于项目根内。
"""
import os, re, sys, json, shutil, time, tempfile, threading
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config
import config_manager as cm
import rag_utils as ru

BASE = os.path.dirname(os.path.abspath(__file__))
# 能「解析入库」的文档类型。上传不再据此拒绝（见 save_upload）：
# 2026-12-11 用户实测：整文件夹上传必然夹带图片/压缩包/旧版 Office，
# 旧版在这里直接拒掉，前端只显示「没有文件通过校验」，看着就是「上传不能用」。
# 现在改为：任何类型都先收下归档，只有这里列出的才送去解析。
ALLOWED_EXTS = ('.docx', '.doc', '.pdf', '.pptx', '.ppt', '.xlsx', '.xls',
                '.wps', '.md', '.markdown', '.txt', '.csv', '.html', '.htm')


def _parsable(path):
    """这个文件要不要送去解析（图片/压缩包/音视频只归档不解析）。"""
    return os.path.splitext(path)[1].lower() in ALLOWED_EXTS


def _safe_dir(cfg_value, default):
    try:
        return cm.validate_upload_dir(cfg_value)
    except (ValueError, TypeError):
        ru.log.warning('配置目录非法, 回退默认: %r', cfg_value)
        return os.path.abspath(default)


def _upload_dirs():
    inbox = _safe_dir(cm.get('upload.inbox_dir', config.INBOX_DIR), config.INBOX_DIR)
    docdir = _safe_dir(cm.get('upload.doc_dir', config.WORKDOCS_DIR), config.WORKDOCS_DIR)
    if cm.upload_dirs_overlap(inbox, docdir):
        ru.log.warning('收件箱与文档库重叠, 回退默认: %r / %r', inbox, docdir)
        inbox = os.path.abspath(config.INBOX_DIR)
        docdir = os.path.abspath(config.WORKDOCS_DIR)
    return inbox, docdir


def _inbox():
    return _upload_dirs()[0]


def _docdir():
    return _upload_dirs()[1]


_FOLDER_BAD = re.compile(r'[\\:*?"<>|\x00-\x1f]')


def _safe_folder(folder):
    """把 form 字段 folder 净化成收件箱内的相对子目录。

    允许形如 对话/xiaomi 的命名空间；拒绝 .. 与绝对路径，逐段白名单过滤。
    """
    if not folder:
        return ''
    parts = []
    for seg in str(folder).replace('\\', '/').split('/'):
        seg = seg.strip()
        if not seg or seg in ('.', '..'):
            continue
        seg = _FOLDER_BAD.sub('_', seg)
        seg = seg.lstrip('.')
        if seg:
            parts.append(safe_seg(seg))
    return os.path.join(*parts) if parts else ''


def safe_seg(seg):
    """目录段净化: 只挡破坏路径的字符，中文与常见标点原样保留。

    旧版用白名单（\\w + 中文），会把「（」「）」「、」「&」统统换成 _，
    于是往 000其他（含电话表、公司目录） 这类目录上传会落到一个改名后的
    新目录里（2026-12-11 实测：142 个顶层目录有 23 个会被改名）。
    """
    out = _FOLDER_BAD.sub('_', str(seg)).strip()
    out = out.lstrip('.').strip().rstrip('.')
    return (out or 'dir')[:120]


def file_hash(path):
    import hashlib
    h = hashlib.md5()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def _rel_to_base(path):
    """把绝对路径说成人看得懂的落点：项目内给相对路径，项目外给绝对路径。"""
    p = os.path.abspath(path)
    try:
        r = os.path.relpath(p, BASE)
    except ValueError:            # Windows 跨盘符，本项目用不到，兜一下
        return p
    return p if r.startswith('..') else r.replace(os.sep, '/')


def upload_where(folder=''):
    """这次上传的落点（相对项目根），给前端显示「传到哪去了」。

    上传分两步走：先进收件箱 inbox/<子目录>，后台再搬到
    sources/workdocs/<同一子目录>（process_inbox 保留层级）。两处都给出，
    否则用户看到「刚传的文件不在文档库」会以为丢了。
    """
    inbox, docdir = _inbox(), _docdir()
    sub = _safe_folder(folder)
    i = ru.ensure_under(os.path.join(inbox, sub), inbox) if sub else inbox
    d = ru.ensure_under(os.path.join(docdir, sub), docdir) if sub else docdir
    return {'inbox': _rel_to_base(i), 'doc': _rel_to_base(d), 'sub': sub}


def _check_size(size):
    """大小/配额校验：超限转 ValueError，调用方按「被拒绝」逐条回报。"""
    if size == 0:
        raise ValueError('空文件')
    if size > config.MAX_FILE_MB * 1024 * 1024:
        raise ValueError(f'文件超过 {config.MAX_FILE_MB}MB')
    # 配额（T3.9）：单文件 + 收件箱总量
    try:
        import quota
        quota.check_upload(size)
    except ImportError:
        pass
    except Exception as e:
        raise ValueError(str(e)) from None


def _commit_tmp(tmp, dst):
    """把已写好的临时文件原子落到 dst，同名旧件先挪成 .bak（可回溯）。"""
    if os.path.exists(dst):
        backup = dst + '.bak.' + time.strftime('%Y%m%d%H%M%S') + f'.{os.getpid()}'
        shutil.move(dst, backup)
    os.replace(tmp, dst)


def _target(filename, folder):
    """净化文件名与子目录，返回 (目标绝对路径, 收件箱根)。"""
    # 只净化文件名，不卡类型：类型过滤交给入库环节（_parsable）
    name = ru.safe_filename(filename)
    inbox = _inbox()
    sub = _safe_folder(folder)
    base = ru.ensure_under(os.path.join(inbox, sub), inbox) if sub else inbox
    os.makedirs(base, exist_ok=True)
    return ru.ensure_under(os.path.join(base, name), inbox), inbox


def save_upload(filename, data, folder=''):
    """保存上传文件到收件箱(原子写, 同名备份)。

    folder 为相对收件箱的子目录(命名空间), 例如 对话/xiaomi。
    """
    if not isinstance(data, (bytes, bytearray)):
        raise ValueError('文件内容非法')
    _check_size(len(data))
    dst, inbox = _target(filename, folder)
    fd, tmp = tempfile.mkstemp(dir=inbox, prefix='.upload.', suffix='.tmp')
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        _commit_tmp(tmp, dst)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass
    return dst


def save_upload_fileobj(filename, fileobj, folder=''):
    """同 save_upload，但从文件对象边读边落盘，不把整份内容读进内存。

    为什么要有这条：单文件上限已放到 1GB，而 Flask 的 request.files 在
    500KB 以上是落临时文件的——`f.read()` 会把它整份复制进进程内存，
    传一个几百 MB 的包就顶出 1GB 峰值，赶上后台入库（RSS 闸门 7GB）直接 502。
    """
    dst, inbox = _target(filename, folder)
    fd, tmp = tempfile.mkstemp(dir=inbox, prefix='.upload.', suffix='.tmp')
    try:
        with os.fdopen(fd, 'wb') as f:
            shutil.copyfileobj(fileobj, f, 1024 * 1024)
            f.flush()
            os.fsync(f.fileno())
        _check_size(os.path.getsize(tmp))
        _commit_tmp(tmp, dst)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass
    return dst


INGEST_LOCK = os.path.join(config.LOG_DIR, '.inbox_ingest.lock')
MAX_RSS_MB = int(os.environ.get('RAG_INGEST_MAX_RSS_MB', '7000'))
MAX_FILES_PER_RUN = int(os.environ.get('RAG_INGEST_MAX_FILES', '12'))


def _rss_mb():
    try:
        with open('/proc/self/status', encoding='utf-8') as f:
            for line in f:
                if line.startswith('VmRSS:'):
                    return int(line.split()[1]) // 1024
    except (OSError, ValueError):
        pass
    return None


def _iter_inbox_files(inbox):
    """递归列出收件箱内的待处理文件(跳过隐藏/临时/备份)。"""
    out = []
    for root, dirs, files in os.walk(inbox):
        dirs[:] = [d for d in dirs if not d.startswith('.')]
        for fn in sorted(files):
            if fn.startswith('.') or '.bak.' in fn or fn.endswith('.tmp'):
                continue
            out.append(os.path.join(root, fn))
    return out


def process_inbox(limit=None):
    """处理收件箱: 移动到文档库 + 入库。

    稳定性约束(2026-12-05 事故后加固):
    - 串行: 全局 flock, 同一时刻只允许一个进程入库, 避免并发把内存顶爆;
    - 内存闸门: RSS 超过 MAX_RSS_MB 时本轮不动文件, 返回 deferred, 交给后续调度;
    - 单轮限量: 默认最多 12 个文件, 把一次请求的耗时压到可控范围。
    """
    inbox = _inbox()
    docdir = _docdir()
    if not os.path.isdir(inbox):
        return {'moved': 0, 'ingested': 0, 'deferred': False, 'details': []}

    rss = _rss_mb()
    if rss is not None and rss > MAX_RSS_MB:
        ru.log.warning('入库闸门: RSS %sMB > %sMB, 本轮跳过', rss, MAX_RSS_MB)
        return {'moved': 0, 'ingested': 0, 'deferred': True,
                'reason': f'rss {rss}MB > {MAX_RSS_MB}MB', 'details': []}

    cap = limit or MAX_FILES_PER_RUN
    try:
        os.makedirs(os.path.dirname(INGEST_LOCK), exist_ok=True)
        lockf = open(INGEST_LOCK, 'a+', encoding='utf-8')
    except OSError:
        lockf = None
    if lockf is not None and not ru.lock_fd(lockf.fileno()):
        lockf.close()
        return {'moved': 0, 'ingested': 0, 'deferred': True,
                'reason': 'another ingest in progress', 'details': []}

    os.makedirs(docdir, exist_ok=True)
    moved = ingested = 0
    results = []
    try:
        for p in _iter_inbox_files(inbox)[:cap]:
            rel = os.path.relpath(p, inbox)
            fn = os.path.basename(rel)
            try:
                safe = ru.safe_filename(fn)
            except ValueError as e:
                results.append({'file': rel, 'ok': False, 'error': str(e)})
                continue
            try:
                sub = os.path.dirname(rel)
                sub = _safe_folder(sub) if sub else ''
                ddir = ru.ensure_under(os.path.join(docdir, sub), docdir) if sub else docdir
                os.makedirs(ddir, exist_ok=True)
                dst = ru.ensure_under(os.path.join(ddir, safe), docdir)
                if os.path.exists(dst):
                    shutil.move(dst, dst + '.old.' + time.strftime('%Y%m%d%H%M%S'))
                shutil.move(p, dst)
                moved += 1
                # 非文档类（图片/压缩包/音视频/旧版格式）：照常归档，不送解析。
                # 送进去只会得到「不支持的文件类型」并让文件看起来「没进库」。
                if not _parsable(dst):
                    results.append({'file': rel, 'ok': True,
                                    'skipped': 'not-document', 'chunks': 0})
                    continue
                # 下架名单：文件照常归位（免得在收件箱里来回搬），但不进索引
                try:
                    import unlisted as _unl
                    _skip_ingest = _unl.is_unlisted(os.path.relpath(dst, docdir))
                except Exception:
                    _skip_ingest = False
                if _skip_ingest:
                    results.append({'file': rel, 'ok': True, 'skipped': 'unlisted',
                                    'chunks': 0})
                    continue
                if cm.get('upload.auto_ingest', True):
                    import doc_pipeline
                    r = doc_pipeline.ingest_file(
                        dst, keep_original=bool(cm.get('upload.keep_original', True)))
                    if r.get('ok'):
                        ingested += 1
                    results.append({'file': rel, 'ok': bool(r.get('ok')),
                                    'chunks': r.get('chunks'), 'error': r.get('error')})
            except Exception as e:
                ru.log.exception('处理收件箱文件失败 %s', rel)
                results.append({'file': rel, 'ok': False, 'error': str(e)[:120]})
    finally:
        if lockf is not None:
            ru.unlock_fd(lockf.fileno())
            lockf.close()
    return {'moved': moved, 'ingested': ingested, 'deferred': False, 'details': results}


# ---------- 入库后叫醒知识编译（2026-12-11 用户：「传完就该入库，别等夜里」）----------
KICK = os.path.join(config.DATA_DIR, '.compile_kick')
# S-699：新壳上传直接写 workdocs，Mac/Linux 靠 cron 的 kb_ingest_daemon 扫描入库；
# Windows 没有 cron，这个信号由 app 内线程消费后跑既有 bulk_ingest.py。
INGEST_KICK = os.path.join(config.DATA_DIR, '.ingest_kick')
WIN_INGEST_LOCK = os.path.join(config.DATA_DIR, '.windows_ingest.lock')
WIN_INGEST_LOG = os.path.join(config.LOG_DIR, 'windows_ingest.log')


def kick_compile(reason='upload'):
    """有新文档落进文档库 → 写信号并拉起 night_run.sh。

    为什么是「信号 + 拉起」而不是直接在 web 进程里跑编译：编译是几十分钟的重活，
    而且必须和常驻的编译循环互斥（night_run.sh 自带 flock）。

    - 常驻循环在跑（cron 每小时兜底拉起 / 设置页开关是开的）→ 新进程 flock 失败直接
      退出，常驻循环自己每 120 秒看一次新文件，本来就会接上；
    - 常驻循环没跑（设置页把「知识编译」关掉了 —— 这就是 2026-12-11 传完文件
      一整天没动的直接原因）→ 新进程拿到锁，看到 .compile_kick 就只跑这一批，
      跑完清掉信号自己退出，不会偷偷变成常驻。

    用 start_new_session 拉起，脱离 web 服务的 cgroup：重启 web 不会把它 SIGTERM。
    """
    try:
        os.makedirs(os.path.dirname(KICK), exist_ok=True)
        with open(KICK, 'w', encoding='utf-8') as f:
            f.write('%s %s\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), reason))
    except OSError:
        ru.log.warning('写编译信号失败: %s', KICK)
        return False
    if os.name == 'nt':
        # S-653：Windows 没有 /bin/bash，也不应要求用户装 Git Bash。
        # 信号已落盘，由 app 进程内的编译信号线程用 sys.executable 跑 night_worker.py。
        ru.log.info('Windows 编译信号已写，等待应用内线程启动 Python 编译批次')
        return True
    try:
        import subprocess
        script = os.path.join(BASE, 'night_run.sh')
        if not os.path.exists(script):
            return False
        subprocess.Popen(['/bin/bash', script], cwd=BASE,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True)
        return True
    except Exception:
        ru.log.exception('拉起知识编译失败')
        return False


def _windows_compile_mode():
    """Windows 编译信号线程的调度口径：night / kick / wait。

    与 night_run.sh 对齐：夜间编译开关打开时只在设置窗口内跑；关掉时
    仅因上传信号补一小批（S-653）。
    """
    import config_manager as cm
    if not bool(cm.get('schedule.enable_night', True)):
        return 'kick'
    from tools import kb_window
    return 'night' if kb_window.now()[0] else 'wait'


def _windows_compile_backlog():
    state = ru.read_json(os.path.join(config.DATA_DIR, 'night_state.json'), {}) or {}
    try:
        return max(0, int(state.get('backlog') or 0))
    except (TypeError, ValueError):
        return 0


def windows_compile_kick_once():
    """S-653：Windows 用 sys.executable 跑 night_worker.py，消费 .compile_kick。

    只在 app 进程内的编译信号线程里调用。返回 True 表示本轮尝试过编译或已清信号，
    False 表示当前不在可编译的窗口内（信号保留到下一轮）。仍使用 night_worker
    自己的跨进程文件锁；若另一批正在跑，状态文件不前进时立刻让出，避免空转。
    """
    if os.name != 'nt' or not os.path.isfile(KICK):
        return False
    import subprocess
    import config_manager as cm

    while os.path.isfile(KICK):
        mode = _windows_compile_mode()
        if mode == 'wait':
            return False
        if mode == 'kick':
            batch = int(os.environ.get('KB_DAY_BATCH', '12') or 12)
            minutes = int(os.environ.get('KB_DAY_MINUTES', '6') or 6)
        else:
            try:
                batch = max(1, int(cm.get('schedule.doc_batch', 50) or 50))
            except (TypeError, ValueError):
                batch = 50
            minutes = 60
        env = os.environ.copy()
        if mode == 'kick':
            env['RAG_COMPILE_MODE'] = 'day'
            env['RAG_DISABLE_OCR'] = '1'
        state_path = os.path.join(config.DATA_DIR, 'night_state.json')
        try:
            marker_sig = (os.stat(KICK).st_mtime_ns, os.stat(KICK).st_size)
        except OSError:
            marker_sig = None
        try:
            state_sig = (os.stat(state_path).st_mtime_ns, os.stat(state_path).st_size)
        except OSError:
            state_sig = None
        p = subprocess.run(
            [sys.executable, os.path.join(BASE, 'night_worker.py'), str(batch), str(minutes)],
            cwd=BASE, env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if p.returncode != 0:
            ru.log.warning('Windows 编译批次退出 rc=%s，保留信号下一轮再试', p.returncode)
            return True
        try:
            now_sig = (os.stat(state_path).st_mtime_ns, os.stat(state_path).st_size)
        except OSError:
            now_sig = None
        if now_sig is None or (state_sig is not None and now_sig == state_sig):
            ru.log.warning('Windows 编译未前进（可能另一批正在跑），保留信号下一轮再试')
            return True
        if _windows_compile_backlog() <= 0:
            try:
                now_sig = (os.stat(KICK).st_mtime_ns, os.stat(KICK).st_size)
            except OSError:
                now_sig = None
            if now_sig is not None and now_sig == marker_sig:
                try:
                    os.remove(KICK)
                except OSError:
                    pass
            return True
    return True


def windows_compile_tick():
    """S-656：Windows 的夜间编译不能只等上传信号。

    app 的编译信号线程每轮调用：已有 .compile_kick 时消费它；没有信号、夜间开关开着、
    当前在设置窗口内且有积压（或尚无 night_state）时，补写一个夜间调度信号并运行
    与上传相同的 Python worker。这样 Windows 也能像 night_run.sh 一样，在没有新上传时
    自动处理已有积压；白天/关闭开关不自动起、也不创建信号。
    """
    if os.name != 'nt':
        return False
    if os.path.isfile(KICK):
        return windows_compile_kick_once()
    if _windows_compile_mode() != 'night':
        return False
    state_path = os.path.join(config.DATA_DIR, 'night_state.json')
    if os.path.isfile(state_path) and _windows_compile_backlog() <= 0:
        return False
    if not kick_compile('night-schedule'):
        return False
    return windows_compile_kick_once()


def windows_ingest_tick():
    """S-699：Windows 没有 cron/kb_ingest_daemon，消费新壳上传的 .ingest_kick。

    新壳 /api/fs/upload 直接写 workdocs，并写 .compile_kick。Mac 与 Linux 由
    cron 每 15 分钟运行 kb_ingest_daemon.sh → bulk_ingest.py；Windows 只有四个
    服务、没有 cron，因此这里在 app 进程内用 sys.executable 跑一轮同一个
    bulk_ingest.py。只处理有信号的批次，跑完清信号；新上传会重写信号，不会丢。
    返回 True 表示本轮尝试过（或信号已被删），False 表示无信号/非 Windows。
    """
    if os.name != 'nt' or not os.path.isfile(INGEST_KICK):
        return False
    try:
        marker_sig = (os.stat(INGEST_KICK).st_mtime_ns, os.stat(INGEST_KICK).st_size)
    except OSError:
        return False
    lock = ru.FileLock(WIN_INGEST_LOCK, timeout=0)
    try:
        lock.acquire()
    except TimeoutError:
        return False
    try:
        import subprocess
        env = os.environ.copy()
        env.setdefault('PYTHONUTF8', '1')
        cmd = [sys.executable, os.path.join(BASE, 'bulk_ingest.py'),
               '--limit', '0', '--minutes', '15', '--threads', '1', '--cpus', '',
               '--cpu-watermark', '65']
        # 无 AVX 的 Windows 模拟层不能加载 PaddleOCR；仍照常入库文本型文档，
        # 扫描件留给 ocr_queue，后续换到支持 AVX 的机器不会丢队列。
        try:
            import paddle_boot
            ocr_problem = paddle_boot.runtime_problem()
        except Exception as exc:  # noqa: BLE001 - 探针自身失败也不能阻断文本入库
            ocr_problem = f'OCR 预检失败: {str(exc)[:120]}'
        if ocr_problem:
            cmd.append('--no-ocr')
        os.makedirs(os.path.dirname(WIN_INGEST_LOG), exist_ok=True)
        with open(WIN_INGEST_LOG, 'a', encoding='utf-8') as logf:
            logf.write('\n[%s] Windows 入库开始（signal=%s）OCR禁用=%s\n' % (
                time.strftime('%Y-%m-%d %H:%M:%S'), marker_sig[0], bool(ocr_problem)))
            p = subprocess.run(
                cmd, cwd=BASE, env=env, stdin=subprocess.DEVNULL,
                stdout=logf, stderr=subprocess.STDOUT)
        if p.returncode != 0:
            ru.log.warning('Windows 入库批次退出 rc=%s，保留信号下一轮再试', p.returncode)
            return True
        try:
            now_sig = (os.stat(INGEST_KICK).st_mtime_ns, os.stat(INGEST_KICK).st_size)
        except OSError:
            now_sig = None
        if now_sig == marker_sig:
            try:
                os.remove(INGEST_KICK)
            except OSError:
                pass
        return True
    finally:
        try:
            lock.release()
        except Exception:
            pass


# ---------- 异步入库(上传接口只入队, 不在请求线程里跑重活) ----------
_q_lock = threading.Lock()
_q_running = False
_q_pending = 0


def pending_count():
    try:
        return len(_iter_inbox_files(_inbox()))
    except OSError:
        return 0


def trigger_ingest(background=True):
    """启动一次后台入库; 若已有入库在跑则合并, 不重复拉起。"""
    global _q_running
    if not background:
        return process_inbox()
    with _q_lock:
        if _q_running:
            return {'queued': True, 'coalesced': True, 'pending': pending_count()}
        _q_running = True

    def _worker():
        global _q_running
        # 批处理让路（2026-12-10）：入库是把几十 MB 文本切块喂模型，会连着几分钟
        # 吃满 2~3 个核。用户演示时哈尼斯/沃克巴（都是单线程事件循环的 node 进程）
        # 会被挤到看起来"卡死"。knot.py 早就 nice 12，这条路却没有 —— 补上。
        try:
            os.nice(10)
        except Exception:
            pass
        moved_any = 0
        drained = False
        try:
            rounds = 0
            while rounds < 40:
                rounds += 1
                left = pending_count()
                if left <= 0:
                    drained = True
                    break
                r = process_inbox()
                moved_any += int(r.get('moved') or 0)
                if r.get('deferred'):
                    ru.log.info('后台入库暂缓: %s (剩余 %s)', r.get('reason'), left)
                    break
                if not r.get('moved'):
                    break
        except Exception:
            ru.log.exception('后台入库异常')
        finally:
            restart = False
            with _q_lock:
                _q_running = False
                # A-20：上面看到 0 之后、这里清标记之前可能又有新上传；
                # 它们在窗口内只拿到 coalesced。锁内复查一次，确有积压就
                # 由本 worker 重新拉起，避免文件留在收件箱没人处理。
                if drained:
                    try:
                        restart = pending_count() > 0
                    except Exception:
                        restart = False
            # 文件已经搬进文档库 → 立刻叫醒知识编译。放在 finally 里，
            # 这样即使入库那一轮中途出错，已经落盘的文件也不会干等着没人编。
            if moved_any:
                kick_compile('inbox -> workdocs x%d' % moved_any)
            if restart:
                trigger_ingest(background=True)

    threading.Thread(target=_worker, name='inbox-ingest', daemon=True).start()
    return {'queued': True, 'coalesced': False, 'pending': pending_count()}


def ingest_status():
    return {'running': _q_running, 'pending': pending_count(),
            'rss_mb': _rss_mb(), 'gate_mb': MAX_RSS_MB}


def list_inbox():
    inbox = _inbox()
    if not os.path.isdir(inbox):
        return []
    out = []
    for fn in sorted(os.listdir(inbox)):
        p = os.path.join(inbox, fn)
        if os.path.isfile(p) and not fn.startswith('.'):
            out.append({'name': fn, 'size': os.path.getsize(p),
                        'time': time.strftime('%Y-%m-%d %H:%M',
                                              time.localtime(os.path.getmtime(p)))})
    return out


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'process':
        print(json.dumps(process_inbox(), ensure_ascii=False, indent=1))
    else:
        print(json.dumps(list_inbox(), ensure_ascii=False, indent=1))
