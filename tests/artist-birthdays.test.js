import test from 'node:test';
import assert from 'node:assert/strict';
import { birthdayMonth, birthdaysForPeople, seoulCalendarDate } from '../src/artist-birthdays.js';
import { personDirectory } from '../src/person-directory.js';

test('birthdays resolve stable member and solo identities without merging names', () => {
  const catalog = {
    groups: [
      { id: 'group', name: 'Group' },
      { id: 'solo', name: 'Same', artistType: 'solo', relatedMemberIds: ['member'] },
      { id: 'unlinked-solo', name: 'Same', artistType: 'solo', personProfile: { birthDate: '--02-29' } },
    ],
    members: [
      { id: 'member', name: 'Same', groupId: 'group', birthDate: '2000-02-29' },
      { id: 'different-member', name: 'Same', groupId: 'group', birthDate: '2003-02-25' },
      { id: 'year-only', name: 'Year only', groupId: 'group', birthDate: '2001' },
      { id: 'month-only', name: 'Month only', groupId: 'group', birthDate: '2001-02' },
      { id: 'impossible', name: 'Invalid', groupId: 'group', birthDate: '2001-02-29' },
    ],
  };
  const directory = personDirectory(catalog);
  const birthdays = birthdaysForPeople(directory);
  const byId = new Map(birthdays.map(person => [person.personId, person]));
  assert.equal(byId.size, 3);
  assert.equal(byId.get('member').day, 29);
  assert.equal(byId.get('different-member').day, 25);
  assert.equal(byId.get('unlinked-solo').day, 29);
  assert.deepEqual(birthdaysForPeople(directory, ['solo']).map(person => person.personId), ['member']);
  assert.deepEqual(birthdaysForPeople(directory, []), []);
});

test('calendar uses the date in Korea and retains every valid day in leap years', () => {
  assert.deepEqual(seoulCalendarDate(Date.parse('2028-02-28T15:00:00Z')), { year: 2028, month: 2, day: 29 });
  assert.deepEqual(birthdayMonth(2028, 2), { firstWeekday: 2, days: 29 });
  assert.deepEqual(birthdayMonth(2027, 2), { firstWeekday: 1, days: 28 });
});
