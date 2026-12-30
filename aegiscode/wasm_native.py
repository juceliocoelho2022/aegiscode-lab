"""Explicitly trusted native cdylib benchmark, executed in a separate process."""
import ctypes
import json
import sys
import time
import statistics

VECTORS = [(7,9,30),(0,0,0),(-8,5,-19),(-6,-7,-25),(1000,1000,4000),(3,-9,0)]
ITERATIONS = 100_000

def expected_checksum():
    return sum(3*(i%1001-500)+(i%97-48) for i in range(ITERATIONS))

def evaluate(path):
    start=time.perf_counter()
    lib=ctypes.CDLL(path)
    load_ms=(time.perf_counter()-start)*1000
    f=lib.aegis_score
    f.argtypes=(ctypes.c_int32,ctypes.c_int32)
    f.restype=ctypes.c_int32
    trap=getattr(lib,"blood_last_trap_code",None)
    if trap:
        trap.argtypes=()
        trap.restype=ctypes.c_int32
    cases=[dict(a=a,b=b,expected=expected,actual=f(a,b)) for a,b,expected in VECTORS]
    if any(c["expected"]!=c["actual"] for c in cases) or (trap and trap()):
        raise ValueError("Vetores ABI divergentes ou trap")
    for i in range(1000):
        f(i%1001-500,i%97-48)
    samples=[]
    for _ in range(3):
        start=time.perf_counter()
        checksum=sum(f(i%1001-500,i%97-48) for i in range(ITERATIONS))
        samples.append((time.perf_counter()-start)*1000)
        if checksum!=expected_checksum() or (trap and trap()):
            raise ValueError("Checksum divergente ou trap")
    return dict(status="PASS",cases=cases,iterations=ITERATIONS,checksum=checksum,
                load_ms=load_ms,samples_ms=samples,median_ms=statistics.median(samples),
                runtime="Python ctypes "+sys.version.split()[0])

if __name__=="__main__":
    try:
        print(json.dumps(evaluate(sys.argv[1])))
    except (ValueError,OSError,AttributeError) as exc:
        print(str(exc),file=sys.stderr)
        raise SystemExit(1)
