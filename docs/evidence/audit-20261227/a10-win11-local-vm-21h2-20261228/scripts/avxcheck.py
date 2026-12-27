import ctypes, sys, sysconfig
print('PY', sys.version)
print('PLATFORM', sysconfig.get_platform())
k = ctypes.windll.kernel32
for name, idx in (('SSE4.2', 38), ('AVX', 39), ('AVX2', 40)):
    print(name, bool(k.IsProcessorFeaturePresent(idx)))
