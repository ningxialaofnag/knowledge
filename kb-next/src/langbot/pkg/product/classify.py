"""分类设置（P2）：把全部文档按向量空间聚成主题星系。

三条口径（docs/PLAN-分类设置.md S-27/S-28/S-29）：
- S-27 星系数不固定：自动档 `k = round(√(篇数/30))`（6–40），轮廓系数在候选窗口内选；
  单星系超过 2000 篇自动再分一层子星系；k 变化时，新簇与旧簇质心余弦 ≥ 0.90 就继承旧名字。
- S-28 重名不拦：空名才拒绝；`name_ai` 写一次永不覆盖，`name` 是显示名，改名不重分类。
- S-29 对话记录是独立顶层星系（不参与业务聚类），下面再聚子类；子类带 `parent_id`/`level`，
  值守类（名字含「值守/值班」）默认折叠。

本模块只读写 `data/classify/` 与向量库，不新建进程/端口。全量分类用 numpy 做 k-means，
不依赖 sklearn（kb-next venv 没有它）。
"""
from __future__ import annotations

import json
import math
import os
import re
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

ALPHA = 30.0              # k = √(n / 30)
K_MIN, K_MAX = 6, 40
MANUAL_MIN, MANUAL_MAX = 8, 40
MATCH_COS = 0.90          # k 变化后继承旧名字的质心相似度门槛
MAX_NAME_LEN = 16
LAYER_THRESHOLD = 2000    # 单星系超过它自动再分层
EMBED_DIM = 512
DEFAULT_MECHANISM = 'fast'
MECHANISMS = ('fast', 'ai')
PENDING_CONFIDENCE = 0.35

_STOPWORDS = {
    '关于', '通知', '报告', '方案', '附件', '文档', '材料', '学习', '工作', '会议',
    '纪要', '公司', '单位', '文件', '目录', '汇总', '模板', '表格', '数据', '系统',
    '项目', '管理', '建设', '信息', '技术', '内容', '全文', '以及', '情况', '有关',
    '实施', '意见', '规定', '办法', '要求', '工作', '总结', '计划', '清单', '名单',
    '2020', '2021', '2022', '2023', '2024', '2025', '2026', '附件', 'doc', 'docx',
    'pdf', 'xlsx', 'pptx', 'xls', 'ppt', 'md', 'txt', '副本', '修改', '版本',
    '对话', '记录', '会话', '个人', '助手', '历史', '用户', '消息', '回复', '提问',
    '回答', '时间', '内容', '示例', '测试',
}


class ClassifyError(ValueError):
    """分类操作的参数/状态错误，直接返回 400。"""


def _now() -> str:
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def auto_k(n: int) -> int:
    """自动星系数：每 30 篇约一个星系，6–40 封顶。"""
    n = max(1, int(n or 1))
    base = int(round(math.sqrt(n / ALPHA)))
    return max(K_MIN, min(K_MAX, base))


def _k_candidates(n: int) -> list[int]:
    base = auto_k(n)
    return sorted({max(K_MIN, min(K_MAX, base + d)) for d in (-2, -1, 0, 1, 2)})


def valid_name(raw: Any) -> str:
    """S-28：只拦空名和超长；重名不拦（名字只做显示）。"""
    name = re.sub(r'\s+', ' ', str(raw or '')).strip()
    if not name:
        raise ClassifyError('星系名称不能为空')
    if len(name) > MAX_NAME_LEN:
        raise ClassifyError('星系名称最多 %d 个字' % MAX_NAME_LEN)
    return name


