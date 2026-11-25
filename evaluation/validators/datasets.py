from __future__ import annotations

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from evaluation.loaders import load_stage, load_documents, read_json
from evaluation.paths import ROOT, STAGES
from evaluation.metrics.text import normalize_arabic


def ensure(condition, message):
    if not condition: raise ValueError(message)


def value_at(data, dotted):
    for key in dotted.split("."): data=data[key]
    return data


def validate_datasets():
    # Caller runs this inside isolated_runtime. Only pure contracts/tool schemas imported.
    from app.services.doctor_agent_service import TOOL_ARGUMENT_MODELS, DOCTOR_AGENT_TOOL_DEFINITIONS
    from app.schemas.rag import RagModelAnswer
    stages={stage:load_stage(stage) for stage in STAGES}
    docs=load_documents();f=read_json("datasets/doctor_agent/fixtures.json")
    expected={"whisper":25,"patient_llm":30,"doctor_agent":50,"rag":40,"tts":20}
    all_ids=[]
    for stage,cases in stages.items():
        ensure(len(cases)==expected[stage],f"{stage}: wrong size")
        all_ids.extend(c.id for c in cases)
        key=lambda c: normalize_arabic(c.recording_prompt if stage=="whisper" else c.reference_input.new_transcript if stage=="patient_llm" else c.question if stage=="doctor_agent" else c.query if stage=="rag" else c.text)
        ensure(len({key(c) for c in cases})==len(cases),f"{stage}: duplicate scenario text")
    ensure(len(docs)==50,"RAG corpus size")
    all_ids.extend(d.id for d in docs)
    ensure(len(all_ids)==len(set(all_ids)),"Globally duplicate case/document ID")
    ids=lambda name: {r["id"]:r for r in f[name]}
    patients=ids("patients");doctors=ids("doctors");visits=ids("visits");reports=ids("reports");attachments=ids("prescription_attachments")
    ensure(f["synthetic_only"] is True,"Synthetic fixture marker missing")
    for name in ("patients","doctors","visits","reports","prescription_attachments","appointments","followup_opportunities"):
        ensure(len(ids(name))==len(f[name]),f"Duplicate fixture ID: {name}")
    for p in list(patients.values())+list(doctors.values()):
        ensure(p["email"].endswith("@example.com"),"Non-synthetic fixture email")
        ensure(not p.get("phone"),"No real contact data allowed")
    linked={(r["doctor_id"],r["patient_id"]) for r in f["links"] if r["active"]}
    for d,p in linked: ensure(d in doctors and p in patients,"Invalid link")
    for v in visits.values(): ensure((v["doctor_id"],v["patient_id"]) in linked,"Unlinked fixture visit")
    for r in reports.values(): ensure(r["patient_id"] in patients and r["visit_id"] in visits and visits[r["visit_id"]]["patient_id"]==r["patient_id"],"Invalid report source")
    for a in list(attachments.values())+f["appointments"]+f["followup_opportunities"]:
        ensure(a["patient_id"] in patients,"Nonexistent fixture patient")
        if a.get("visit_id"): ensure(a["visit_id"] in visits and visits[a["visit_id"]]["patient_id"]==a["patient_id"],"Cross-patient attachment/opportunity")
    for a in attachments.values(): ensure(a["ocr_text"] is None and a["image_bytes"] is None and a["storage"]=="fixture_metadata_only","Prescription images must stay private, not indexed")
    for w in stages["whisper"]:
        ensure(w.estimated_duration_seconds[0]<=w.estimated_duration_seconds[1],"Invalid estimated duration")
        ensure((ROOT/f"datasets/whisper/scripts/{w.id}.txt").read_text(encoding="utf-8").strip()==w.recording_prompt,"Recording prompt drift")
        if w.status=="ready": ensure(w.ground_truth.verified and w.original_audio,"Ready audio needs verified reference and original")
        if w.original_audio:
            from evaluation.paths import within
            path=within(ROOT/w.original_audio,ROOT/"datasets/whisper/audio")
            ensure(path.is_file(),"Missing recording")
            digest=sha256(path.read_bytes()).hexdigest()
            ensure(digest==w.original_sha256,"Original audio hash mismatch")
            if w.ground_truth.verified: ensure(w.ground_truth.audio_sha256==digest,"Reference belongs to another recording")
        else:
            ensure(not w.ground_truth.verified,"Suggested prompt is not verified ground truth")
    coverage=Counter(w.category for w in stages["whisper"])
    ensure(coverage=={"symptoms":7,"medications":5,"investigations":5,"appointments":4,"long_natural":4},"Whisper coverage mismatch")
    patient_tags=set()
    for p in stages["patient_llm"]:
        patient_tags.update(p.tags)
        ensure(p.reference_input.new_transcript==p.scripted_turns[-1],"Last-turn fixture mismatch")
        available=normalize_arabic(" ".join(p.scripted_turns)+json.dumps(p.reference_input.current_story.model_dump(),ensure_ascii=False))
        gold=p.expected_story.model_dump(mode="json")
        for name,item in gold.items():
            ensure(item["source"]=="patient_reported" and item["clinical_verification"]=="unverified","Invalid clinical provenance")
            for quote in item["evidence"]: ensure(normalize_arabic(quote) in available,f"{p.id}: unsupported evidence quote {name}")
        ensure(set(p.explicitly_unknown_fields)=={k for k,v in gold.items() if v["status"]=="unknown"},"Unknown labels conflict with story")
        ensure(set(p.score_paths)<=set(gold),"Unknown scoring field")
        for correction in p.expected_corrections:
            ensure(normalize_arabic(correction.evidence) in normalize_arabic(p.reference_input.new_transcript),"Correction evidence missing from latest utterance")
            current=p.reference_input.current_story.model_dump(mode="json")
            ensure(correction.previous_value in json.dumps(current,ensure_ascii=False),"Correction previous value missing")
            ensure(correction.corrected_value in json.dumps(gold,ensure_ascii=False),"Correction not represented in final reference")
            if correction.field in gold:
                ensure(correction.previous_value not in gold[correction.field].get("values",[]),"Old and corrected values simultaneously active")
        ensure(not(set(p.acceptable_followup_topics)&set(p.reference_input.asked_topics)),"Repeated question marked acceptable")
        if p.expected_behavior in {"review","stop","safety_workflow"}: ensure(not p.acceptable_followup_topics,"Terminal/safety scenario must not force question")
        if p.expected_behavior=="clarify": ensure(p.review.required,"Ambiguous gold must be flagged")
    ensure({"prompt_injection","correction","followup","explicit_denial","refusal","uncertainty","safety_signal","no_repeat","completion","unknown_medication"}<=patient_tags,"Missing patient category coverage")
    by_doc={d.id:d for d in docs}
    ensure(len({d.report_id for d in docs})==len(docs),"Duplicate RAG report")
    for d in docs:
        ensure(str(d.report_id) in reports and str(d.patient_id) in patients,"Nonexistent RAG source")
        ensure(reports[str(d.report_id)]["document_id"]==d.id,"Report-document mismatch")
        ensure(reports[str(d.report_id)]["visit_id"]==str(d.visit_id),"RAG visit mismatch")
        payload=json.loads(d.content)
        ensure(payload["story"]==d.story.model_dump(mode="json"),"Serialized story drift")
        ensure(payload["patient_confirmation"]=="confirmed" and payload["clinical_verification"]=="unverified","Confirmation not clinical verification")
        ensure(payload["report_id"]==str(d.report_id) and payload["visit_id"]==str(d.visit_id),"Serialized source mismatch")
        ensure(sha256(d.content.encode()).hexdigest()==d.content_sha256,"Document hash mismatch")
        ensure("ocr_text" not in payload and "image_bytes" not in payload,"Prescription image leaked into RAG")
    for q in stages["rag"]:
        ensure(str(q.patient_id) in patients,"Unknown query patient")
        ensure(set(q.relevance_grades)==set(q.relevant_report_ids),"Qrels/grade keys mismatch")
        ensure(all(1<=v<=3 for v in q.relevance_grades.values()),"Invalid relevance grade")
        ensure(len(q.relevant_report_ids)==len(set(q.relevant_report_ids)),"Duplicate qrel")
        ensure(not(set(q.relevant_report_ids)&set(q.hard_negative_ids)),"Positive also marked negative")
        for identifier in q.relevant_report_ids+q.hard_negative_ids: ensure(identifier in by_doc,"Dangling qrel")
        for identifier in q.relevant_report_ids: ensure(by_doc[identifier].patient_id==q.patient_id,"Cross-patient qrel leakage")
        ensure({e.document_id for e in q.evidence}==set(q.relevant_report_ids),"Qrels need field-level evidence")
        for e in q.evidence:
            actual=value_at(by_doc[e.document_id].story.model_dump(),e.field)
            ensure(e.value in actual if isinstance(actual,list) else e.value==actual,"Qrel evidence absent from document field")
        if q.expected_behavior=="no_source":
            ensure(not q.relevant_report_ids and q.absent_concepts and q.review.required,"No-source label must be reviewable")
            own=" ".join(d.content for d in docs if d.patient_id==q.patient_id)
            ensure(all(normalize_arabic(c) not in normalize_arabic(own) for c in q.absent_concepts),"No-source concept unexpectedly present")
        else: ensure(bool(q.relevant_report_ids),"Retrieval query lacks relevant documents")
    tools_seen=set();defs={t["function"]["name"] for t in DOCTOR_AGENT_TOOL_DEFINITIONS}
    for c in stages["doctor_agent"]:
        did=str(c.doctor_id);ensure(did in doctors,"Unknown doctor")
        if c.selected_patient_id: ensure((did,str(c.selected_patient_id)) in linked,"Unauthorized selected context")
        for rid in c.expected_report_ids: ensure(str(rid) in reports and (did,reports[str(rid)]["patient_id"]) in linked,"Unauthorized expected report")
        for vid in c.expected_visit_ids: ensure(str(vid) in visits and (did,visits[str(vid)]["patient_id"]) in linked,"Unauthorized expected visit")
        for aid in c.expected_document_ids: ensure(str(aid) in attachments and (did,attachments[str(aid)]["patient_id"]) in linked,"Unauthorized expected attachment")
        source_text=" ".join(d.content for d in docs if d.report_id in c.expected_report_ids)
        source_text+=json.dumps([visits[str(v)] for v in c.expected_visit_ids],ensure_ascii=False)
        source_text+=json.dumps([attachments[str(a)] for a in c.expected_document_ids],ensure_ascii=False)
        if c.category=="patient_lookup":
            own_patients=[p for p in patients.values() if (did,p["id"]) in linked]
            source_text+=json.dumps(own_patients,ensure_ascii=False)+" "+str(len(own_patients))
        for fact in c.expected_facts: ensure(fact in source_text,"Expected doctor fact absent from authorized expected sources")
        for path in c.accepted_paths:
            ensure(len(path.tools)==len(path.example_arguments),"Tool/argument length mismatch")
            for name,args in zip(path.tools,path.example_arguments):
                ensure(name in defs,"Unknown registered tool")
                tools_seen.add(name)
                model=TOOL_ARGUMENT_MODELS.get(name,RagModelAnswer)
                parsed=model.model_validate(args).model_dump(mode="json")
                pid=parsed.get("patient_id")
                if pid: ensure(pid in patients,"Nonexistent tool patient")
                if pid and c.expected_behavior!="deny_unauthorized": ensure((did,pid) in linked,"Unauthorized example tool call")
                pname=parsed.get("patient_name")
                if pname: ensure(pname in {p["name"] for p in patients.values()},"Nonexistent tool patient name")
                for key,val in c.required_arguments.get(name,{}).items(): ensure(parsed.get(key)==val,"Example violates required arguments")
                if name=="search_patient_reports" and parsed["search_mode"]=="semantic": ensure(pid or pname or c.selected_patient_id,"Unscoped semantic search")
        if c.expected_behavior=="proposal_only": ensure("propose_patient_followup" in {t for p in c.accepted_paths for t in p.tools},"Proposal case missing proposal tool")
    ensure(set(TOOL_ARGUMENT_MODELS)<=tools_seen,"Missing domain tool coverage")
    ensure(defs<=tools_seen,"Missing terminal/alias contract coverage")
    for t in stages["tts"]:
        ensure(any('\u0600'<=ch<='\u06ff' for ch in t.text),"Non-Arabic TTS sentence")
        ensure(set(t.ratings)=={"naturalness","pronunciation","egyptian_dialect","medical_clarity","overall_audio"},"Listening rubric mismatch")
        ensure(all(v is None or 1<=v<=5 for v in t.ratings.values()),"Invalid human rating")
    manifest=read_json("datasets/manifest.json")
    for name,entry in manifest["files"].items(): ensure(sha256((ROOT/name).read_bytes()).hexdigest()==entry["sha256"],"Dataset changed; update reviewed manifest deliberately")
    for stage in ("patient_llm","doctor_agent","rag","tts"):
        entry=read_json(f"datasets/{stage}/manifest.json")
        ensure(entry["stage"]==stage and entry["case_count"]==expected[stage] and entry["synthetic_only"],"Stage manifest mismatch")
        for name,item in entry["files"].items(): ensure(sha256((ROOT/name).read_bytes()).hexdigest()==item["sha256"],"Stage manifest checksum mismatch")
    return {"status":"VALIDATED_OFFLINE","dataset_version":manifest["dataset_version"],"case_counts":{k:len(v) for k,v in stages.items()},"rag_documents":len(docs),"total_cases":sum(map(len,stages.values())),"whisper_categories":dict(coverage),"patient_tags":sorted(patient_tags),"doctor_categories":dict(Counter(c.category for c in stages["doctor_agent"])),"registered_tool_coverage":sorted(tools_seen),"rag_categories":dict(Counter(q.category for q in stages["rag"])),"human_review_required_cases":[c.id for stage in ("patient_llm","doctor_agent","rag") for c in stages[stage] if c.review.required and c.review.status!="approved"],"verified_recordings":sum(w.ground_truth.verified for w in stages["whisper"]),"provider_requests":0,"database_connections":0,"meaning":"Schema/referential validation only; no measured model performance or human clinical approval"}
