import importlib.util, os, tempfile
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))

def load_mod(name, fn):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, fn))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

def sample(mod):
    return mod.BM25Fast(
        {'甲': 0, '乙': 1},
        np.array([0, 1, 0], dtype=np.int32),
        np.array([0, 1, 2, 2], dtype=np.int64),
        np.array([1.0, 1.0, 1.0], dtype=np.float32),
        np.array([1.0, 1.0], dtype=np.float32),
        np.array([2.0, 1.0], dtype=np.float32),
    )

for label, fn in [('OLD_HEAD', 'old_bm25_fast.py'), ('FIXED', 'new_bm25_fast.py')]:
    mod = load_mod('m_' + label, fn)
    d = tempfile.mkdtemp(prefix='kb-bm25-' + label + '-')
    mod.save(sample(mod), [{'id': 'a'}], d)
    loaded, meta = mod.load(d)
    print(label, 'load_type=', type(loaded.indices).__name__)
    try:
        mod.save(sample(mod), meta, d)
        print(label, 'REBUILD_SAVE=OK')
    except Exception as e:
        print(label, 'REBUILD_SAVE=FAIL', type(e).__name__, repr(e))
