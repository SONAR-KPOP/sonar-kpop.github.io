"""Export the same public artist catalog shipped with a Pages build."""
import argparse
from collections import defaultdict
import json
from pathlib import Path

from .registry import CONFIG, read


def rows_for(catalog, identities):
    groups = {group['id']: group for group in catalog['groups']}
    members = {member['id']: member for member in catalog['members']}
    people_ids, group_ids = identities.get('people', {}), identities.get('groups', {})
    def group_key(gid):
        return group_ids.get(gid, gid)
    def person_key(pid):
        return people_ids.get(pid, pid)
    output = defaultdict(list)
    people, agencies, schools, evidence = {}, set(), set(), set()
    group_entities = {}
    def profile(entity, record):
        sources = record.get('profileSources', {})
        for field, source in sources.items():
            if not isinstance(source, dict) or not source.get('sourceUrl'):
                continue
            value = record.get(field)
            if isinstance(value, (dict, list)):
                value = json.dumps(value, ensure_ascii=False)
            label = {'birthDate': '생년월일', 'birthPlace': '출신 지역'}.get(field, field)
            evidence.add((entity, None, label, value, source['sourceUrl'], source.get('verificationStatus'),
                          source.get('sourceType'), source.get('checkedAt')))
        for row in record.get('agencyHistory', []):
            agencies.add((entity, row.get('name'), {'current': '현재', 'former': '이전'}.get(row.get('status'), row.get('status')),
                          row.get('role'), row.get('agencyId') or row.get('labelId'), row.get('sourceUrl'), row.get('verificationStatus')))
        for row in record.get('educationHistory', []):
            for url in row.get('evidenceUrls', []):
                if row.get('schoolName') and url.startswith('https://'):
                    schools.add((entity, row.get('schoolType'), row['schoolName'], row.get('educationStatus'), row.get('details'), url))
    for member in members.values():
        pid, gid = member['id'], member['groupId']
        if gid not in groups:
            continue
        entity = person_key(pid)
        people.setdefault(entity, [member['name'], {}, None])
        for field, value in member.items():
            if value and not people[entity][1].get(field):
                people[entity][1][field] = value
        profile(entity, member)
        output['ID매핑'].append(('멤버', pid, entity, group_key(gid)))
        output['활동명이력'].append((entity, group_key(gid), member['name'], member.get('nameEn'), '등록 표기', None, None, None))
        for row in member.get('membershipHistory', []) or [{'groupId': gid}]:
            if row['groupId'] in groups:
                output['활동이력'].append((entity, group_key(row['groupId']), '그룹 멤버', member['name'], row.get('startDate'), row.get('endDate'), row.get('status'), row.get('sourceUrl')))
    for group in groups.values():
        gid, name = group['id'], group['name']
        if group.get('artistType') == 'solo':
            linked = [pid for pid in group.get('relatedMemberIds', []) if pid in members]
            entity = people_ids.get(gid) or (person_key(linked[0]) if len(linked) == 1 else gid)
            record = group.get('personProfile', {})
            person = people.setdefault(entity, [name, {}, group])
            person[2] = group
            for field, value in record.items():
                if value and not person[1].get(field):
                    person[1][field] = value
            profile(entity, record)
            output['ID매핑'].append(('솔로', gid, entity, entity))
            output['활동이력'].append((entity, None, '솔로', name, group.get('soloDebutDate') or group.get('debutDate'), None, group.get('groupStatus'), None))
        else:
            entity = group_key(gid)
            output['ID매핑'].append(('그룹', gid, entity, entity))
            output['그룹'].append((entity, name, group.get('artistType'), group.get('debutDate'), group.get('groupStatus'),
                                 group.get('directoryVisibility'), group.get('registrationStatus'), None))
        profile(entity, group)
        group_entities[gid] = entity
        output['활동명이력'].append((entity, entity, name, group.get('nameEn'), '등록 표기', '예', None, entity))
        for link in group.get('officialLinks', []):
            output['공식링크'].append((entity, link.get('platform'), link.get('url'), link.get('verificationStatus'), link.get('evidenceUrl'), link.get('checkedAt'), None))
    for entity, (name, record, solo) in people.items():
        solo = solo or {}
        place = record.get('birthPlace')
        region, country = (place.get('region') or place.get('city'), place.get('countryCode') or place.get('country')) if isinstance(place, dict) else (place, None)
        nationalities = record.get('nationalities', [])
        codes = ', '.join(value if isinstance(value, str) else value.get('code') or value.get('countryCode') or '' for value in nationalities)
        legal = record.get('legalNames')
        if isinstance(legal, (dict, list)):
            legal = json.dumps(legal, ensure_ascii=False)
        output['인물'].append((entity, name, legal, None, record.get('birthDate'), codes, codes, region, country,
                             '등록' if solo else None, solo.get('soloDebutDate') or solo.get('debutDate'), solo.get('groupStatus'),
                             solo.get('directoryVisibility'), solo.get('registrationStatus'), None, None, None, None))
    order = defaultdict(int)
    for entity, stage, name, status, details, url in sorted(schools, key=str):
        order[entity, stage] += 1
        output['학력'].append((entity, people.get(entity, [None])[0], stage, order[entity, stage], name, status, details, url))
    for channel in catalog.get('channels', []):
        info = channel.get('verification') or {}
        url = channel.get('url')
        if not url and channel.get('platform') == 'youtube' and channel.get('platformId'):
            url = 'https://www.youtube.com/channel/' + channel['platformId']
        targets = list(dict.fromkeys(group_entities[gid] for gid in channel.get('groupIds', []) if gid in group_entities))
        for target in targets:
            output['수집채널'].append((channel['id'], target, channel.get('name'), channel.get('platform'), channel.get('platformId'),
                                    channel.get('handle'), url, channel.get('channelType'), channel.get('official'), channel.get('collectionEnabled'),
                                    channel.get('verificationStatus'), info.get('evidenceUrl'), info.get('checkedAt')))
    output['소속사이력'] = sorted(agencies, key=str)
    output['근거'] = sorted(evidence, key=str)
    return output


