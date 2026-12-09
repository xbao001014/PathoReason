"""Check explicit differences in Markdown tables, without inferring estimands.

Only a heading of the form ``A−B [gap/difference]`` with two unambiguous
source columns is checked. Unlabelled deltas, cross-table contrasts, percentages
and statistical interpretations remain outside this deliberately small check.
"""
from decimal import Decimal
import re


NUMBER = r'[+\-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|[+\-]?\.\d+'
POINT = re.compile(rf'^({NUMBER})(?:\s*(?:±\s*(?:{NUMBER})|\([^\n]*\)))?\s*$')
DIFFERENCE = re.compile(
    r'^([A-Za-z][A-Za-z ]*?)\s*[−–-]\s*([A-Za-z][A-Za-z ]*?)'
    r'(?:\s+(?:gap|difference))?$', re.IGNORECASE)


def _clean(cell):
    return cell.replace('**', '').replace('`', '').strip()


def _point(cell):
    match = POINT.fullmatch(_clean(cell).replace('−', '-'))
    if not match:
        return None
    raw = match[1].replace(',', '')
    places = len(raw.split('.')[1]) if '.' in raw else 0
    tolerance = Decimal(5).scaleb(-places-1) if places else Decimal(0)
    return Decimal(raw), tolerance


def difference_findings(markdown):
    """Return contradictions beyond display rounding; never write manuscript data."""
    text = re.sub(r'<!--.*?(?:-->|$)', '', markdown, flags=re.DOTALL)
    lines = text.splitlines()
    findings = []
    fence = None
    headers = None
    expressions = []
    for offset, line in enumerate(lines):
        marker = re.match(r'^\s{0,3}(`{3,}|~{3,})', line)
        if marker:
            token = marker[1]
            if fence is None:
                fence = token
            elif token[0] == fence[0] and len(token) >= len(fence):
                fence = None
            headers = None
            continue
        if fence or line.startswith(('    ', '\t')) or not line.strip().startswith('|'):
            headers = None
            continue
        cells = [_clean(c) for c in line.strip().strip('|').split('|')]
        if headers is None:
            # The following separator is required: ordinary prose with pipes is
            # not a table. Escaped pipes yield unequal widths and are skipped.
            if offset+1 >= len(lines):
                continue
            separator = lines[offset+1].strip().strip('|').split('|')
            if len(separator) != len(cells) or not all(
                    re.fullmatch(r'\s*:?-{3,}:?\s*', c) for c in separator):
                continue
            headers = cells
            expressions = []
            for index, heading in enumerate(headers):
                formula = DIFFERENCE.fullmatch(heading)
                if not formula:
                    continue
                sources = []
                for label in formula.groups():
                    pattern = r'(?<!\w)' + re.escape(label.strip()) + r'(?!\w)'
                    matches = [i for i, h in enumerate(headers) if i != index
                               and re.search(pattern, h, re.IGNORECASE)]
                    if len(matches) != 1:
                        break
                    sources.append(matches[0])
                if len(sources) == 2 and sources[0] != sources[1]:
                    expressions.append((index, *sources))
            continue
        if len(cells) != len(headers):
            headers = None
            continue
        for target, left, right in expressions:
            values = [_point(cells[i]) for i in (target, left, right)]
            if any(v is None for v in values):
                continue
            shown, a, b = values
            expected = a[0] - b[0]
            tolerance = shown[1] + a[1] + b[1]
            if abs(shown[0]-expected) > tolerance:
                findings.append({'line': offset+1, 'column': headers[target],
                                 'displayed': str(shown[0]), 'expected': str(expected),
                                 'rounding_tolerance': str(tolerance)})
    return findings


def check_table_arithmetic(draft):
    findings = difference_findings(draft.decode('utf-8-sig'))
    if findings:
        first = findings[0]
        raise ValueError('manuscript_table_arithmetic_mismatch: '
                         f"line {first['line']} {first['column']}: "
                         f"displayed {first['displayed']}, expected {first['expected']} "
                         f"(display rounding tolerance {first['rounding_tolerance']}); "
                         f"{len(findings)} inconsistent cell(s)")
