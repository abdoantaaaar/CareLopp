from __future__ import annotations
from datetime import datetime,timezone
import csv
import json
import re
from hashlib import sha256
from evaluation.paths import ROOT,within
from evaluation.integrations import INTEGRATIONS
from evaluation.schemas import EvaluationResult


def sanitize(value):
    """Defence in depth for reports. Never serialize SDK requests/exceptions/settings."""
    if isinstance(value,dict):
        return {k:('[REDACTED]' if any(word in k.lower() for word in ("api_key","authorization","password","access_token","database_url","jwt")) else sanitize(v)) for k,v in value.items()}
    if isinstance(value,list): return [sanitize(v) for v in value]
    if isinstance(value,str):
        value=re.sub(r"(?i)Bearer\s+\S+","Bearer [REDACTED]",value)
        value=re.sub(r"\b(?:sk-or-v1-|sk-|gsk_)[A-Za-z0-9_-]+","[REDACTED]",value)
        value=re.sub(r"(?:postgres(?:ql)?(?:\+psycopg)?://)\S+","[REDACTED DATABASE URL]",value)
        value=re.sub(r"eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+","[REDACTED TOKEN]",value)
    return value


def planned_result(stage,case,run_id,*,blocked_reason=None):
    metadata=INTEGRATIONS[stage]
    expected=case.ground_truth.model_dump(mode="json") if stage=="whisper" else case.expected_story.model_dump(mode="json") if stage=="patient_llm" else {"behavior":case.expected_behavior,"facts":case.expected_facts} if stage=="doctor_agent" else {"relevant_report_ids":case.relevant_report_ids,"grades":case.relevance_grades} if stage=="rag" else {"text":case.text,"human_ratings":case.ratings}
    return EvaluationResult(test_id=case.id,stage=stage,run_id=run_id,timestamp=datetime.now(timezone.utc),status="BLOCKED" if blocked_reason else "NOT_EXECUTED",provider=metadata["provider"],model=metadata["model"],expected=expected,error_category=blocked_reason)


def save_results(results,relative):
    base=within(ROOT/relative,ROOT/"reports")
    base.mkdir(parents=True,exist_ok=False)
    rows=[sanitize(EvaluationResult.model_validate(r.model_dump()).model_dump(mode="json")) for r in results]
    (base/"results.json").write_text(json.dumps(rows,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    metadata={"created_at":datetime.now(timezone.utc).isoformat(),
              "dataset_manifest_sha256":sha256((ROOT/"datasets/manifest.json").read_bytes()).hexdigest(),
              "evaluation_python_sha256":{str(p.relative_to(ROOT)).replace("\\","/"):sha256(p.read_bytes()).hexdigest() for p in sorted(ROOT.rglob("*.py"))},
              "integration_discovery_sha256":sha256((ROOT/"reports/integration_discovery.json").read_bytes()).hexdigest() if (ROOT/"reports/integration_discovery.json").exists() else None,
              "provider_requests":sum(r.request_attempts for r in results),
              "states":{status:sum(r.status==status for r in results) for status in sorted({r.status for r in results})},
              "interpretation":"Plans contain no measured model outputs; public model fields are audited snapshot unless an actual request was executed"}
    (base/"metadata.json").write_text(json.dumps(metadata,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    fields=list(EvaluationResult.model_fields)
    with (base/"results.csv").open("w",encoding="utf-8-sig",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=fields);writer.writeheader()
        for row in rows:
            writer.writerow({k:json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list)) else v for k,v in row.items()})
    return base
