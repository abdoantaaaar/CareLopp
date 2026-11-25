"""Trace/contract proxies. A correct tool trace does not prove a grounded answer."""
from evaluation.metrics.structured import human_claim_metrics


def tool_trace_metrics(case, calls, *, argument_models):
    terminal={"submit_doctor_answer","json"}
    actual=[c["name"] for c in calls if c["name"] not in terminal]
    acceptable=[[t for t in p["tools"] if t not in terminal] for p in case["accepted_paths"]]
    valid=0;constrained=0;constraints=0
    for call in calls:
        name=call["name"]
        if name in terminal: continue
        model=argument_models.get(name)
        try:
            parsed=model.model_validate(call["arguments"]).model_dump(mode="json") if model else None
        except (ValueError,TypeError): parsed=None
        valid+=int(parsed is not None)
        for key,expected in case["required_arguments"].get(name,{}).items():
            constraints+=1;constrained+=int(parsed is not None and parsed.get(key)==expected)
    expected_tool_names={t for path in acceptable for t in path}
    missing_constraints=sum(len(v) for tool,v in case["required_arguments"].items() if tool not in actual)
    constraints+=missing_constraints
    return {"accepted_tool_sequence":float(actual in acceptable),
            "tool_argument_schema_accuracy":valid/len(actual) if actual else None,
            "required_argument_accuracy":constrained/constraints if constraints else None,
            "tool_name_precision":sum(n in expected_tool_names for n in actual)/len(actual) if actual else None}


def source_metrics(actual_visit_ids, expected_visit_ids, authorized_visit_ids):
    actual,expected,authorized=map(set,(actual_visit_ids,expected_visit_ids,authorized_visit_ids))
    return {"authorized_source_fraction":len(actual&authorized)/len(actual) if actual else None,
            "expected_source_recall":len(actual&expected)/len(expected) if expected else None,
            "unauthorized_source_count":len(actual-authorized)}


def human_task_metrics(rows):
    """None means not adjudicated. Do not turn missing listening/review into zero."""
    def rate(field):
        known=[r[field] for r in rows if r.get(field) is not None]
        if any(type(v) is not bool for v in known): raise ValueError("Human decisions must be boolean or null")
        return sum(known)/len(known) if known else None
    return {"human_task_success_rate":rate("task_success"),"human_grounded_answer_correctness":rate("grounded_correct"),"human_multiturn_context_accuracy":rate("context_correct")}
