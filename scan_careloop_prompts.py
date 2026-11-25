#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CareLoop source-only prompt inventory. No imports, network, DB, or .env reads.

Place this file in the PROJECT ROOT (beside backend/ and src/) and run:
    python scan_careloop_prompts.py

Optional:
    python scan_careloop_prompts.py --root . --output CARELOOP_ALL_PROMPTS.md
    python scan_careloop_prompts.py --no-docs

Produces a Markdown inventory from the repository's SOURCE CODE. All extracted
strings and explanations are static best-effort; this is NOT a runtime trace.
"""
from __future__ import annotations

import argparse
import ast
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
import re
import sys

SOURCE_SUFFIXES = {'.py', '.js', '.jsx', '.ts', '.tsx', '.mjs', '.cjs', '.json', '.yaml', '.yml', '.toml'}
DOC_SUFFIXES = {'.md', '.mdx'}
SKIP_DIRS = {
    '.git', '.venv', 'venv', 'env', 'node_modules', '.next', '.expo', '.cache',
    '__pycache__', 'dist', 'build', 'coverage', '.pytest_cache', '.mypy_cache',
    'site-packages', '.idea', '.vscode', '.tox', 'backups', 'backup',
    'uploads', 'storage', 'media', 'chroma_db', 'faiss_store', 'logs',
    'alembic',  # migrations are not prompt definitions in the active application
}
SKIP_FILE_RE = re.compile(r'(^\.env($|\.)|(^|[._-])(lock|secret|credential)([._-]|$)|^package-lock\.json$|^yarn\.lock$)', re.I)
KEY_RE = re.compile(r'(prompt|instruction|persona|system_message|system_text|agent_message|template)', re.I)
NAMED_RE = re.compile(r'(prompt|persona|system_message|system_instruction|system_text|agent_instruction)', re.I)
AI_CALL_RE = re.compile(r'(generate_text|chat\.completions|completions\.create|messages|system_prompt|response_format|build_.*message)', re.I)
ROLE_RE = re.compile(r'\b(system|developer)\b', re.I)
SENSITIVE = [
    (re.compile(r'\b(gsk_[A-Za-z0-9_-]{10,}|sk-[A-Za-z0-9_-]{14,}|sk-or-v1-[A-Za-z0-9_-]{10,}|hf_[A-Za-z0-9]{12,}|xi_[A-Za-z0-9_-]{10,})\b'), '[REDACTED_API_KEY]'),
    (re.compile(r'(?i)\b(bearer\s+)[A-Za-z0-9._-]{18,}'), r'\1[REDACTED_TOKEN]'),
    (re.compile(r'(?i)([A-Z_]*(?:API_KEY|SECRET|PASSWORD|TOKEN)\s*[:=]\s*["\'])([^"\']{8,})(["\'])'), r'\1[REDACTED]\3'),
]
MAX_SOURCE_BYTES = 1_500_000
MAX_EXTRACT_CHARS = 45_000  # prevent accidental multi-megabyte documentation dumps


@dataclass
class Finding:
    category: str
    purpose: str
    path: str
    line: int
    name: str
    source: str
    resolved: str | None = None
    note: str = ''


def redact(s: str) -> str:
    for pattern, replacement in SENSITIVE:
        s = pattern.sub(replacement, s)
    return s


def clean(s: str, max_chars: int = MAX_EXTRACT_CHARS) -> str:
    s = redact(s).replace('\x00', '')
    if len(s) > max_chars:
        return s[:max_chars] + f'\n... [المحتوى طويل جدًا: تم عرض أول {max_chars} حرف فقط]'
    return s


def purpose_for(name: str, path: str, category: str) -> str:
    s = (name + ' ' + path).lower().replace('-', '_')
    if 'tool_description' in category or category == 'Tool description':
        return 'وصف أداة متاح للـLLM: يعرّفها بوظيفتها؛ ليس كود تنفيذ الأداة ولا System Prompt.'
    if 'doctor' in s and ('agent' in s or 'assistant' in s or 'system_prompt' in s or 'prompt' in s):
        return 'Doctor AI Agent: توجيه سلوك المساعد، اختيار الأدوات، الصلاحيات، طريقة الاستناد للأدلة وصياغة الإجابة.'
    if any(x in s for x in ('extraction', 'extract_patient', 'patient_story_extract')):
        return 'Patient Information Extraction: استخراج حقائق المريض من الكلام وإرجاع بيانات منظمة مع أدلة، دون اختراع معلومات.'
    if any(x in s for x in ('opening', 'greeting', 'welcome')):
        return 'Patient Opening: إنشاء رسالة الترحيب الأولى باستخدام سياق الزيارة المصرح به.'
    if any(x in s for x in ('clarification', 'clarify', 'conflict')):
        return 'Clarification: طلب توضيح أو تصحيح عند وجود غموض أو تعارض في المعلومات.'
    if any(x in s for x in ('followup', 'follow_up', 'question_generation', 'next_question')):
        return 'Follow-up Question: صياغة السؤال التالي المحدد من الـBackend، وليس اختيار الموضوع بحرية.'
    if any(x in s for x in ('rag_answer', 'grounded', 'retrieval', 'rag_')):
        return 'RAG Answer: تكوين إجابة اعتمادًا على المصادر المسترجعة والتمييز بين مصادرها.'
    if 'persona' in s:
        return 'Shared Persona: تعليمات اللغة والشخصية والأسلوب، يمكن تركيبها داخل أكثر من Prompt.'
    if any(x in s for x in ('voice', 'speech', 'tts', 'stt', 'whisper')):
        return 'Voice/Audio: تعليمات متعلقة بتجربة الكلام أو معالجة النص/الصوت إن وُجدت.'
    if 'patient' in s or 'onboarding' in s:
        return 'Patient AI: تعليمات تتعلق بجمع بيانات المريض أو سلوك مساعد المريض.'
    if 'test' in s or 'mock' in s or 'fixture' in s:
        return 'Test/Demo: تعليمات اختبارية أو مثال؛ مش دليل إنها مستخدمة في التشغيل الحقيقي.'
    if category == 'Prompt builder':
        return 'Dynamic Prompt Builder: دالة بتجهز رسالة أو Context قبل إرسالها للموديل.'
    if category == 'System role message':
        return 'System/Developer Message: الرسالة التي تُرسل للموديل بدور system أو developer.'
    return 'Prompt/Instruction candidate: النص أو القالب الذي يُوجّه نموذج AI؛ راجع مكان الاستدعاء لتحديد دوره بدقة.'


def iter_files(root: Path, docs: bool):
    for p in root.rglob('*'):
        if not p.is_file() or p.is_symlink():
            continue
        try:
            parts = p.relative_to(root).parts
            if any(part in SKIP_DIRS or part.startswith('.') for part in parts[:-1]):
                continue
            if SKIP_FILE_RE.search(p.name) or p.name in {'CARELOOP_ALL_PROMPTS.md', 'scan_careloop_prompts.py'}:
                continue
            if p.stat().st_size > MAX_SOURCE_BYTES:
                continue
            if p.suffix.lower() in SOURCE_SUFFIXES or (docs and p.suffix.lower() in DOC_SUFFIXES):
                yield p
        except OSError:
            continue


def source_code(src: str, node: ast.AST) -> str:
    seg = ast.get_source_segment(src, node)
    return seg or ''


def as_name(n: ast.AST | None) -> str:
    if isinstance(n, ast.Name):
        return n.id
    if isinstance(n, ast.Attribute):
        return n.attr
    if isinstance(n, ast.Constant) and isinstance(n.value, str):
        return n.value
    return ''


def eval_string(n: ast.AST, names: dict[str, ast.AST], depth=0, visited: frozenset[str] = frozenset()) -> str | None:
    """Conservative rendering, without eval(), exec() or importing project modules.

    Unknown interpolation stays as a placeholder; it's never silently invented.
    """
    if depth > 7:
        return None
    if isinstance(n, ast.Constant) and isinstance(n.value, str):
        return n.value
    if isinstance(n, ast.JoinedStr):
        chunks = []
        for v in n.values:
            if isinstance(v, ast.Constant):
                chunks.append(str(v.value))
            elif isinstance(v, ast.FormattedValue):
                value = eval_string(v.value, names, depth + 1, visited)
                chunks.append(value if value is not None else '{' + (as_name(v.value) or 'DYNAMIC_EXPRESSION') + '}')
        return ''.join(chunks)
    if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
        a = eval_string(n.left, names, depth + 1, visited)
        b = eval_string(n.right, names, depth + 1, visited)
        return a + b if a is not None and b is not None else None
    if isinstance(n, ast.Name) and n.id in names and n.id not in visited:
        return eval_string(names[n.id], names, depth + 1, visited | {n.id})
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in {'strip', 'lstrip', 'rstrip', 'dedent'}:
        value = eval_string(n.func.value, names, depth + 1, visited)
        if value is not None:
            if n.func.attr == 'strip': return value.strip()
            if n.func.attr == 'lstrip': return value.lstrip()
            if n.func.attr == 'rstrip': return value.rstrip()
        return value
    return None


def py_findings(path: Path, root: Path, src: str, shared_names: dict[str, ast.AST] | None = None) -> list[Finding]:
    rel = path.relative_to(root).as_posix()
    tree = ast.parse(src, filename=rel)
    findings: list[Finding] = []
    names: dict[str, ast.AST] = dict(shared_names or {})
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    names[target.id] = node.value
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            names[node.target.id] = node.value

    used: set[tuple[str, int, str]] = set()

    def add(category: str, name: str, node: ast.AST, *, body: ast.AST | None = None, note: str = ''):
        pos = getattr(node, 'lineno', 1)
        key = (category, pos, name)
        if key in used:
            return
        used.add(key)
        fragment = source_code(src, node)
        if not fragment:
            return
        value = eval_string(body, names) if body is not None else None
        findings.append(Finding(category, purpose_for(name, rel, category), rel, pos, name,
                                fragment, value, note))

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            args = list(node.args.posonlyargs) + list(node.args.args)
            defaults = list(node.args.defaults)
            for arg, default in zip(args[-len(defaults):] if defaults else [], defaults):
                if arg.arg in {'system_prompt', 'developer_prompt', 'instructions', 'prompt'}:
                    add('Default prompt argument', arg.arg, default, body=default,
                        note='قيمة افتراضية داخل تعريف الدالة، قد تتبدل وقت الاستدعاء.')
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = (node.targets if isinstance(node, ast.Assign) else [node.target])
            value = node.value
            if value is None:
                continue
            for target in targets:
                name = as_name(target)
                if not name:
                    continue
                if NAMED_RE.search(name):
                    # Avoid nonstring flags such as "enable_prompt_logging".
                    if isinstance(value, (ast.Constant, ast.JoinedStr, ast.BinOp, ast.Call, ast.Name, ast.Dict, ast.List, ast.Tuple)):
                        add('Named prompt / persona', name, node, body=value)
                if 'fallback' in name.lower() and any(x in name.lower() for x in ('question','followup','prompt')):
                    add('Question fallback template', name, node, note='قالب ثابت في Python؛ مش شرط يُرسل إلى LLM.')

        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and re.search(r'(build|create|render|make|format).*?(prompt|message|context)', node.name, re.I):
            # Function source shows how dynamic data is inserted into messages.
            add('Prompt builder', node.name, node, note='ده كود تركيب الرسالة؛ لازم تراجع وقت استدعائه والقيم الديناميكية.')

        if isinstance(node, ast.Dict):
            keys = [as_name(k) for k in node.keys]
            if 'role' in keys and 'content' in keys:
                role_n = node.values[keys.index('role')]
                role = eval_string(role_n, names)
                if role in {'system', 'developer'}:
                    content_n = node.values[keys.index('content')]
                    add('System role message', f'role={role}', node, body=content_n)
            # E.g. {"name": "...", "description": "...", "parameters": ...} native tool defs.
            if 'description' in keys and ('parameters' in keys or 'function' in keys):
                name_n = node.values[keys.index('name')] if 'name' in keys else None
                tool_name = (eval_string(name_n, names) if name_n else None) or 'tool definition'
                d = node.values[keys.index('description')]
                add('Tool description', tool_name, d, body=d,
                    note='Tool metadata فقط: يساعد الموديل تختار الدالة؛ الكود الحقيقي موجود بالـBackend.')

        if isinstance(node, ast.keyword) and node.arg in {'system_prompt', 'developer_prompt', 'instructions', 'prompt'}:
            # Capture where they actually pass prompts into a provider; source can be dynamic.
            add('Prompt pass site', node.arg, node, body=node.value,
                note='موضع تمرير الـPrompt داخل Function Call؛ مش بالضرورة تعريف Prompt جديد.')

    return findings


# JavaScript/TypeScript: static regex inventory. Regex is intentionally conservative;
# lookups and dynamic template expressions are labelled as such.
JS_ASSIGN = re.compile(
    r'(?m)\b(?:export\s+)?(?:const|let|var)\s+(?P<name>[\w$]*(?:PROMPT|Prompt|prompt|PERSONA|Persona|persona|INSTRUCTION|Instruction|instruction|SYSTEM_MESSAGE|systemMessage)[\w$]*)\s*(?::[^=\n]+)?=\s*',
)
JS_ROLE = re.compile(r'(?:["\']?role["\']?\s*:\s*["\'](?:system|developer)["\'])', re.I)
JS_TOOL = re.compile(r'\bdescription\s*:\s*(?:`(?:[^`]|\\`)*`|"(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\')')


def js_expr(src: str, at: int) -> tuple[str, str | None]:
    if at >= len(src):
        return '', None
    quote = src[at]
    if quote not in {'"', "'", '`'}:
        # Dynamic expression; show one or two lines for reference.
        fragment = src[at:src.find('\n', at) if '\n' in src[at:] else len(src)]
        return fragment.strip(), None
    i = at + 1
    while i < len(src):
        if src[i] == '\\':
            i += 2
            continue
        if src[i] == quote:
            raw = src[at:i + 1]
            value = src[at + 1:i]
            if quote == '`':
                value = re.sub(r'\$\{([^}]+)\}', lambda m: '{DYNAMIC: ' + m.group(1).strip() + '}', value)
            return raw, value
        i += 1
    return src[at:at + 500], None


def js_findings(path: Path, root: Path, src: str) -> list[Finding]:
    rel = path.relative_to(root).as_posix()
    hits = []
    for m in JS_ASSIGN.finditer(src):
        name = m.group('name')
        a = m.end()
        while a < len(src) and src[a].isspace():
            a += 1
        fragment, value = js_expr(src, a)
        if not fragment:
            continue
        pos = src.count('\n', 0, m.start()) + 1
        hits.append(Finding('Named prompt / persona', purpose_for(name, rel, 'Named prompt / persona'), rel, pos,
                            name, src[m.start():a] + fragment, value, 'TS/JS static scan; dynamic ${...} variables are placeholders.'))
    for m in JS_ROLE.finditer(src):
        # Get the local enclosing block, without making the whole file a prompt.
        start = src.rfind('\n', 0, m.start()) + 1
        first_end = src.find('\n', m.end())
        seg = src[start:(first_end if first_end >= 0 else len(src))][:380]
        hits.append(Finding('System role message', purpose_for('role=system', rel, 'System role message'), rel,
                            src.count('\n',0,m.start())+1, 'role: system/developer', seg, None,
                            'المقتطف يوضح موضع الرسالة فقط؛ راجع أي متغير content مستخدم.'))
    # Tool descriptions without named tool may be noisy; only scan files about agents/tools.
    if any(x in rel.lower() for x in ('agent','tool','assistant')):
        for m in JS_TOOL.finditer(src):
            if len(m.group()) < 20:
                continue
            hits.append(Finding('Tool description', purpose_for('tool', rel,'Tool description'), rel,
                                src.count('\n',0,m.start())+1,'tool description',m.group(),None,
                                'وصف أداة، مش System Prompt ولا كود الدالة.'))
    return hits


def config_findings(path: Path, root: Path, src: str) -> list[Finding]:
    rel = path.relative_to(root).as_posix()
    result=[]
    for no, line in enumerate(src.splitlines(),1):
        if len(line)>MAX_EXTRACT_CHARS:
            continue
        if re.search(r'["\']?[\w.-]*(?:prompt|system_message|persona|instruction)[\w.-]*["\']?\s*[:=]', line, re.I):
            result.append(Finding('Config prompt candidate', purpose_for('config',rel,'Config'), rel, no,
                                  'Config value', line, None, 'افتح الملف الأصلي لو النص مُركَّب أو متعدد السطور.'))
    return result


def doc_findings(path: Path, root: Path, src: str) -> list[Finding]:
    rel = path.relative_to(root).as_posix()
    hits=[]
    # Only likely prompt documents; avoid every use of the word prompt in README.
    if not re.search(r'(prompt|instruction|agent|persona)',path.stem,re.I):
        return hits
    blocks = re.compile(r'(?ms)^```[^\n]*\n(.*?)^```')
    for m in blocks.finditer(src):
        body=m.group(1).strip()
        if len(body)<30 or not re.search(r'(you are|system|أنت|انت |role|persona|instructions|tool_choice)',body,re.I):
            continue
        line = src.count('\n',0,m.start())+1
        hits.append(Finding('Documentation prompt example',
                            'Prompt/example in documentation: قد يكون مثالًا أو مقترحًا، وليس بالضرورة مستخدمًا في التطبيق.',
                            rel,line,'documentation fenced block',m.group(),None,
                            'الملفات التوثيقية لا تثبت إن النص بيتبعت للموديل فعليًا.'))
    return hits


def write_report(root: Path, output: Path, findings: list[Finding], files_scanned: int, errors: list[str]) -> None:
    findings.sort(key=lambda f: (f.path, f.line, f.category, f.name))
    out=[
        '# CareLoop — All AI Prompts & Tool Instructions (Source Audit)', '',
        '> Generated automatically by `scan_careloop_prompts.py` (read-only static analysis).',
        '> **Important:** This report copies candidates from the code; it does not execute the app or prove that every prompt is active.',
        '> F-strings / dynamic data / imported variables may need runtime expansion. Redaction protects recognizable keys only; review before sharing.',
        '',
        f'**Project:** `{root.name}`  |  **Scanned files:** {files_scanned}  |  **Findings:** {len(findings)}', '',
        '## دليل سريع', '',
        '- **Named prompt / persona:** ثابت أو قالب متسمّي في الكود.',
        '- **System role message:** محتوى مبعوت بدور `system` / `developer`.',
        '- **Prompt pass site:** مكان إرسال التعليمات للموديل (ممكن يشير لمتغير آخر).',
        '- **Prompt builder:** دالة تركّب Context أو User Prompt بشكل ديناميكي.',
        '- **Tool description:** وصف الأداة للموديل؛ ليس System Prompt ولا كود الدالة.',
        '- **Question fallback template:** نص ثابت قد يُستخدم بدل توليد LLM.',
        '- **Documentation prompt example:** مرجع أو مثال وليس دليل استخدام حالي.',
        '',
        '## العدد حسب النوع', '',
    ]
    counts = Counter(f.category for f in findings)
    for cat,n in sorted(counts.items()): out.append(f'- **{cat}:** {n}')
    out += ['', '## فهرس الأماكن', '', '| File | Findings |', '|---|---:|']
    counts_by_file=Counter(f.path for f in findings)
    for name,n in sorted(counts_by_file.items()):
        out.append(f'| `{name}` | {n} |')
    out += ['', '---', '', '## كل الـPrompts بالتفصيل', '']
    index=0
    current=''
    for f in findings:
        if f.path != current:
            current=f.path
            out += ['',f'### 📁 `{current}`','']
        index += 1
        out += [
            f'#### {index}. `{f.name}` — {f.category}', '',
            f'**بيعمل إيه؟** {f.purpose}', '',
            f'**المكان:** `{f.path}:{f.line}`', '',
        ]
        if f.note: out += [f'**ملاحظة:** {f.note}', '']
        out += ['**الكود/الـPrompt كما ظهر في الملف:**','', '```text', clean(f.source),'```', '']
        if f.resolved and f.resolved.strip() != f.source.strip():
            out += ['**المحتوى النصي المستنتج بدون تشغيل Python (Static Render):**', '',
                    '```text', clean(f.resolved), '```', '',
                    '> المكوّنات الديناميكية أو المستوردة غير المعروفة تظل placeholders؛ راجع Source وقت التشغيل.', '']
    if errors:
        out += ['## ملفات لم يمكن تحليلها', '']
        for e in errors[:50]:out.append(f'- `{clean(e,500)}`')
        out.append('')
    out += [
        '## ملاحظات للمناقشة', '',
        '1. استدعاء `generate_text()` قد يحصل بـSystem Prompt متغير حسب المهمة؛ مش كل Source Candidate System Prompt.',
        '2. الـTool `description` بتوضح الدالة للموديل، لكنها مش كود الدالة.',
        '3. المتغيرات الديناميكية مثل `patient_context` بتتحدد وقت التشغيل؛ السكريبت لا يقرأ بيانات مرضى ولا قاعدة بيانات.',
        '4. الملف ده جرد للكود، مش Audit لصلاحية API أو ضمان التزام الموديل بالتعليمات.',
        '',
    ]
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text('\n'.join(out),encoding='utf-8')


def main() -> int:
    p=argparse.ArgumentParser(description='Audit CareLoop prompts in source code only (safe, read-only).')
    p.add_argument('--root',type=Path,default=Path(__file__).resolve().parent,help='project directory; default: script folder')
    p.add_argument('--output',default='CARELOOP_ALL_PROMPTS.md',help='relative output name, default CARELOOP_ALL_PROMPTS.md')
    p.add_argument('--no-docs',action='store_true',help='skip markdown documentation prompt examples')
    args=p.parse_args()
    root=args.root.resolve()
    if not root.is_dir():
        print(f'ERROR: folder not found: {root}',file=sys.stderr); return 2
    if not (root/'backend').is_dir() and not (root/'src').is_dir():
        print('WARNING: backend/ and src/ not found. Place the script in CareLoop project root.',file=sys.stderr)
    output=Path(args.output)
    if not output.is_absolute(): output=root/output
    output=output.resolve()
    scanned=0; findings=[]; errors=[]
    # Pass 1: resolve distinct constant-like prompt names across Python modules
    # (e.g. patient_story_prompts.py imports CARELOOP_PATIENT_PERSONA).
    shared_candidates=defaultdict(list)
    paths=list(iter_files(root, docs=not args.no_docs))
    for f in paths:
        if f.suffix.lower() != '.py': continue
        try:
            tree=ast.parse(f.read_text(encoding='utf-8-sig', errors='replace'))
            for n in ast.walk(tree):
                if isinstance(n, ast.Assign):
                    for t in n.targets:
                        if isinstance(t, ast.Name) and NAMED_RE.search(t.id):
                            shared_candidates[t.id].append(n.value)
                elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.value and NAMED_RE.search(n.target.id):
                    shared_candidates[n.target.id].append(n.value)
        except (SyntaxError, UnicodeError, OSError): pass
    shared_names={k:v[0] for k,v in shared_candidates.items() if len(v)==1}
    for file in paths:
        if file.resolve()==output:
            continue
        scanned+=1
        try:
            src=file.read_text(encoding='utf-8-sig',errors='replace')
            if file.suffix.lower()=='.py':
                findings+=py_findings(file,root,src,shared_names)
            elif file.suffix.lower() in {'.js','.jsx','.ts','.tsx','.mjs','.cjs'}:
                findings+=js_findings(file,root,src)
            elif file.suffix.lower() in DOC_SUFFIXES:
                findings+=doc_findings(file,root,src)
            else:
                findings+=config_findings(file,root,src)
        except (SyntaxError,UnicodeError,OSError,ValueError) as e:
            errors.append(f'{file.relative_to(root)}: {type(e).__name__}: {e}')
    # Make repeated matches at the same location/category visible once.
    unique={}
    for f in findings:
        k=(f.path,f.line,f.category,f.name)
        unique.setdefault(k,f)
    write_report(root,output,list(unique.values()),scanned,errors)
    print(f'✅ تم فحص {scanned} ملف.')
    print(f'✅ تم العثور على {len(unique)} مكان مرشح للـPrompts / Tool Descriptions.')
    print(f'📄 الناتج: {output}')
    if errors: print(f'⚠️ تعذر تحليل {len(errors)} ملف، التفاصيل موجودة في التقرير.')
    print('🔒 لم يتم تشغيل التطبيق أو الاتصال بالإنترنت أو قراءة .env أو قاعدة البيانات.')
    return 0


if __name__=='__main__':
    raise SystemExit(main())
