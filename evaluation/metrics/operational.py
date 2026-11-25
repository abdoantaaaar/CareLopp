def latency_summary(values):
    valid = sorted(float(v) for v in values if v is not None)
    import math
    if any(v < 0 or not math.isfinite(v) for v in valid): raise ValueError("Latency must be finite and nonnegative")
    if not valid: return {"count": 0, "mean_ms": None, "p50_ms": None, "p95_ms": None}
    return {"count": len(valid), "mean_ms": sum(valid)/len(valid),
            "p50_ms": valid[max(0,math.ceil(len(valid)*.5)-1)], "p95_ms": valid[math.ceil(len(valid)*.95)-1]}


def api_success_rate(successes, attempts):
    if not 0 <= successes <= attempts: raise ValueError("Invalid request counts")
    return successes/attempts if attempts else None