HEADERS = {
    '그룹': '그룹 ID|그룹명|구분|데뷔일|활동 상태|공개 범위|등록 범위|출처',
    '인물': '인물 ID|대표 활동명|등록 본명|영문 본명|생년월일|국적|국적 코드|출신 지역|출신 국가|솔로 등록|솔로 데뷔일|솔로 활동 상태|솔로 공개 범위|솔로 등록 범위|솔로 근거|영문 표기 근거|학력 확인 상태|학력 출처',
    '활동이력': '인물 ID|그룹 ID|활동 유형|당시 활동명|합류·솔로 데뷔일|종료일|상태|출처',
    '활동명이력': '대상 ID|활동 범위 ID|활동명|영문 활동명|이름 상태|대표 표시|출처|대표 ID 자동 조회',
    '학력': '인물 ID|활동명|학력 단계|순번|학교명|상태|상세 상태|출처',
    '소속사이력': '대상 ID|소속사명|상태|역할|소속사 ID|출처|검증 상태',
    '공식링크': '대상 ID|플랫폼|URL|확인 상태|출처|확인일|메모',
    'ID매핑': '기존 ID 유형|기존 ID|고유 대상 ID|활동 범위 ID',
    '근거': '대상 ID|활동 범위 ID|항목|확인값|출처|검증 상태|출처 유형|확인일',
    '수집채널': '채널 ID|연결 대상 ID|채널명|플랫폼|플랫폼 채널 ID|핸들|채널 URL|채널 유형|공식|수집 중|검증 상태|출처|확인일',
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--catalog', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    catalog = read(args.catalog)
    path = CONFIG / 'workbook-identities.json'
    rows = rows_for(catalog, read(path) if path.exists() else {})
    book = Workbook()
    book.active.title = '안내'
    book.active.append(('SONAR', '공개 카탈로그 갱신일', catalog.get('updatedAt')))
    for name, header in HEADERS.items():
        sheet = book.create_sheet(name)
        sheet.append(header.split('|'))
        unique_rows = list(dict.fromkeys(rows[name]))
        for row_number, row in enumerate(unique_rows, 2):
            sheet.append(row)
            for column, value in enumerate(row, 1):
                if isinstance(value, str) and value.startswith('='):
                    sheet.cell(row_number, column).data_type = 's'
        sheet.freeze_panes = 'B2'
        sheet.auto_filter.ref = sheet.dimensions
        for index, cell in enumerate(sheet[1], 1):
            cell.font = Font(bold=True, color='FFFFFF')
            cell.fill = PatternFill('solid', fgColor='183B56')
            sheet.column_dimensions[get_column_letter(index)].width = 48 if cell.value in ('출처', 'URL') else 24
        book.active.append((name, len(unique_rows)))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    book.save(args.output)


if __name__ == '__main__':
    main()
