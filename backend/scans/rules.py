"""axe-core rule -> issue columns (category, severity, WCAG criterion, texts).

Values follow docs/db/schema.sql: category is one of CATEGORIES (the 5 keys seeded in role_rules),
severity one of critical|serious|moderate|minor. Mappings and Korean copy mirror the frontend's
live.ts (categoryOf / wcagOf / KO) so both sides read a rule the same way.
"""
import re

CATEGORIES = ('color_contrast', 'alt_text', 'keyboard', 'form_label', 'other')
SEVERITY_ORDER = ('critical', 'serious', 'moderate', 'minor')

# wcag_standard (user_settings / scans) -> axe tags, cumulative like the frontend's WCAG 2.2 AA run
STANDARD_TAGS = {
    'wcag_2_0_a': ['wcag2a'],
    'wcag_2_0_aa': ['wcag2a', 'wcag2aa'],
    'wcag_2_1_a': ['wcag2a', 'wcag21a'],
    'wcag_2_1_aa': ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'],
    'wcag_2_2_aa': ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'],
}


def axe_tags(wcag_standard: str) -> list[str]:
    try:
        return list(STANDARD_TAGS[wcag_standard])
    except KeyError:
        raise ValueError(f'지원하지 않는 검사 기준이에요: {wcag_standard}') from None


# Same rule-id patterns as the frontend's categoryOf; its "링크" and "문서 구조" both become `other`
# because role_rules only has the five keys above.
def category_of(rule_id: str) -> str:
    if re.search(r'contrast|link-in-text-block', rule_id):
        return 'color_contrast'
    if re.search(r'alt$|^button-name$|^svg-img|^role-img|^frame-title', rule_id):
        return 'alt_text'
    if re.search(r'^label|select-name|input-field-name|autocomplete|form-field', rule_id):
        return 'form_label'
    if re.search(r'focus|tabindex|scrollable|nested-interactive|accesskeys|target-size', rule_id):
        return 'keyboard'
    return 'other'  # includes link-name / identical-links


def severity_of(impact: str | None) -> str:
    return impact if impact in SEVERITY_ORDER else 'moderate'


def wcag_criterion_of(tags: list[str]) -> str | None:
    """['wcag2aa', 'wcag143'] -> '1.4.3' (None when the rule has no success-criterion tag)."""
    for tag in tags:
        m = re.fullmatch(r'wcag(\d)(\d)(\d+)', tag)
        if m:
            return '.'.join(m.groups())
    return None


# (title, description). Not listed -> axe's own English help / description.
KO = {
    'color-contrast': ('글자와 배경의 색 대비가 부족해요', '저시력 사용자는 글자를 읽기 어려워요'),
    'color-contrast-enhanced': ('글자 색 대비가 강화 기준에 못 미쳐요', '저시력 사용자는 글자를 읽기 어려워요'),
    'link-in-text-block': ('본문 속 링크가 색으로만 구분돼요', '색을 구분하기 어려운 사용자는 링크를 찾기 어려워요'),
    'image-alt': ('이미지에 설명이 없어요', '화면낭독기 사용자는 이미지 내용을 알 수 없어요'),
    'input-image-alt': ('이미지 버튼에 설명이 없어요', '화면낭독기 사용자는 버튼이 무엇인지 알 수 없어요'),
    'svg-img-alt': ('SVG 그림에 설명이 없어요', '화면낭독기 사용자는 그림 내용을 알 수 없어요'),
    'role-img-alt': ('그림 역할 요소에 설명이 없어요', '화면낭독기 사용자는 그림 내용을 알 수 없어요'),
    'area-alt': ('이미지 맵 영역에 설명이 없어요', '화면낭독기 사용자는 링크가 어디로 가는지 알 수 없어요'),
    'object-alt': ('삽입된 콘텐츠에 설명이 없어요', '화면낭독기 사용자는 내용을 알 수 없어요'),
    'button-name': ('버튼에 이름이 없어요', '화면낭독기가 "버튼"이라고만 읽어요'),
    'link-name': ('링크에 이름이 없어요', '화면낭독기 사용자는 링크가 어디로 가는지 알 수 없어요'),
    'label': ('입력칸에 이름표가 없어요', '화면낭독기가 "편집창"이라고만 읽어요'),
    'select-name': ('선택 상자에 이름표가 없어요', '화면낭독기 사용자는 무엇을 고르는지 알 수 없어요'),
    'aria-input-field-name': ('ARIA 입력칸에 이름이 없어요', '화면낭독기 사용자는 무엇을 입력하는지 알 수 없어요'),
    'autocomplete-valid': ('자동 완성 속성이 올바르지 않아요', '보조 기술이 입력값을 채워 줄 수 없어요'),
    'html-has-lang': ('페이지 언어가 지정되지 않았어요', '화면낭독기가 한국어를 다른 언어 발음으로 읽을 수 있어요'),
    'html-lang-valid': ('페이지 언어 값이 올바르지 않아요', '화면낭독기가 엉뚱한 발음으로 읽을 수 있어요'),
    'document-title': ('페이지 제목이 없어요', '여러 탭을 열면 어느 페이지인지 알 수 없어요'),
    'frame-title': ('프레임에 제목이 없어요', '화면낭독기 사용자는 프레임 내용을 짐작할 수 없어요'),
    'meta-viewport': ('확대가 막혀 있어요', '저시력 사용자가 화면을 키워 볼 수 없어요'),
    'aria-allowed-attr': ('허용되지 않은 ARIA 속성을 썼어요', '보조 기술이 요소를 잘못 읽을 수 있어요'),
    'aria-required-attr': ('필수 ARIA 속성이 빠졌어요', '보조 기술이 요소 상태를 알 수 없어요'),
    'aria-valid-attr-value': ('ARIA 속성 값이 올바르지 않아요', '보조 기술이 요소를 잘못 읽을 수 있어요'),
    'aria-hidden-focus': ('숨긴 요소에 포커스가 가요', '키보드 사용자가 보이지 않는 곳으로 이동해요'),
    'nested-interactive': ('누를 수 있는 요소가 겹쳐 있어요', '화면낭독기·키보드 사용자가 안쪽 요소에 갈 수 없어요'),
    'scrollable-region-focusable': ('스크롤 영역에 키보드로 갈 수 없어요', '키보드 사용자는 안의 내용을 볼 수 없어요'),
    'list': ('목록 구조가 올바르지 않아요', '화면낭독기가 항목 수를 잘못 알려 줘요'),
    'listitem': ('목록 항목이 목록 밖에 있어요', '화면낭독기가 목록으로 읽지 못해요'),
    'definition-list': ('정의 목록 구조가 올바르지 않아요', '화면낭독기가 내용을 잘못 묶어 읽어요'),
    'duplicate-id-aria': ('ARIA 가 가리키는 id 가 중복돼요', '보조 기술이 엉뚱한 요소를 연결해 읽어요'),
    'target-size': ('누르는 영역이 너무 작아요', '손 떨림이 있거나 터치하는 사용자가 누르기 어려워요'),
}


def texts_for(rule_id: str, help_text: str, description: str) -> tuple[str, str]:
    """(title, description) for the issue; falls back to axe's text for rules without Korean copy."""
    return KO.get(rule_id, (help_text, description))