class ClassifyService:
    """分类设置的数据与计算。线程安全；重活在后台线程跑。"""

    def __init__(self, settings: Any, *, model_bridge: Any | None = None) -> None:
        self.settings = settings
        self.data_dir = Path(settings.kb_data_dir) / 'classify'
        self.db_dir = Path(settings.kb_data_dir) / 'lancedb'
        self.model_bridge = model_bridge
        self._lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._run_lock = threading.Lock()

    # ------------------------------------------------------------------ 文件
    @property
    def current_path(self) -> Path:
        return self.data_dir / 'current.json'

    @property
    def draft_path(self) -> Path:
        return self.data_dir / 'draft.json'

    @property
    def state_path(self) -> Path:
        return self.data_dir / 'state.json'

    @property
    def versions_dir(self) -> Path:
        return self.data_dir / 'versions'

    def _read(self, path: Path, default: Any) -> Any:
        try:
            with open(path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except (OSError, ValueError):
            return default

    def _write(self, path: Path, data: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix='.' + path.name + '.', suffix='.tmp',
                                   dir=str(path.parent))
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False)
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                try:
                    os.unlink(tmp)
                except OSError:
                    pass

    def _history(self, entry: dict) -> None:
        try:
            with open(self.data_dir / 'history.jsonl', 'a', encoding='utf-8') as f:
                f.write(json.dumps(dict(entry, at=_now()), ensure_ascii=False) + '\n')
        except OSError:
            pass

    # ------------------------------------------------------------------ 状态
    def state(self) -> dict:
        st = self._read(self.state_path, {'status': 'idle'})
        if not isinstance(st, dict):
            st = {'status': 'idle'}
        st = dict(st)
        running = bool(self._thread is not None and self._thread.is_alive())
        st['running'] = running
        if st.get('status') == 'running' and not running:
            # 进程退出/线程异常留下的持久 running：不要永远卡在前端轮询里（B-16）。
            st['status'] = 'interrupted'
            st['message'] = '上次分类被进程退出中断，请重新开始分类'
            st['finished'] = st.get('finished') or _now()
        return st

    def _set_state(self, **kw) -> None:
        st = self._read(self.state_path, {'status': 'idle'})
        if not isinstance(st, dict):
            st = {'status': 'idle'}
        st.update(kw)
        st['updated'] = _now()
        self._write(self.state_path, st)

    def current(self) -> dict:
        doc = self._read(self.current_path, None)
        return doc if isinstance(doc, dict) and doc.get('version') else {}

    def draft(self) -> dict:
        doc = self._read(self.draft_path, None)
        return doc if isinstance(doc, dict) and doc.get('version') else {}

    @staticmethod
    def _summary(doc: dict | None) -> dict | None:
        if not doc:
            return None
        biz = (doc.get('business') or {}).get('galaxies') or []
        conv = (doc.get('dialogue') or {}).get('children') or []
        rows = []
        for g in biz:
            rows.append({'id': g.get('id'), 'name': g.get('name'), 'name_ai': g.get('name_ai'),
                         'n': g.get('n'), 'level': 1, 'kind': 'galaxy',
                         'desc': g.get('desc', ''), 'carried': bool(g.get('carried_from')),
                         'samples': g.get('samples') or [],
                         'children': [{'id': ch.get('id'), 'name': ch.get('name'),
                                       'n': ch.get('n')} for ch in (g.get('children') or [])],
                         'fold': False})
        for g in conv:
            rows.append({'id': g.get('id'), 'name': g.get('name'), 'name_ai': g.get('name_ai'),
                         'n': g.get('n'), 'level': 2, 'kind': 'topic',
                         'desc': g.get('desc', ''), 'carried': bool(g.get('carried_from')),
                         'samples': g.get('samples') or [],
                         'fold': bool(g.get('fold'))})
        dup: dict[str, list[str]] = {}
        for g in rows:
            dup.setdefault(str(g.get('name')), []).append(str(g.get('id')))
        dups = [{'name': k, 'ids': v} for k, v in dup.items() if len(v) > 1]
        return {
            'version': doc.get('version'),
            'built': doc.get('built'),
            'dialogue': {'id': (doc.get('dialogue') or {}).get('id'),
                         'name': (doc.get('dialogue') or {}).get('name'),
                         'desc': (doc.get('dialogue') or {}).get('desc', ''),
                         'n': (doc.get('dialogue') or {}).get('n')},
            'mechanism': doc.get('mechanism'),
            'k_mode': doc.get('k_mode'),
            'k': doc.get('k'),
            'dialogue_k': doc.get('dialogue_k'),
            'k_sweep': doc.get('k_sweep') or [],
            'docs_total': doc.get('docs_total'),
            'business_docs': (doc.get('business') or {}).get('n'),
            'dialogue_docs': (doc.get('dialogue') or {}).get('n'),
            'galaxies': rows,
            'duplicate_names': dups,
            'pending': doc.get('pending') or {},
        }

    def status(self) -> dict:
        cur = self.current()
        draft = self.draft()
        st = self.state()
        # 进度在运行中由 state 提供，不把整份向量数据回给前端。
        out = {
            'ok': True,
            'formula': 'k = round(√(篇数 / 30))，范围 6–40',
            'mechanisms': [
                {'id': 'fast', 'name': '快速聚类', 'desc': '纯向量聚类，簇名用高频词代替；不调用模型'},
                {'id': 'ai', 'name': 'AI 精分', 'desc': '聚类 + 模型命名；簇名由模型起，可改可恢复'},
            ],
            'current': self._summary(cur),
            'draft': self._summary(draft),
            'run': st,
            'next_k_hint': auto_k(((cur.get('business') or {}).get('n') or 0))
            if cur else auto_k(0),
            'pending_threshold': PENDING_CONFIDENCE,
            'mechanism': (draft or cur).get('mechanism') or DEFAULT_MECHANISM,
            'k_mode': (draft or cur).get('k_mode') or 'auto',
            'manual_k': (draft or cur).get('k') if (draft or cur).get('k_mode') == 'manual' else None,
        }
        return out

    # ------------------------------------------------------------------ 运行
    def run(self, mechanism: str = DEFAULT_MECHANISM, k_mode: str = 'auto',
            k: int | None = None) -> dict:
        mechanism = str(mechanism or DEFAULT_MECHANISM).strip()
        if mechanism not in MECHANISMS:
            raise ClassifyError('分类机制只支持：快速聚类 / AI 精分')
        k_mode = str(k_mode or 'auto').strip()
        if k_mode not in ('auto', 'manual'):
            raise ClassifyError('星系数只能是自动或手动')
        if k_mode == 'manual':
            try:
                k = int(k)
            except (TypeError, ValueError):
                raise ClassifyError('手动星系数必须是整数')
            if not MANUAL_MIN <= k <= MANUAL_MAX:
                raise ClassifyError('手动星系数需在 %d–%d 之间' % (MANUAL_MIN, MANUAL_MAX))
        else:
            k = None
        with self._run_lock:
            if self._thread is not None and self._thread.is_alive():
                raise ClassifyError('已有一轮分类在运行，请等它结束')
            self._set_state(status='running', stage='load', progress=0.02,
                            message='准备读取向量库…', started=_now(), finished='', error='')
            self._thread = threading.Thread(
                target=self._run_job, args=(mechanism, k_mode, k),
                name='kb-classify', daemon=True)
            try:
                self._thread.start()
            except Exception as exc:  # noqa: BLE001 - 启动失败必须回收 running
                self._thread = None
                self._set_state(status='failed', stage='error', progress=1.0,
                                message='分类启动失败：' + str(exc)[:160],
                                finished=_now(), error=str(exc)[:400])
                raise ClassifyError('启动分类失败：' + str(exc)[:160])
        return {'ok': True, 'started': True, 'state': self.state()}

    def _run_job(self, mechanism: str, k_mode: str, k: int | None) -> None:
        try:
            self._set_state(status='running', stage='vectors', progress=0.1,
                            message='读取文档向量并计算质心…')
            draft = self.build_draft(mechanism, k_mode, k, progress=self._set_state)
            # 草稿落盘必须与 rename/restore/save_draft_names 的读改写同一把锁，
            # 否则后台任务会覆盖用户刚保存的草稿名（2026-12-23 B-14）。
            with self._lock:
                self._write(self.draft_path, draft)
            self._set_state(status='done', stage='done', progress=1.0, draft_version=draft['version'],
                            message='草稿已生成：%d 个业务星系 + %d 个对话子类，等待命名/应用' % (
                                len(draft['business']['galaxies']), len(draft['dialogue']['children'])),
                            finished=_now(), error='')
        except Exception as exc:  # noqa: BLE001 - 背景任务把错误记进状态
            self._set_state(status='failed', stage='error', progress=1.0,
                            message='分类失败：' + str(exc)[:200], finished=_now(), error=str(exc)[:400])

    def run_now(self, mechanism: str = DEFAULT_MECHANISM, k_mode: str = 'auto',
                k: int | None = None) -> dict:
        """同步执行一遍（测试/命令行用）。"""
        draft = self.build_draft(mechanism, k_mode, k)
        with self._lock:
            self._write(self.draft_path, draft)
        self._set_state(status='done', stage='done', progress=1.0,
                        draft_version=draft['version'], finished=_now(), error='')
        return draft

    # ------------------------------------------------------------------ 向量
    def _load_vectors(self) -> tuple[list[str], Any]:
        import numpy as np
        import lancedb

        t = lancedb.connect(str(self.db_dir)).open_table('documents')
        tb = t.to_arrow().select(['source', 'vector'])
        src = tb['source'].to_pylist()
        flat = tb['vector'].combine_chunks().values.to_numpy(zero_copy_only=False)
        vec = flat.astype('float32').reshape(-1, EMBED_DIM)
        uniq, inv = np.unique(np.array(src, dtype=object), return_inverse=True)
        sums = np.zeros((len(uniq), EMBED_DIM), dtype='float32')
        np.add.at(sums, inv, vec)
        cnt = np.bincount(inv, minlength=len(uniq)).astype('float32')
        C = sums / np.maximum(cnt[:, None], 1.0)
        C /= np.maximum(np.linalg.norm(C, axis=1, keepdims=True), 1e-9)
        return [str(x) for x in uniq], C

    def _load_texts(self, sources: list[str]) -> dict[str, str]:
        """取每篇前 180 字作为命名/代表摘录。

        2026-12-23 B-19：按 200 个来源一批下推 LanceDB 过滤（source IN ...），
        只取前 5 个 chunk；不再把整张表 15 万+ chunk 的全文读进 Python 再 join。
        """
        try:
            import lancedb
            t = lancedb.connect(str(self.db_dir)).open_table('documents')
            want = [str(x) for x in sources]
            rows: dict[str, list[tuple[int, str]]] = {}
            for start in range(0, len(want), 200):
                batch = want[start:start + 200]
                if not batch:
                    continue
                literal = ",".join("'" + x.replace("'", "''") + "'" for x in batch)
                tb = (
                    t.search()
                    .select(['source', 'chunk_idx', 'text'])
                    .where(f"source IN ({literal}) AND chunk_idx < 5", prefilter=True)
                    .limit(200000)
                    .to_arrow()
                )
                for s, i, x in zip(tb['source'].to_pylist(), tb['chunk_idx'].to_pylist(),
                                   tb['text'].to_pylist()):
                    rows.setdefault(s, []).append((int(i or 0), x or ''))
            out = {}
            for s, items in rows.items():
                items.sort(key=lambda r: r[0])
                out[s] = re.sub(r'\s+', ' ', ''.join(x for _, x in items))[:180]
            return out
        except Exception:  # noqa: BLE001 - 命名没有摘要也能跑
            return {}

    # ------------------------------------------------------------------ 聚类
    @staticmethod
    def _kmeans(X, k: int, *, seed: int = 42, iters: int = 30):
        import numpy as np

        n = int(X.shape[0])
        k = max(1, min(int(k), n))
        rng = np.random.default_rng(seed)
        centers = np.zeros((k, X.shape[1]), dtype='float32')
        centers[0] = X[int(rng.integers(n))]
        d2 = np.maximum(1.0 - X @ centers[0], 0.0)
        for i in range(1, k):
            probs = d2 + 1e-9
            probs = probs / probs.sum()
            j = int(rng.choice(n, p=probs))
            centers[i] = X[j]
            d2 = np.minimum(d2, np.maximum(1.0 - X @ centers[i], 0.0))
        labels = np.zeros(n, dtype='int32')
        for _ in range(max(1, iters)):
            sims = X @ centers.T
            labels = sims.argmax(1).astype('int32')
            new = centers.copy()
            for c in range(k):
                mask = labels == c
                if mask.any():
                    v = X[mask].mean(0)
                    new[c] = v / max(float(np.linalg.norm(v)), 1e-9)
                else:
                    new[c] = X[int(rng.integers(n))]
            if float(np.abs(new - centers).max()) < 1e-4:
                centers = new
                break
            centers = new
        return labels, centers

    @staticmethod
    def _silhouette(X, labels, *, sample: int = 1200, seed: int = 0) -> float:
        import numpy as np

        n = int(X.shape[0])
        if n < 3:
            return 0.0
        rng = np.random.default_rng(seed)
        idx = rng.choice(n, min(sample, n), replace=False)
        sims = X[idx] @ X.T
        total = 0.0
        used = 0
        for row, ii in enumerate(idx):
            li = labels[ii]
            same = labels == li
            same[ii] = False
            if not same.any():
                continue
            a = 1.0 - float(sims[row][same].mean())
            best = 1.0
            for c in np.unique(labels):
                if int(c) == int(li):
                    continue
                mask = labels == c
                if mask.any():
                    b = 1.0 - float(sims[row][mask].mean())
                    if b < best:
                        best = b
            denom = max(a, best)
            if best < 1.0 and denom > 1e-9:
                total += (best - a) / denom
                used += 1
        return round(total / used, 4) if used else 0.0

    def _pick_k(self, X, n: int) -> tuple[int, list[list]]:
        """自动档：√(n/30) 附近 ±2 用轮廓系数选；样本 1200 篇拟合，避免全量反复跑。"""
        import numpy as np

        if n <= K_MIN:
            return max(1, n), []
        rng = np.random.default_rng(0)
        idx = rng.choice(n, min(1500, n), replace=False)
        Xs = X[idx]
        rows: list[list] = []
        best = (-9.0, auto_k(n))
        for k in _k_candidates(n):
            if k >= len(Xs):
                continue
            labels, _ = self._kmeans(Xs, k, seed=42, iters=20)
            score = self._silhouette(Xs, labels, sample=800, seed=1)
            rows.append([k, score])
            if score > best[0]:
                best = (score, k)
        return int(best[1]), rows

    # ------------------------------------------------------------------ 命名
    def _fast_name(self, docs: list[str], snippets: dict[str, str], idx: int) -> tuple[str, str]:
        import collections

        titles = [os.path.basename(s) for s in docs]
        words: list[str] = []
        try:
            import jieba
            for t in titles:
                stem = re.sub(r'\.[A-Za-z0-9]+$', '', t)
                for w in jieba.lcut(stem):
                    w = w.strip()
                    if re.fullmatch(r'[\u4e00-\u9fffA-Za-z]{2,8}', w) and w not in _STOPWORDS:
                        words.append(w)
            for s in docs[:6]:
                body = (snippets.get(s) or '')[:80]
                for w in jieba.lcut(body):
                    w = w.strip()
                    if re.fullmatch(r'[\u4e00-\u9fff]{2,6}', w) and w not in _STOPWORDS:
                        words.append(w)
        except Exception:  # noqa: BLE001 - 没有 jieba 就退回目录名/主题编号
            words = []
        counts = collections.Counter(words)
        picked: list[str] = []
        for w, _ in counts.most_common(10):
            if w in picked or any(w in p or p in w for p in picked):
                continue
            picked.append(w)
            if len(picked) >= 2:
                break
        if not picked:
            dirs = collections.Counter('/'.join(s.split('/')[:2]) for s in docs if '/' in s)
            top = dirs.most_common(1)
            if top:
                picked = [top[0][0][:8]]
        if not picked:
            dirs = collections.Counter(s.split('/')[0] for s in docs if '/' in s)
            top = dirs.most_common(1)
            if top and top[0][0] not in _STOPWORDS:
                picked = [top[0][0][:8]]
        name = '·'.join(picked)[:MAX_NAME_LEN] if picked else '主题 %d' % idx
        desc = '共 %d 篇 · 代表：%s' % (len(docs), '、'.join(titles[:3])[:60])
        return name, desc

    def _ai_name(self, docs: list[str], snippets: dict[str, str], kind: str,
                 idx: int) -> tuple[str, str]:
        if self.model_bridge is None:
            return self._fast_name(docs, snippets, idx)
        lines = []
        for s in docs[:6]:
            body = (snippets.get(s) or '').strip()[:120]
            lines.append('- %s | %s' % (os.path.basename(s), body))
        if kind == 'dialogue':
            prompt = (
                '下面是个人 AI 助手的历史会话记录聚类中的一类，共 %d 个会话。\n'
                '代表会话（文件名 | 开头）：\n%s\n\n'
                '请概括这组会话在聊什么，起一个 4-8 字的中文主题名（禁止"其他/杂项/综合/会话/对话/记录"这类空名）。\n'
                '只输出 JSON：{"name":"四到八字","desc":"12-25 字一句话"}' % (len(docs), '\n'.join(lines)))
        else:
            prompt = (
                '下面是从企业知识库聚出的一组文档，共 %d 篇。\n代表文档（文件名 | 开头）：\n%s\n\n'
                '请给这组文档起一个业务主题名：4-8 个汉字的名词短语，像真人在归档时写的分类名'
                '（禁止用"其他/杂项/综合/文档/资料"这类空名）。\n'
                '只输出 JSON：{"name":"四到八字","desc":"12-25 字一句话"}' % (len(docs), '\n'.join(lines)))
        try:
            raw = self.model_bridge.chat(
                [{'role': 'user', 'content': prompt}], temperature=0.2, max_tokens=200)
            m = re.search(r'\{.*\}', str(raw or ''), re.S)
            data = json.loads(m.group(0)) if m else {}
            name = re.sub(r'\s+', '', str(data.get('name') or ''))[:MAX_NAME_LEN]
            desc = str(data.get('desc') or '')[:60]
            if name:
                return name, desc or ('共 %d 篇' % len(docs))
        except Exception:  # noqa: BLE001 - 模型失败时退回高频词命名
            pass
        return self._fast_name(docs, snippets, idx)

    # ------------------------------------------------------------------ 继承
    @staticmethod
    def _carry(new_gals: list[dict], old_gals: list[dict]) -> None:
        """旧名字按质心相似度（≥0.90）继承；旧名字永不覆盖 AI 原名。"""
        import numpy as np

        if not old_gals:
            return
        old_cent = []
        for g in old_gals:
            c = g.get('centroid')
            if isinstance(c, list) and len(c) == EMBED_DIM:
                old_cent.append((g, np.asarray(c, dtype='float32')))
        if not old_cent:
            return
        used: set[int] = set()
        for g in new_gals:
            c = g.get('centroid')
            if not isinstance(c, list):
                continue
            v = np.asarray(c, dtype='float32')
            best, best_i = -1.0, -1
            for i, (og, oc) in enumerate(old_cent):
                if i in used:
                    continue
                sim = float(v @ oc)
                if sim > best:
                    best, best_i = sim, i
            if best_i >= 0 and best >= MATCH_COS:
                used.add(best_i)
                og = old_cent[best_i][0]
                g['name_ai'] = og.get('name_ai') or og.get('name') or g['name']
                g['name'] = og.get('name') or g['name_ai']
                g['carried_from'] = og.get('id')
                g['name_history'] = list(og.get('name_history') or [])

    # ------------------------------------------------------------------ 旧名字兜底
    def _legacy_olds(self):
        """还没有 current.json 时，从 12-11 的离线分类文件算出旧星系质心，供首次继承旧名。

        旧文件（sources.pkl / centroids.npy / tree_index.json / galaxies_k14.json /
        tree_dialogue.json）保持只读；算不出来就返回空，首次直接用新名字。
        """
        try:
            import pickle

            import numpy as np

            base = self.data_dir
            C = np.load(base / 'centroids.npy')
            with open(base / 'sources.pkl', 'rb') as f:
                old_src = [str(x) for x in pickle.load(f)]
            vec = {s: C[i] for i, s in enumerate(old_src) if i < len(C)}
            idx = self._read(base / 'tree_index.json', {}) or {}
            gal = self._read(base / 'galaxies_k14.json', {'galaxies': []}).get('galaxies') or []
            gmeta = {g.get('id'): g for g in gal}
            groups: dict[str, list] = {}
            for s, gid in (idx.get('biz') or {}).items():
                if s in vec:
                    groups.setdefault(str(gid), []).append(vec[s])
            old_biz = []
            for gid, vs in groups.items():
                g = gmeta.get(gid) or {}
                c = np.mean(np.stack(vs), 0)
                c = c / max(float(np.linalg.norm(c)), 1e-9)
                old_biz.append({'id': gid, 'name': g.get('name') or gid,
                                'name_ai': g.get('name') or gid,
                                'centroid': [round(float(x), 6) for x in c]})
            td = self._read(base / 'tree_dialogue.json', []) or []
            tmap = {x.get('key'): x for x in td}
            groups2: dict[tuple, list] = {}
            for s, pair in (idx.get('conv') or {}).items():
                if s in vec and isinstance(pair, list) and len(pair) >= 2:
                    groups2.setdefault((str(pair[0]), int(pair[1])), []).append(vec[s])
            old_conv = []
            for (ch, t), vs in groups2.items():
                meta = tmap.get(ch) or {}
                topics = meta.get('topics') or []
                nm = (topics[t].get('name') if 0 <= t < len(topics) else None) or ch
                c = np.mean(np.stack(vs), 0)
                c = c / max(float(np.linalg.norm(c)), 1e-9)
                old_conv.append({'id': 'legacy-%s-%d' % (ch, t), 'name': nm, 'name_ai': nm,
                                 'centroid': [round(float(x), 6) for x in c]})
            return old_biz, old_conv
        except Exception:  # noqa: BLE001 - 旧文件缺失/损坏不影响分类
            return [], []

    # ------------------------------------------------------------------ 构建
    def build_draft(self, mechanism: str = DEFAULT_MECHANISM, k_mode: str = 'auto',
                    k: int | None = None, *, progress=None) -> dict:
        import numpy as np

        def tick(stage: str, p: float, msg: str) -> None:
            if progress:
                progress(stage=stage, progress=round(float(p), 3), message=msg)

        tick('vectors', 0.15, '读取文档向量并计算质心…')
        src, C = self._load_vectors()
        src_arr = np.array(src, dtype=object)
        is_conv = np.array([s.startswith('对话/') for s in src], dtype=bool)
        texts = self._load_texts(src)

        cur = self.current()
        old_biz = ((cur.get('business') or {}).get('galaxies') or []) if cur else []
        old_conv = ((cur.get('dialogue') or {}).get('children') or []) if cur else []
        if not old_biz and not old_conv:
            old_biz, old_conv = self._legacy_olds()

        # ── 业务文档 ──
        tick('business', 0.25, '聚类业务文档…')
        b_src = [src[i] for i in np.where(~is_conv)[0]]
        B = C[~is_conv]
        if len(B) < 3:
            k_b = max(1, len(B))
            rows_b = []
            lab_b = np.zeros(len(B), dtype='int32')
            cent_b = B[:1] if len(B) else np.zeros((0, EMBED_DIM), dtype='float32')
        elif k_mode == 'manual' and k:
            k_b, rows_b = int(k), []
            lab_b, cent_b = self._kmeans(B, k_b, seed=42, iters=30)
            # 手动档也做轮廓系数用于体检记录
            rows_b = [[k_b, self._silhouette(B, lab_b, sample=800, seed=1)]]
        else:
            k_b, rows_b = self._pick_k(B, len(B))
            lab_b, cent_b = self._kmeans(B, k_b, seed=42, iters=30)
        tick('business', 0.4, '命名业务星系…')
        business = self._build_business(b_src, B, lab_b, cent_b, mechanism, texts, old_biz, tick)
        business['k'] = int(k_b)
        business['n'] = len(B)
        business['sweep'] = rows_b

        # ── 对话记录：独立顶层星系 + 子类 ──
        tick('dialogue', 0.55, '聚类对话记录…')
        c_src = [src[i] for i in np.where(is_conv)[0]]
        D = C[is_conv]
        if len(D) < 3:
            k_d = max(1, len(D))
            lab_d = np.zeros(len(D), dtype='int32')
            cent_d = D[:1] if len(D) else np.zeros((0, EMBED_DIM), dtype='float32')
            rows_d = []
        else:
            k_d, rows_d = self._pick_k(D, len(D))
            lab_d, cent_d = self._kmeans(D, k_d, seed=42, iters=30)
        tick('dialogue', 0.7, '命名对话子类…')
        dialogue = self._build_dialogue(c_src, D, lab_d, cent_d, mechanism, texts, old_conv, tick)
        dialogue['k'] = int(k_d)
        dialogue['n'] = len(D)
        dialogue['sweep'] = rows_d

        tick('finish', 0.9, '写入草稿…')
        ver = int(cur.get('version') or 0) + 1
        draft = {
            'version': ver,
            'built': _now(),
            'mechanism': mechanism,
            'k_mode': k_mode,
            'k': int(k_b) if k_mode == 'manual' or len(B) >= 3 else None,
            'dialogue_k': int(k_d),
            'k_sweep': rows_b,
            'docs_total': len(src),
            'business': business,
            'dialogue': dialogue,
            'assignments': {
                'biz': {s: business['assignments'][s] for s in b_src},
                'biz_sub': business.get('assignments_sub') or {},
                'conv': {s: dialogue['assignments'][s] for s in c_src},
            },
            'pending': {
                'count': int(business['pending'] + dialogue['pending']),
                'threshold': PENDING_CONFIDENCE,
            },
        }
        return draft

    def _build_business(self, src, X, labels, cent, mechanism, texts, old_gals, tick):
        import numpy as np

        k = int(cent.shape[0])
        order = sorted(range(k), key=lambda c: -int((labels == c).sum()))
        groups = {c: np.where(labels == c)[0] for c in range(k)}
        galaxies = []
        for rank, c in enumerate(order):
            idx = groups[c]
            if len(idx) == 0:
                continue
            docs = [src[i] for i in idx]
            gid = 'g%02d' % (rank + 1)
            if mechanism == 'ai':
                name, desc = self._ai_name(docs, texts, 'business', rank + 1)
            else:
                name, desc = self._fast_name(docs, texts, rank + 1)
            sims = X[idx] @ cent[c]
            conf = float(sims.mean()) if len(sims) else 0.0
            children = []
            if len(docs) > LAYER_THRESHOLD:
                children, sub = self._layer(docs, X[idx], gid, mechanism, texts)
            else:
                sub = {}
            galaxies.append({
                'id': gid, 'cluster': int(c), 'name': name, 'name_ai': name,
                'desc': desc, 'n': len(docs), 'level': 1, 'parent_id': None,
                'centroid': [round(float(x), 6) for x in cent[c]],
                'samples': docs[:5], 'confidence': round(conf, 4),
                'children': children,
                'child_of': sub,
            })
        self._carry([g for g in galaxies], old_gals)
        # 继承后以旧名重新给 id 槽位无影响；children 无继承先留空
        assignments = {}
        sub_assign = {}
        for g in galaxies:
            idx = groups[g['cluster']]
            for i in idx:
                assignments[src[i]] = g['id']
            child_map = g.pop('child_of', {}) or {}
            for s, cid in child_map.items():
                sub_assign[s] = cid
        # 为了 children 的 id 与子星系文档能对应，把 sub 映射按 child id 写回
        for g in galaxies:
            if g['children']:
                for child in g['children']:
                    child['parent_id'] = g['id']
                    child['level'] = 2
        pending = 0
        for g in galaxies:
            idx = groups[g['cluster']]
            if len(idx):
                sims = X[idx] @ np.asarray(g['centroid'], dtype='float32')
                pending += int((sims < PENDING_CONFIDENCE).sum())
        return {'galaxies': galaxies, 'assignments': assignments,
                'assignments_sub': sub_assign, 'pending': pending}

    def _layer(self, docs: list[str], X, parent_id: str, mechanism: str, texts: dict):
        """单星系 >2000 篇：按 ceil(n/1000) 再聚一层子星系，返回 (children, src->child)。"""
        import math as _m
        import numpy as np

        k = max(2, min(6, int(_m.ceil(len(docs) / 1000.0))))
        labels, cent = self._kmeans(X, k, seed=7, iters=20)
        children = []
        sub: dict[str, str] = {}
        order = sorted(range(k), key=lambda c: -int((labels == c).sum()))
        for rank, c in enumerate(order):
            idx = np.where(labels == c)[0]
            if not len(idx):
                continue
            cdocs = [docs[i] for i in idx]
            cid = '%s-%02d' % (parent_id, rank + 1)
            if mechanism == 'ai':
                name, desc = self._ai_name(cdocs, texts, 'business', rank + 1)
            else:
                name, desc = self._fast_name(cdocs, texts, rank + 1)
            children.append({'id': cid, 'cluster': int(c), 'name': name, 'name_ai': name,
                             'desc': desc, 'n': len(cdocs), 'level': 2,
                             'parent_id': parent_id,
                             'centroid': [round(float(x), 6) for x in cent[c]],
                             'samples': cdocs[:5]})
            for i in idx:
                sub[docs[i]] = cid
        return children, sub

    def _build_dialogue(self, src, X, labels, cent, mechanism, texts, old_children, tick):
        import numpy as np

        k = int(cent.shape[0])
        order = sorted(range(k), key=lambda c: -int((labels == c).sum()))
        groups = {c: np.where(labels == c)[0] for c in range(k)}
        children = []
        for rank, c in enumerate(order):
            idx = groups[c]
            if not len(idx):
                continue
            docs = [src[i] for i in idx]
            if mechanism == 'ai':
                name, desc = self._ai_name(docs, texts, 'dialogue', rank + 1)
            else:
                name, desc = self._fast_name(docs, texts, rank + 1)
            gid = 'd%02d' % (rank + 1)
            sims = X[idx] @ cent[c]
            children.append({
                'id': gid, 'cluster': int(c), 'name': name, 'name_ai': name,
                'desc': desc, 'n': len(docs), 'level': 2, 'parent_id': 'conv',
                'centroid': [round(float(x), 6) for x in cent[c]],
                'samples': docs[:5],
                'confidence': round(float(sims.mean()) if len(sims) else 0.0, 4),
                'fold': ('值守' in name or '值班' in name),
            })
        self._carry(children, old_children)
        # 继承旧名后按最终名字重算折叠标记（值守/值班默认折叠）
        for g in children:
            g['fold'] = ('值守' in str(g.get('name') or '')
                         or '值班' in str(g.get('name') or ''))
        assignments = {}
        pending = 0
        for g in children:
            for i in groups[g['cluster']]:
                assignments[src[i]] = g['id']
            if len(groups[g['cluster']]):
                sims = X[groups[g['cluster']]] @ cent[g['cluster']]
                pending += int((sims < PENDING_CONFIDENCE).sum())
        dialogue = {
            'id': 'conv', 'name': '对话记录', 'name_ai': '对话记录',
            'desc': '独立顶层星系 · %d 个会话，下面再分子类' % len(src),
            'n': len(src), 'level': 1, 'parent_id': None, 'children': children,
            'assignments': assignments, 'pending': pending,
        }
        return dialogue

    # ------------------------------------------------------------------ 应用/回滚
    def apply(self) -> dict:
        with self._lock:
            draft = self.draft()
            if not draft:
                raise ClassifyError('没有待应用的分类草稿，请先开始分类')
            cur = self.current()
            if cur and int(draft.get('version') or 0) <= int(cur.get('version') or 0):
                raise ClassifyError('这份草稿已过期（当前版本更新），请重新开始分类')
            if cur:
                self.versions_dir.mkdir(parents=True, exist_ok=True)
                self._write(self.versions_dir / ('v%s.json' % cur.get('version')),
                            cur)
            self._write(self.current_path, draft)
            try:
                self.draft_path.unlink()
            except OSError:
                pass
            self._history({'action': 'apply', 'version': draft.get('version'),
                           'mechanism': draft.get('mechanism'), 'k': draft.get('k'),
                           'dialogue_k': draft.get('dialogue_k'),
                           'galaxies': len(draft['business']['galaxies']),
                           'dialogue_children': len(draft['dialogue']['children'])})
        return {'ok': True, 'current': self._summary(self.current())}

    def discard_draft(self) -> dict:
        try:
            self.draft_path.unlink()
        except OSError:
            pass
        self._set_state(status='idle', stage='idle', progress=0.0, message='已放弃草稿')
        return {'ok': True}

    def rollback(self) -> dict:
        with self._lock:
            cur = self.current()
            candidates = []
            if self.versions_dir.exists():
                # 兼容旧文件名 rollback-*.json；新快照统一写 v<版本>-<时间>.json，
                # 并保留已恢复版本的文件，连续回滚才能在历史之间自由来回（B-13）。
                for p in self.versions_dir.glob('*.json'):
                    doc = self._read(p, None)
                    if not isinstance(doc, dict) or not doc.get('version'):
                        continue
                    if cur and doc.get('version') == cur.get('version'):
                        continue
                    candidates.append((p, doc))
            candidates.sort(key=lambda item: item[0].stat().st_mtime, reverse=True)
            if not candidates:
                raise ClassifyError('没有可回滚的历史版本')
            prev = candidates[0][1]
            if cur:
                self.versions_dir.mkdir(parents=True, exist_ok=True)
                base = self.versions_dir / ('v%s.json' % cur.get('version'))
                target = base
                if target.exists():
                    stamp = time.strftime('%Y%m%d-%H%M%S')
                    target = self.versions_dir / ('v%s-%s.json' % (cur.get('version'), stamp))
                    n = 1
                    while target.exists():
                        target = self.versions_dir / ('v%s-%s-%d.json' % (cur.get('version'), stamp, n))
                        n += 1
                self._write(target, cur)
            self._write(self.current_path, prev)
            self._history({'action': 'rollback', 'version': prev.get('version')})
        return {'ok': True, 'current': self._summary(self.current())}

    # ------------------------------------------------------------------ 改名
    def _ref(self, doc: dict, gid: str) -> dict | None:
        for g in (doc.get('business') or {}).get('galaxies') or []:
            if g.get('id') == gid:
                return g
            for ch in g.get('children') or []:
                if ch.get('id') == gid:
                    return ch
        for g in (doc.get('dialogue') or {}).get('children') or []:
            if g.get('id') == gid:
                return g
        if gid == (doc.get('dialogue') or {}).get('id'):
            return doc.get('dialogue')
        return None

    def _all_galaxies(self, doc: dict) -> list[dict]:
        out = []
        for g in (doc.get('business') or {}).get('galaxies') or []:
            out.append(g)
            out.extend(g.get('children') or [])
        out.extend((doc.get('dialogue') or {}).get('children') or [])
        return out

    def _apply_name(self, g: dict, name: str) -> None:
        """在已解析的文档上改一个星系名（调用方持锁）。"""
        prev = g.get('name')
        if name == prev:
            return
        hist = list(g.get('name_history') or [])
        hist.append({'name': prev, 'by': 'user', 'at': _now()})
        g['name_history'] = hist
        g['name'] = name
        g['renamed_by'] = 'user'
        g['renamed_at'] = _now()
        if not g.get('name_ai'):
            g['name_ai'] = prev or name
        # name_ai 永不覆盖；search_aliases 只做命中，不参与计算
        aliases = list(g.get('search_aliases') or [])
        for n in (g.get('name_ai'), prev, name):
            if n and n not in aliases:
                aliases.append(n)
        g['search_aliases'] = aliases

    def rename(self, galaxy_id: str, raw_name: str, *, draft: bool = False) -> dict:
        name = valid_name(raw_name)
        with self._lock:
            doc = self.draft() if draft else self.current()
            if not doc:
                raise ClassifyError('当前没有分类结果')
            g = self._ref(doc, str(galaxy_id))
            if g is None:
                raise ClassifyError('找不到星系：%s' % galaxy_id)
            self._apply_name(g, name)
            doc['search_aliases'] = self._alias_map(doc)
            self._write(self.draft_path if draft else self.current_path, doc)
        return {'ok': True, 'galaxy': {'id': g.get('id'), 'name': name,
                                      'name_ai': g.get('name_ai'),
                                      'duplicates': self._duplicates(doc, g, name)},
                'duplicates': self._duplicates(doc, g, name)}

    def restore_name(self, galaxy_id: str, *, draft: bool = False) -> dict:
        with self._lock:
            doc = self.draft() if draft else self.current()
            if not doc:
                raise ClassifyError('当前没有分类结果')
            g = self._ref(doc, str(galaxy_id))
            if g is None:
                raise ClassifyError('找不到星系：%s' % galaxy_id)
            prev = g.get('name')
            ai = g.get('name_ai') or g.get('name')
            if ai and ai != prev:
                hist = list(g.get('name_history') or [])
                hist.append({'name': prev, 'by': 'user', 'at': _now()})
                g['name_history'] = hist
                g['name'] = ai
                g['renamed_by'] = 'ai'
                g['renamed_at'] = _now()
            g['search_aliases'] = list(dict.fromkeys(
                x for x in [g.get('name_ai'), prev, g.get('name')] if x))
            doc['search_aliases'] = self._alias_map(doc)
            self._write(self.draft_path if draft else self.current_path, doc)
        return {'ok': True, 'galaxy': {'id': g.get('id'), 'name': g.get('name'),
                                      'name_ai': g.get('name_ai')}}

    @staticmethod
    def _duplicates(doc: dict, self_g: dict, name: str) -> list[str]:
        others = []
        for g in ClassifyService._all_galaxies_static(doc):
            if g is self_g or g.get('id') == self_g.get('id'):
                continue
            if g.get('name') == name:
                others.append(str(g.get('id')))
        return others

    @staticmethod
    def _all_galaxies_static(doc: dict) -> list[dict]:
        out = []
        for g in (doc.get('business') or {}).get('galaxies') or []:
            out.append(g)
            out.extend(g.get('children') or [])
        out.extend((doc.get('dialogue') or {}).get('children') or [])
        return out

    @staticmethod
    def _alias_map(doc: dict) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for g in ClassifyService._all_galaxies_static(doc):
            names = [g.get('name'), g.get('name_ai')] + list(g.get('search_aliases') or [])
            for n in names:
                if not n:
                    continue
                ids = out.setdefault(str(n), [])
                if g.get('id') not in ids:
                    ids.append(str(g.get('id')))
        return out

    def save_draft_names(self, names: dict) -> dict:
        """草稿阶段批量改名（先整体校验，再一次落盘，避免部分保存）。"""
        if not isinstance(names, dict) or not names:
            raise ClassifyError('没有要保存的名称')
        with self._lock:
            doc = self.draft()
            if not doc:
                raise ClassifyError('当前没有分类结果')
            resolved = []
            for gid, raw in names.items():
                name = valid_name(raw)
                g = self._ref(doc, str(gid))
                if g is None:
                    raise ClassifyError('找不到星系：%s' % gid)
                resolved.append((str(gid), g, name))
            out = []
            for gid, g, name in resolved:
                self._apply_name(g, name)
                out.append({'id': gid, 'name': name,
                            'duplicates': self._duplicates(doc, g, name)})
            doc['search_aliases'] = self._alias_map(doc)
            self._write(self.draft_path, doc)
        return {'ok': True, 'saved': out}

    def history(self, limit: int = 30) -> list[dict]:
        path = self.data_dir / 'history.jsonl'
        rows: list[dict] = []
        try:
            with open(path, 'r', encoding='utf-8') as f:
                for line in f:
                    try:
                        rows.append(json.loads(line))
                    except ValueError:
                        continue
        except OSError:
            return []
        return rows[-max(1, int(limit)):][::-1]

    def health(self) -> dict:
        doc = self.current()
        if not doc:
            return {'ok': True, 'ready': False}
        import numpy as np

        cur = self._summary(doc)
        rows = []
        for g in (doc.get('business') or {}).get('galaxies') or []:
            rows.append({'id': g.get('id'), 'name': g.get('name'), 'n': g.get('n'),
                         'confidence': g.get('confidence'), 'kind': 'galaxy'})
        for g in (doc.get('dialogue') or {}).get('children') or []:
            rows.append({'id': g.get('id'), 'name': g.get('name'), 'n': g.get('n'),
                         'confidence': g.get('confidence'), 'kind': 'topic',
                         'fold': bool(g.get('fold'))})
        rows.sort(key=lambda x: -(x.get('n') or 0))
        return {
            'ok': True, 'ready': True, 'version': doc.get('version'),
            'docs_total': doc.get('docs_total'),
            'business_docs': (doc.get('business') or {}).get('n'),
            'dialogue_docs': (doc.get('dialogue') or {}).get('n'),
            'galaxies': len(rows),
            'pending': doc.get('pending') or {},
            'duplicate_names': cur.get('duplicate_names') or [],
            'rows': rows,
            'aliases': list((doc.get('search_aliases') or {}).keys())[:200],
        }
