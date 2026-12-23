"""Merge sourced workbook facts into registry inputs while retaining existing IDs."""
import argparse
from collections import Counter, defaultdict
from datetime import date
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from .registry import CONFIG, load_bundles, validate


def sourced(url):
    return isinstance(url, str) and urlsplit(url).scheme == 'https' and bool(urlsplit(url).hostname)


def merge(bundles, tables, as_of):
    groups = {row['id']: row for row in bundles}
    members = {row['id']: row for group in bundles for row in group['members']}
    ids, evidence = defaultdict(set), defaultdict(list)
    for kind, old_id, entity, *_ in tables['ID매핑']:
        if kind in ('그룹', '솔로', '멤버') and entity:
            ids[entity].add((kind, old_id))
    for entity, _, field, value, url, status, kind, checked in tables['근거']:
        if sourced(url):
            evidence[entity, field].append((str(value), url, status, kind, checked))

    counts, review = Counter(), []
    def records(entity, person):
        for kind, old_id in sorted(ids[entity]):
            if person and kind == '멤버' and old_id in members:
                yield members[old_id]
            elif old_id in groups:
                group = groups[old_id]
                if person and kind == '솔로' and group.get('artistType') == 'solo':
                    yield group.setdefault('personProfile', {})
                elif not person and kind == '그룹':
                    yield group

    def fill(record, entity, field, value, aliases):
        matches = [row for label, expected in aliases for row in evidence[entity, label]
                   if row[0].casefold().strip() == str(expected).casefold().strip()]
        if not matches or not value:
            return
        prior = record.get(field)
        if prior:
            current = {"country": prior.get('country') or prior.get('countryCode')} if field == 'birthPlace' and isinstance(prior, dict) else prior
            if current != value:
                review.append({'id': entity, 'field': field, 'existing': prior, 'workbook': value})
            return
        _, url, status, kind, checked = max(matches, key=lambda row: row[2] == 'official_verified')
        record[field] = value
        source = {'sourceUrl': url, 'verificationStatus': status or 'public_source'}
        if kind:
            source['sourceType'] = str(kind)
        if checked:
            source['checkedAt'] = str(checked)[:10]
        record.setdefault('profileSources', {})[field] = source
        counts[field] += 1

    for row in tables['인물']:
        entity, _, _, _, birth, names, codes, region, country, *_ = row
        codes = [code for code in re.split(r'[,/;\s]+', str(codes or '')) if re.fullmatch('[A-Z]{2}', code)]
        for record in records(entity, True):
            if codes:
                fill(record, entity, 'nationalities', list(dict.fromkeys(codes)),
                     [('국적', names), ('국적', ', '.join(codes)), ('nationalities', ', '.join(codes)), ('국적 코드', ', '.join(codes)), ('국적', json.dumps(codes))])
            place = str(region or country or '').strip()
            if place:
                fill(record, entity, 'birthPlace', place, [('출신 지역', place), ('출신 국가', place), ('birthPlace', place)])
            if isinstance(birth, str) and re.fullmatch(r'\d{4}(?:-\d{2}-\d{2})?', birth):
                fill(record, entity, 'birthDate', birth, [('생년월일', birth), ('birthDate', birth)])
                if record.get('birthDate') == birth:
                    record.setdefault('birthDatePrecision', 'day' if len(birth) == 10 else 'year')

    for entity, name, status, role, agency_id, url, verification in tables['소속사이력']:
        status = {'현재': 'current', '과거': 'former', '이전': 'former'}.get(status, status)
        if not name or not agency_id or not sourced(url) or status not in ('current', 'former'):
            continue
        for record in records(entity, str(entity).startswith('p-')):
            rows = record.setdefault('agencyHistory', [])
            role = role or 'agency'
            if any((item.get('agencyId') == agency_id or item.get('labelId') == agency_id or item.get('name') == name)
                   and item.get('role', 'agency') == role and item.get('status') == status for item in rows):
                continue
            if status == 'current' and any(item.get('status') == status and item.get('role', 'agency') == role for item in rows):
                review.append({'id': entity, 'field': 'agencyHistory', 'workbook': name})
                continue
            rows.append({'agencyId': agency_id, 'name': name, 'status': status, 'role': role,
                         'sourceUrl': url, 'verificationStatus': verification or 'public_source'})
            counts['agencyHistory'] += 1

    for entity, _, stage, _, school, status, detail, url in tables['학력']:
        if not school or not sourced(url) or '검정고시' in str(school):
            continue
        for record in records(entity, True):
            try:
                birth = date.fromisoformat(record.get('birthDate') or '')
            except ValueError:
                continue
            if (as_of.year - birth.year - ((as_of.month, as_of.day) < (birth.month, birth.day))) < 19:
                continue
            rows = record.setdefault('educationHistory', [])
            if any(item.get('schoolName') == school and item.get('schoolType') == stage for item in rows):
                continue
            rows.append({'schoolName': school, 'schoolType': stage, 'educationStatus': status,
                         'details': detail, 'evidenceUrls': [url], 'verificationStatus': 'public_source'})
            counts['educationHistory'] += 1
    return counts, review


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workbook', type=Path)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    from openpyxl import load_workbook
    book = load_workbook(args.workbook, read_only=True, data_only=True)
    try:
        tables = {name: list(book[name].iter_rows(min_row=2, values_only=True))
                  for name in ('인물', 'ID매핑', '근거', '소속사이력', '학력')}
    finally:
        book.close()
    bundles, shared, taxonomy, _ = load_bundles()
    before = {row['id']: json.dumps(row, ensure_ascii=False) for row in bundles}
    counts, review = merge(bundles, tables, date.today())
    validate(bundles, shared, taxonomy)
    changed = [row for row in bundles if json.dumps(row, ensure_ascii=False) != before[row['id']]]
    if args.apply:
        for row in changed:
            path = CONFIG / 'groups' / (row['id'] + '.json')
            temporary = path.with_suffix('.workbook.tmp')
            temporary.write_text(json.dumps(row, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            temporary.replace(path)
    report = {'counts': dict(counts), 'files': len(changed), 'reviewCount': len(review)}
    if args.report:
        args.report.write_text(json.dumps({**report, 'review': review}, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
