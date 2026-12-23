"""Connect reviewed roster names to stable member records without guessing profiles."""
import argparse
import copy
import hashlib
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlparse
from .completeness import normalized_name
from .registry import CONFIG, load_bundles, validate
from .publish import write
from .person_identity import resolve_person, stage_names, values, canonical_sources, memberships
from .registry_names import LEGAL


def reconcile(bundles):
    result = copy.deepcopy(bundles)
    used_ids = {member['id'] for group in result for member in group['members']}
    added, review = [], []
    by_group = defaultdict(list)
    by_name = defaultdict(list)
    by_source = defaultdict(list)
    owned_by_id = {}
    def index(member):
        for name in stage_names(member) | values(member,LEGAL):by_name[name].append(member)
        for source in canonical_sources(member):by_source[source].append(member)
    for group in result:
        for member in group['members']:
            index(member)
            owned_by_id[member['id']]=member
            ids = memberships(member)
            for gid in ids:
                by_group[gid].append(member)
    for group in result:
        if group.get('artistType')=='solo':
            profile={**group.get('personProfile',{}),'id':group.get('reviewedMemberId') or group['id'],'name':group.get('name'),'aliases':group.get('aliases',[])}
            index(profile)
    for group in result:
        eligible = by_group[group['id']]
        roster = group.get('memberRoster', {})
        for section in ('current', 'former', 'linked'):
            source = roster.get('formerEvidenceUrl' if section == 'former' else 'evidenceUrl')
            parsed = urlparse(source or '')
            for observation in roster.get(section, []):
                person = {**observation, 'groupId': group['id']} if isinstance(observation, dict) else {'name': observation, 'groupId': group['id']}
                name = person.get('name', '')
                decision = resolve_person(person, eligible)
                matches = [member for member in eligible if member['id'] == decision.get('memberId')]
                if decision['decision']=='new':
                    external={m['id']:m for key in stage_names(person)|values(person,LEGAL) for m in by_name[key]}
                    for key in canonical_sources(person):
                        external.update((m['id'],m) for m in by_source[key])
                    if external:
                        candidate=resolve_person(person,list(external.values()))
                        mid=candidate.get('memberId')
                        if candidate['decision']=='match' and mid in owned_by_id:
                            decision=candidate
                            matches=[owned_by_id[mid]]
                            if matches[0] not in eligible:eligible.append(matches[0])
                        else:
                            decision={'decision':'review','reason':'existing-external-person-candidate','memberIds':sorted(external)}
                if not name or decision['decision']=='review' or parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password:
                    review.append({'groupId': group['id'], 'name': name,
                                   'reason': decision['reason'] if decision['decision']=='review' else 'missing-source',
                                   'identity': decision})
                    continue
                if matches:
                    member = matches[0]
                else:
                    digest = hashlib.sha256(normalized_name(name).encode('utf-8')).hexdigest()[:12]
                    mid = group['id'] + '-member-' + digest
                    if mid in used_ids:
                        review.append({'groupId': group['id'], 'name': name, 'reason': 'id-conflict'})
                        continue
                    member = {'id': mid, 'groupId': group['id'], 'name': name, 'aliases': [name],
                              'taggingPolicy': 'explicit-group-context'}
                    used_ids.add(mid)
                    group['members'].append(member)
                    eligible.append(member)
                    index(member)
                    owned_by_id[mid]=member
                    added.append({'groupId': group['id'], 'memberId': mid, 'name': name})
                evidence = {'groupId': group['id'],
                            'status': 'last-known' if section == 'current' and (roster.get('lineup') == 'last' or group.get('groupStatus') == 'disbanded') else section,
                            'sourceUrl': source, 'sourceCheckedAt': roster.get('formerCheckedAt' if section == 'former' else 'checkedAt'),
                            'startDate': None, 'endDate': None}
                history = member.setdefault('membershipHistory', [])
                if evidence not in history:
                    history.append(evidence)
    changed = [group['id'] for group, original in zip(result, bundles) if group != original]
    return result, {'added': added, 'review': review, 'changedGroupIds': changed}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=CONFIG)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    bundles, shared, taxonomy, _ = load_bundles(args.config)
    updated, report = reconcile(bundles)
    validate(updated, shared, taxonomy)
    if args.apply:
        for bundle in updated:
            if bundle['id'] in report['changedGroupIds']:
                write(args.config / 'groups' / (bundle['id'] + '.json'), bundle)
    if args.report:
        write(args.report, report)
    print({'applied': args.apply, 'addedMembers': len(report['added']),
           'changedGroups': len(report['changedGroupIds']), 'needsReview': len(report['review'])})


if __name__ == '__main__':
    main()
