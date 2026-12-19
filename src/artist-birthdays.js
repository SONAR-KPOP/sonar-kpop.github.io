import { uniquePeople } from './artist-insights.js';

const koreanDate = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Asia/Seoul',
  year: 'numeric',
  month: 'numeric',
  day: 'numeric',
});

export function seoulCalendarDate(now = Date.now()) {
  return Object.fromEntries(koreanDate.formatToParts(now)
    .filter(part => part.type !== 'literal')
    .map(part => [part.type, Number(part.value)]));
}

export function birthdayMonth(year, month) {
  return {
    firstWeekday: new Date(Date.UTC(year, month - 1, 1)).getUTCDay(),
    days: new Date(Date.UTC(year, month, 0)).getUTCDate(),
  };
}

function monthAndDay(person) {
  if (['year', 'month'].includes(person.birthDatePrecision) || typeof person.birthDate !== 'string') return null;
  const pieces = /^(?:(\d{4})-|--)?(\d{2})-(\d{2})$/.exec(person.birthDate);
  if (!pieces) return null;
  const [, year, monthText, dayText] = pieces;
  const month = Number(monthText);
  const day = Number(dayText);
  const stamp = new Date(0);
  stamp.setUTCFullYear(Number(year ?? 2000), month - 1, day);
  return (year === undefined || Number(year) > 0) && month === stamp.getUTCMonth() + 1 && day === stamp.getUTCDate()
    ? { month, day }
    : null;
}

export function birthdaysForPeople(directory, favoriteIds = null) {
  const favorites = favoriteIds === null ? null : new Set(favoriteIds);
  return uniquePeople(directory).flatMap(person => {
    const date = monthAndDay(person);
    if (!date) return [];
    const artistIds = [person.id, ...person.soloIds, ...person.memberships.map(membership => membership.groupId)];
    return favorites === null || artistIds.some(id => favorites.has(id)) ? [{ ...person, ...date }] : [];
  });
}
