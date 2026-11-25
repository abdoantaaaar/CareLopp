"""Local audio ingestion, owner transcript review and pilot readiness; never calls AI."""
import argparse
from datetime import datetime,timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import tempfile
from evaluation.audio import inspect_audio, audio_tools, AudioInputError
from evaluation.paths import ROOT,within
from evaluation.schemas import WhisperCase

PILOT_IDS=("W001","W002","W003","W004","W005")


def _paths(root):
    return root/"datasets/whisper/manifest.json",root/"datasets/manifest.json"


def _load(case_id,root):
    rows=json.loads(_paths(root)[0].read_text(encoding="utf-8"))
    row=next((r for r in rows if r["id"]==case_id),None)
    if row is None: raise ValueError("UNKNOWN_RECORDING_ID")
    return rows,row


def _atomic_json(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    descriptor,temporary=tempfile.mkstemp(prefix=".recording-",suffix=".json",dir=path.parent)
    try:
        with os.fdopen(descriptor,"w",encoding="utf-8") as stream:
            json.dump(value,stream,ensure_ascii=False,indent=2);stream.write("\n")
        os.replace(temporary,path)
    finally:
        if Path(temporary).exists(): Path(temporary).unlink()


def _save(rows,root):
    for row in rows: WhisperCase.model_validate(row)
    manifest,index_path=_paths(root)
    index=json.loads(index_path.read_text(encoding="utf-8"))
    _atomic_json(manifest,rows)
    index["files"]["datasets/whisper/manifest.json"]["sha256"]=sha256(manifest.read_bytes()).hexdigest()
    _atomic_json(index_path,index)


def _copy_original(row,source,root):
    metadata=inspect_audio(source)
    data=source.read_bytes()
    if sha256(data).hexdigest()!=metadata.audio_sha256: raise AudioInputError("AUDIO_CHANGED_DURING_IMPORT")
    destination=within(root/f"datasets/whisper/audio/original/{row['id']}{source.suffix.lower()}",root/"datasets/whisper/audio/original")
    if row.get("original_audio"):
        expected=within(root/row["original_audio"],root/"datasets/whisper/audio/original")
        if expected!=destination or row["original_sha256"]!=metadata.audio_sha256: raise ValueError("ORIGINAL_ALREADY_REGISTERED_NO_OVERWRITE")
    destination.parent.mkdir(parents=True,exist_ok=True)
    if destination.exists():
        if destination.read_bytes()!=data: raise ValueError("PRESERVE_EXISTING_ORIGINAL")
    else:
        with destination.open("xb") as stream: stream.write(data)
    row.update(original_audio=destination.relative_to(root).as_posix(),original_sha256=metadata.audio_sha256,audio_metadata=metadata.model_dump(mode="json"))
    return destination


def _reference_text(filename,reviewer,listened):
    if not listened: raise ValueError("MANUAL_LISTENING_CONFIRMATION_REQUIRED")
    text=Path(filename).read_text(encoding="utf-8-sig").strip()
    if not text or not reviewer.strip(): raise ValueError("ACTUAL_TRANSCRIPT_AND_REVIEWER_REQUIRED")
    return text


def _set_reference(row,text,reviewer,root,*,replace=False):
    if row["ground_truth"]["verified"] and not replace: raise ValueError("REFERENCE_ALREADY_VERIFIED_USE_EXPLICIT_REPLACE")
    payload=(text+"\n").encode("utf-8");digest=sha256(payload).hexdigest()
    destination=within(root/f"datasets/whisper/references/verified/{row['id']}.{digest[:16]}.txt",root/"datasets/whisper/references/verified")
    destination.parent.mkdir(parents=True,exist_ok=True)
    if destination.exists():
        if destination.read_bytes()!=payload: raise ValueError("REFERENCE_HASH_COLLISION")
    else:
        with destination.open("xb") as stream: stream.write(payload)
    row["ground_truth"]={"text":text,"verified":True,"reviewer":reviewer.strip(),"verified_at":datetime.now(timezone.utc).isoformat(),"audio_sha256":row["original_sha256"],"reference_file":destination.relative_to(root).as_posix(),"reference_sha256":digest}
    row["status"]="ready"


def ingest(case_id,audio,*,root=ROOT):
    rows,row=_load(case_id,root)
    destination=_copy_original(row,Path(audio).resolve(),root)
    if not row["ground_truth"]["verified"]: row["status"]="awaiting_review"
    _save(rows,root)
    return destination


def verify_reference(case_id,reference,reviewer,*,listened=False,replace=False,root=ROOT):
    rows,row=_load(case_id,root)
    text=_reference_text(reference,reviewer,listened)
    if not row.get("original_audio"): raise ValueError("IMPORT_AUDIO_BEFORE_VERIFYING_REFERENCE")
    original=within(root/row["original_audio"],root/"datasets/whisper/audio/original")
    metadata=inspect_audio(original)
    if metadata.audio_sha256!=row["original_sha256"]: raise ValueError("AUDIO_REFERENCE_HASH_MISMATCH")
    row["audio_metadata"]=metadata.model_dump(mode="json")
    _set_reference(row,text,reviewer,root,replace=replace)
    _save(rows,root)
    return original


def attach(case_id,audio,reference,reviewer,*,listened=False,root=ROOT):
    """Backwards-compatible one-command import + reviewed reference."""
    text=_reference_text(reference,reviewer,listened)
    rows,row=_load(case_id,root)
    if row["ground_truth"]["verified"]: raise ValueError("REFERENCE_ALREADY_VERIFIED_USE_VERIFY_REPLACE")
    destination=_copy_original(row,Path(audio).resolve(),root)
    _set_reference(row,text,reviewer,root)
    _save(rows,root)
    return destination


def validate_registered(case,*,root=ROOT,decode=False):
    if not case.original_audio: raise ValueError("AUDIO_FILE_MISSING")
    path=within(root/case.original_audio,root/"datasets/whisper/audio/original")
    if path.stem!=case.id: raise ValueError("INCORRECT_RECORDING_ID_MAPPING")
    if not path.is_file(): raise ValueError("AUDIO_FILE_MISSING")
    digest=sha256(path.read_bytes()).hexdigest()
    if digest!=case.original_sha256: raise ValueError("ORIGINAL_AUDIO_HASH_MISMATCH")
    metadata=inspect_audio(path) if decode else case.audio_metadata
    if metadata is None or metadata.audio_sha256!=digest: raise ValueError("DECODED_AUDIO_INSPECTION_REQUIRED")
    if case.ground_truth.verified:
        reference=case.ground_truth
        ref=within(root/reference.reference_file,root/"datasets/whisper/references/verified")
        if not ref.is_file() or ref.name.split(".",1)[0]!=case.id: raise ValueError("REFERENCE_FILE_MISSING_OR_WRONG_ID")
        if sha256(ref.read_bytes()).hexdigest()!=reference.reference_sha256 or ref.read_text(encoding="utf-8").strip()!=reference.text: raise ValueError("REFERENCE_CONTENT_HASH_MISMATCH")
        if reference.audio_sha256!=digest: raise ValueError("AUDIO_REFERENCE_HASH_MISMATCH")
    elif case.status=="ready": raise ValueError("VERIFIED_REFERENCE_REQUIRED")
    return metadata


def readiness(ids=PILOT_IDS,*,root=ROOT):
    rows=json.loads(_paths(root)[0].read_text(encoding="utf-8"))
    index={row["id"]:row for row in rows};result=[]
    if not ids or len(ids)!=len(set(ids)) or set(ids)-index.keys(): raise ValueError("UNKNOWN_OR_DUPLICATE_RECORDING_IDS")
    for identifier in ids:
        case=WhisperCase.model_validate(index[identifier])
        row={"id":identifier,"status":case.status,"audio_validated":False,"reference_verified":case.ground_truth.verified,"audio_metadata":None,"missing_requirements":[],"errors":[]}
        if not case.original_audio: row["missing_requirements"].append("recording")
        else:
            try:
                row["audio_metadata"]=validate_registered(case,root=root,decode=True).model_dump(mode="json")
                row["audio_validated"]=True
            except ValueError as exc: row["errors"].append(str(exc))
        if not case.ground_truth.verified: row["missing_requirements"].append("owner_listened_and_verified_reference")
        row["ready_for_authorization"]=row["audio_validated"] and row["reference_verified"] and not row["errors"]
        result.append(row)
    return {"recording_ids":list(ids),"local_tools_available":{name:bool(path) for name,path in audio_tools().items()},"recordings":result,"all_ready":all(r["ready_for_authorization"] for r in result),"provider_requests":0,"database_connections":0}


def convert(original,output):
    source=within(Path(original),ROOT/"datasets/whisper/audio/original")
    target=within(Path(output),ROOT/"datasets/whisper/audio/derived")
    if target.suffix.lower()!=".wav" or target.exists(): raise ValueError("CHOOSE_NEW_DERIVED_WAV_FILE")
    metadata=inspect_audio(source);tools=audio_tools()
    target.parent.mkdir(parents=True,exist_ok=True)
    result=subprocess.run([tools["ffmpeg"],"-nostdin","-v","error","-n","-protocol_whitelist","file,pipe","-i",str(source),"-ac","1","-ar","16000","-c:a","pcm_s16le",str(target)],capture_output=True,timeout=60,check=False,shell=False)
    if result.returncode: raise ValueError("FFMPEG_CONVERSION_FAILED")
    inspect_audio(target)
    if sha256(source.read_bytes()).hexdigest()!=metadata.audio_sha256: raise ValueError("ORIGINAL_CHANGED_UNEXPECTEDLY")
    return target


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest="command",required=True)
    p=commands.add_parser("ingest");p.add_argument("--id",required=True);p.add_argument("--audio",required=True)
    for command in ("attach","verify"):
        p=commands.add_parser(command);p.add_argument("--id",required=True);p.add_argument("--reference",required=True);p.add_argument("--reviewer",required=True);p.add_argument("--confirm-listened",action="store_true")
        if command=="attach": p.add_argument("--audio",required=True)
        else: p.add_argument("--replace",action="store_true")
    p=commands.add_parser("convert");p.add_argument("--input",required=True);p.add_argument("--output",required=True)
    p=commands.add_parser("status");p.add_argument("--ids",nargs="+",default=PILOT_IDS);p.add_argument("--write-report",action="store_true")
    args=parser.parse_args()
    # Resolve caller-relative paths before the offline guard changes working dir.
    for name in ("audio","reference","input","output"):
        if getattr(args,name,None): setattr(args,name,str(Path(getattr(args,name)).resolve()))
    from evaluation.safety import isolated_runtime
    with isolated_runtime(allow_audio_tools=True):
        if args.command=="status":
            result=readiness(args.ids)
            if args.write_report: _atomic_json(ROOT/"reports/whisper_phase2_readiness.json",result)
            print(json.dumps(result,ensure_ascii=True,indent=2));return
        if args.command=="ingest": path=ingest(args.id,args.audio)
        elif args.command=="verify": path=verify_reference(args.id,args.reference,args.reviewer,listened=args.confirm_listened,replace=args.replace)
        elif args.command=="attach": path=attach(args.id,args.audio,args.reference,args.reviewer,listened=args.confirm_listened)
        else: path=convert(args.input,args.output)
    print("Local artifact prepared: "+str(path.relative_to(ROOT))+"; provider requests: 0")


if __name__=="__main__": main()
