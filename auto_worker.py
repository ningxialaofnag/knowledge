#!/usr/bin/env python3
"""自动工作流调度: 夜间编译 + 知识页生成 + 对话同步 + 收件箱处理"""
import os, sys, json, time, subprocess
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config
import config_manager as cm
import rag_utils as ru

BASE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
LOGF = os.path.join(config.LOG_DIR, 'auto_worker.log')
NIGHT_TASK_LOCK = os.path.join(config.DATA_DIR, '.night_task.lock')


def in_window():
    ns = cm.get('schedule.night_start', '18:00')
    ne = cm.get('schedule.night_end', '08:30')
    h, m = map(int, time.strftime('%H:%M').split(':'))
    now = h * 60 + m
    try:
        sh, sm = map(int, str(ns).split(':'))
        eh, em = map(int, str(ne).split(':'))
    except (ValueError, AttributeError):
        sh, sm, eh, em = 18, 0, 8, 30
    start, end = sh * 60 + sm, eh * 60 + em
    if start <= end:
        return start <= now <= end
    return now >= start or now <= end


def sync_due():
    """按 conversation.sync_interval_min 判断是否该同步对话。

    返回 (due, remain_seconds, interval_min)。上次同步时间来自
    conv_realtime.py 写入的 data/conv_rt_state.json#last_run。
    """
    try:
        interval = int(cm.get('conversation.sync_interval_min', 30) or 30)
    except (TypeError, ValueError):
        interval = 30
    interval = max(1, min(interval, 1440))
    st = ru.read_json(os.path.join(config.DATA_DIR, 'conv_rt_state.json'), {}) or {}
    last = st.get('last_run')
    if not last:
        return True, 0, interval
    try:
        ts = time.mktime(time.strptime(str(last), '%Y-%m-%d %H:%M:%S'))
    except (ValueError, OverflowError):
        return True, 0, interval
    remain = int(interval * 60 - (time.time() - ts))
    return remain <= 0, max(0, remain), interval


def run(cmd, timeout=3600):
    """以参数列表执行(不经过 shell, 避免命令注入)。"""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=BASE)
        return r.returncode, (r.stdout or '')[-800:], (r.stderr or '')[-500:]
    except subprocess.TimeoutExpired:
        return -1, 'timeout', ''
    except Exception as e:
        return -2, str(e)[:150], ''


def main():
    os.makedirs(config.LOG_DIR, exist_ok=True)
    # 防止 cron 重叠执行导致重复同步/重复日志
    try:
        run_lock = ru.FileLock(os.path.join(config.DATA_DIR, '.auto_worker.lock'), timeout=0)
        run_lock.acquire()
    except TimeoutError:
        return
    try:
        _main()
    finally:
        run_lock.release()


def _main():
    def L(msg):
        line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
        print(line, flush=True)
        try:
            if os.path.exists(LOGF) and os.path.getsize(LOGF) > 10 * 1024 * 1024:
                os.replace(LOGF, LOGF + '.1')
        except OSError:
            pass
        with open(LOGF, 'a', encoding='utf-8') as f:
            f.write(line + '\n')

    # 1. 收件箱处理(随时)
    if cm.get('upload.auto_ingest', True):
        rc, out, err = run([PY, 'upload_handler.py', 'process'])
        if out.strip():
            L(f'收件箱处理: {out.strip()[:200]}')
        if rc != 0:
            L(f'收件箱处理失败 rc={rc}: {err[:200]}')

    # 2. 对话同步(受同步间隔控制)
    if cm.get('conversation.auto_sync', True):
        due, remain, interval = sync_due()
        if due:
            rc, out, err = run([PY, 'conv_realtime.py', 'sync'], timeout=300)
            if out.strip():
                L(f'对话同步: {out.strip().splitlines()[0]}')
            if rc != 0:
                L(f'对话同步失败 rc={rc}: {err[:200]}')
        else:
            L(f'对话同步: 距上次不足 {interval} 分钟, 跳过(剩余 {remain}s)')

    # 2.1 豆包导出并入对话归档（幂等、纯解析不加载模型，每次跑也只要 1~2 秒）。
    # 2026-12-15（B6）：它也受 conversation.auto_sync 管；以前关掉自动同步后
    # 这一条还在跑，设置开关就名不副实。
    if cm.get('conversation.auto_sync', True):
        rc, out, err = run([PY, 'conv_import_doubao.py'], timeout=180)
        if out.strip():
            L(f'豆包归档: {out.strip().splitlines()[-1][:160]}')
        if rc != 0:
            L(f'豆包归档失败 rc={rc}: {err[:160]}')

    # 2.5 向量库碎片合并(Q-56)
    # 每写一份资料就多一个 fragment 与一份版本，攒到上百个碎片后每次检索都刷
    # 「Table has N small fragments」告警、查询要挨个扫小碎片。这里挂着 `--if-needed`：
    # 内部有 12 小时闸门 + 阈值判断，平时一行字跳过，该动手时才真的合并。
    rc, out, err = run([PY, 'tools/compact_db.py', '--if-needed'], timeout=1800)
    if out.strip():
        L(f'向量库维护: {out.strip().splitlines()[-1][:160]}')
    if rc != 0:
        L(f'向量库维护失败 rc={rc}: {err[:160]}')

    # 3. 夜间窗口内的编译任务
    if cm.get('schedule.enable_night', True) and in_window():
        try:
            lock = ru.FileLock(NIGHT_TASK_LOCK, timeout=0)
            lock.acquire()
        except TimeoutError:
            L('夜间任务已在运行, 跳过本轮')
            return
        try:
            L('进入夜间窗口，启动文档编译+知识页生成')
            bat = int(cm.get('schedule.doc_batch', 50) or 50)
            bat = max(1, min(bat, 1000))
            rc, out, err = run([PY, 'night_worker.py', str(bat), '120'], timeout=7200)
            L(f'文档编译结束 rc={rc}')
            kb = int(cm.get('schedule.kpage_batch', 100) or 100)
            kb = max(1, min(kb, 1000))
            if cm.get('schedule.enable_kpage', True):
                rc, out, err = run([PY, 'knot.py', str(kb)], timeout=5400)
                L(f'知识页生成结束 rc={rc}')
            L('本轮夜间任务完成')
        finally:
            lock.release()


if __name__ == '__main__':
    main()
