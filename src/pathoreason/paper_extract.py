"""Isolated bounded PDF extraction. No OCR, network requests or research inference."""
import io
import json
import subprocess
import sys
from pathlib import Path

MAX_PDF = 20 * 1024 * 1024
MAX_TEXT = 1024 * 1024

def extract_pdf(raw):
    if not raw.startswith(b'%PDF-'):
        raise ValueError('paper_pdf_signature_invalid')
    if len(raw) > MAX_PDF:
        raise ValueError('paper_pdf_too_large')
    try:
        result = subprocess.run([sys.executable, '-I', '-B', str(Path(__file__).resolve())],
            input=raw, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=20)
    except subprocess.TimeoutExpired:
        return {'status':'extraction_failed','pages':[], 'page_count':None, 'truncated':False}
    if result.returncode or len(result.stdout) > MAX_TEXT * 8:
        return {'status':'extraction_failed','pages':[], 'page_count':None, 'truncated':False}
    return json.loads(result.stdout)

def main():
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (768*1024*1024, 768*1024*1024))
    resource.setrlimit(resource.RLIMIT_CPU, (12,12))
    from pypdf import PdfReader
    raw = sys.stdin.buffer.read(MAX_PDF + 1)
    if len(raw) > MAX_PDF or not raw.startswith(b'%PDF-'): sys.exit(2)
    try:
        reader = PdfReader(io.BytesIO(raw), strict=True)
        if reader.is_encrypted:
            print(json.dumps({'status':'encrypted','pages':[], 'page_count':None, 'truncated':False})); return
        count = len(reader.pages); pages=[]; remaining=MAX_TEXT; truncated=count>300
        for i in range(min(count,300)):
            text = reader.pages[i].extract_text() or ''
            bounded = text[:min(30000,remaining)]
            truncated = truncated or len(bounded) < len(text)
            pages.append({'page':i+1,'text':bounded})
            remaining -= len(bounded)
            if remaining <= 0:
                truncated = truncated or i+1<count; break
        insufficient = not pages or sum(len(p['text'].strip())<40 for p in pages) > len(pages)/2
        print(json.dumps({'status':'extraction_insufficient' if insufficient else 'extracted',
            'pages':pages, 'page_count':count, 'truncated':truncated}, ensure_ascii=False))
    except Exception:
        print(json.dumps({'status':'extraction_failed','pages':[], 'page_count':None, 'truncated':False}))

if __name__ == '__main__': main()
