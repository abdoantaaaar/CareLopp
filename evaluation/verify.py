"""All five datasets + production interface imports, with sockets and DBs blocked."""
import argparse
import ast
import importlib
import json
from evaluation.paths import ROOT
from evaluation.safety import isolated_runtime


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-report",action="store_true")
    args=parser.parse_args()
    with isolated_runtime():
        from evaluation.validators.datasets import validate_datasets
        from evaluation.integrations import discover
        report=validate_datasets()
        imports=discover()
        paths=list(ROOT.rglob("*.py"))
        for path in paths:
            ast.parse(path.read_text(encoding="utf-8"),filename=str(path))
            parts=path.relative_to(ROOT).with_suffix("").parts
            if parts[-1]=="__init__": parts=parts[:-1]
            importlib.import_module("evaluation"+("."+".".join(parts) if parts else ""))
        report["parsed_python_modules"]=len(paths)
        report["imported_evaluation_modules"]=len(paths)
        report["integration_stages_discovered"]=sorted(imports)
    if args.write_report:
        target=ROOT/"reports";target.mkdir(exist_ok=True)
        (target/"dataset_validation.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        (target/"integration_discovery.json").write_text(json.dumps(imports,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=="__main__": main()
