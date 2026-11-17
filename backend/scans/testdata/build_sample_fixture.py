"""Builds scans/fixtures/sample_scan.json from axe_raw_sample.json with the real parser.

    cd backend && python -m scans.testdata.build_sample_fixture      # rewrites the fixture

Load it (needs a user with pk=1 -- e.g. `createsuperuser` on a fresh DB):
    python manage.py loaddata sample_scan
Result: one unfiled scan (version/page NULL, status done) with its issues, elements and sample suggestions.
A test fails when the checked-in fixture differs from what this script produces.
"""
import json
from pathlib import Path

from scans.parse import parse_axe

HERE = Path(__file__).parent
RAW = HERE / 'axe_raw_sample.json'
FIXTURE = HERE.parent / 'fixtures' / 'sample_scan.json'

SCANNED_AT = '2026-11-17T01:00:00Z'
PAGE_HEIGHT = 2400

# Hand-written examples of what A-13 will generate: {rule_id: [(role, content, code_snippet, extra_data)]}
SAMPLE_SUGGESTIONS = {
    'color-contrast': [
        ('designer', "글자색을 #616161 정도로 어둡게 바꾸면 대비가 6.2:1이 돼요.", None,
         {'fix_options': [{'color': '#767676', 'ratio': '4.5 : 1', 'label': '최소 기준'},
                          {'color': '#616161', 'ratio': '6.2 : 1', 'label': '여유 있게 통과'}]}),
        ('developer', "색상 값을 변수로 두면 한 번에 고칠 수 있어요.", '.cta-secondary { color: #616161; }', None),
    ],
    'image-alt': [
        ('designer', '이미지가 전달하는 의미를 한 문장으로 적어 개발자에게 전달해 주세요.', None, None),
        ('developer', 'img 태그에 alt 속성을 추가하세요.', 'alt="서비스 소개 일러스트"', None),
    ],
}


def build(user_pk: int = 1) -> list[dict]:
    raw = json.loads(RAW.read_text(encoding='utf-8'))
    drafts = parse_axe(raw, raw['url'], page_height=PAGE_HEIGHT)
    records = [{
        'model': 'scans.scan', 'pk': 1,
        'fields': {
            'version': None, 'page': None, 'target_url': raw['url'], 'status': 'done', 'scanned_by': user_pk,
            'wcag_standard': 'wcag_2_1_aa', 'viewport_width': raw['viewport']['w'], 'page_height': PAGE_HEIGHT,
            'screenshot_url': None, 'snapshot_url': None, 'error_message': None,
            'scanned_at': SCANNED_AT, 'filed_at': None,
        },
    }]
    element_pk = suggestion_pk = 0
    for issue_pk, d in enumerate(drafts, start=1):
        records.append({
            'model': 'scans.issue', 'pk': issue_pk,
            'fields': {
                'scan': 1, 'issue_no': d.issue_no, 'rule_id': d.rule_id, 'category': d.category,
                'wcag_criterion': d.wcag_criterion, 'severity': d.severity, 'title': d.title,
                'description': d.description, 'fingerprint': d.fingerprint, 'created_at': SCANNED_AT,
            },
        })
        for e in d.elements:
            element_pk += 1
            x, y, w, h = e.bbox or (None, None, None, None)
            records.append({
                'model': 'scans.issueelement', 'pk': element_pk,
                'fields': {'issue': issue_pk, 'pin_no': e.pin_no, 'css_selector': e.css_selector,
                           'html_snippet': e.html_snippet, 'bbox_x': x, 'bbox_y': y, 'bbox_width': w, 'bbox_height': h},
            })
        for role, content, code, extra in SAMPLE_SUGGESTIONS.get(d.rule_id, []):
            suggestion_pk += 1
            records.append({
                'model': 'scans.issuesuggestion', 'pk': suggestion_pk,
                'fields': {'issue': issue_pk, 'role': role, 'content': content, 'code_snippet': code,
                           'extra_data': extra, 'created_at': SCANNED_AT},
            })
    return records


def render(records: list[dict]) -> str:
    return json.dumps(records, ensure_ascii=False, indent=2) + '\n'


if __name__ == '__main__':
    FIXTURE.parent.mkdir(exist_ok=True)
    FIXTURE.write_text(render(build()), encoding='utf-8', newline='\n')
    print(f'wrote {FIXTURE}')
