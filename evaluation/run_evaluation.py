"""Offline-by-default independent-stage planner. No live evaluation is authorized now."""
import argparse
from datetime import datetime,timezone
import json
from evaluation.paths import ROOT,STAGES,within
from evaluation.safety import isolated_runtime,EvaluationBlocked
from evaluation.loaders import load_stage,read_json
from evaluation.runners.common import planned_result,save_results
from evaluation.runners.contracts import ADAPTER_REQUIREMENTS


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage",choices=(*STAGES,"all"),default="all")
    parser.add_argument("--mode",choices=("plan","live"),default="plan")
    parser.add_argument("--pilot",action="store_true")
    parser.add_argument("--limit",type=int)
    parser.add_argument("--max-requests",type=int,default=5)
    parser.add_argument("--enable-provider-calls",action="store_true")
    parser.add_argument("--config",default="config/evaluation.json")
    parser.add_argument("--output",help="New directory under evaluation/reports/; no overwrites")
    args=parser.parse_args(argv)
    if args.limit is not None and args.limit<1: parser.error("limit must be positive")
    config=read_json(str(within(ROOT/args.config,ROOT/"config").relative_to(ROOT)))
    run_id=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    results=[];blocked=False
    stages=STAGES if args.stage=="all" else (args.stage,)
    with isolated_runtime():
        for stage in stages:
            cases=load_stage(stage)
            limit=args.limit or (config["pilot_cases"] if args.pilot else len(cases))
            cases=cases[:limit]
            if args.mode=="live":
                if stage!="whisper":
                    results.extend(planned_result(stage,c,run_id,blocked_reason="LIVE_ADAPTER_NOT_IMPLEMENTED") for c in cases)
                    blocked=True;continue
                from evaluation.runners.whisper import preflight
                try: preflight(cases,config,enabled=args.enable_provider_calls,max_requests=args.max_requests)
                except EvaluationBlocked as exc:
                    results.extend(planned_result(stage,c,run_id,blocked_reason=str(exc).split(":")[0]) for c in cases)
                    blocked=True;continue
                # Exit offline guard only after all required gates pass below.
                results=None
                break
            results.extend(planned_result(stage,c,run_id) for c in cases)
    if results is None:
        if args.stage!="whisper": raise SystemExit("Live execution requires one explicit stage")
        from evaluation.runners.whisper import execute
        try:
            with isolated_runtime(network=True): results=execute(cases,config,run_id=run_id,max_requests=args.max_requests)
        except EvaluationBlocked as exc:
            results=[planned_result("whisper",c,run_id,blocked_reason=str(exc)) for c in cases];blocked=True
    directory=save_results(results,args.output or f"reports/{run_id}-{args.mode}")
    print(json.dumps({"mode":args.mode,"result_count":len(results),"statuses":{status:sum(r.status==status for r in results) for status in {r.status for r in results}},"provider_requests":sum(r.request_attempts for r in results),"output":str(directory.relative_to(ROOT)),"adapter_requirements":{k:v for k,v in ADAPTER_REQUIREMENTS.items() if k in stages}},ensure_ascii=False,indent=2))
    return 2 if blocked or any(r.status in {"FAILED","BLOCKED"} for r in results) else 0


if __name__=="__main__": raise SystemExit(main())
