import React, { useMemo, useState } from 'react';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import { birthdayMonth, birthdaysForPeople, seoulCalendarDate } from './artist-birthdays.js';
import { formatMessage, localize, useLanguage } from './i18n.js';
import './artist-birthday-calendar.css';

export default function ArtistBirthdayCalendar({ directory, clock, favoriteIds, hardBlocked, onPersonOpen }) {
  const language = useLanguage();
  const today = seoulCalendarDate(clock);
  const [date, setDate] = useState(today);
  const [favoritesOnly, setFavoritesOnly] = useState(false);
  const { year, month, day } = date;
  const { firstWeekday, days } = birthdayMonth(year, month);
  const formats = useMemo(() => ({
    month: new Intl.DateTimeFormat(language, { year: 'numeric', month: 'long', timeZone: 'UTC' }),
    weekday: new Intl.DateTimeFormat(language, { weekday: 'short', timeZone: 'UTC' }),
    day: new Intl.DateTimeFormat(language, { month: 'long', day: 'numeric', weekday: 'short', timeZone: 'UTC' }),
  }), [language]);
  const namesByDay = useMemo(() => {
    const byDay = new Map();
    const blocked = new Set(hardBlocked);
    for (const person of birthdaysForPeople(directory, favoritesOnly ? favoriteIds : null)) {
      if (person.month !== month || blocked.has(person.id) || person.soloIds.some(id => blocked.has(id))) continue;
      const people = byDay.get(person.day) || [];
      people.push(person);
      byDay.set(person.day, people);
    }
    for (const people of byDay.values()) people.sort((a, b) => a.name.localeCompare(b.name, language));
    return byDay;
  }, [directory, favoriteIds, favoritesOnly, hardBlocked, language, month]);

  const dateForDay = value => new Date(Date.UTC(year, month - 1, value));
  const people = namesByDay.get(day) || [];
  const changeMonth = offset => {
    const next = new Date(Date.UTC(year, month - 1 + offset, 1));
    setDate({ year: next.getUTCFullYear(), month: next.getUTCMonth() + 1, day: 1 });
  };

  return localize(<section className="artist-birthday-calendar" aria-label="생일 달력">
    <div className="artist-birthday-toolbar">
      <div className="artist-birthday-navigation">
        <button type="button" className="directory-control" onClick={() => changeMonth(-1)} aria-label="이전 달"><ChevronLeft size={18}/></button>
        <h3>{formats.month.format(dateForDay(1))}</h3>
        <button type="button" className="directory-control" onClick={() => changeMonth(1)} aria-label="다음 달"><ChevronRight size={18}/></button>
      </div>
      <div className="artist-birthday-actions">
        <button type="button" className="directory-control" onClick={() => setDate(today)}>오늘</button>
        <button type="button" className="directory-control" aria-pressed={favoritesOnly} onClick={() => setFavoritesOnly(value => !value)}>선호 아티스트만</button>
      </div>
    </div>
    <div className="artist-birthday-layout">
      <div className="artist-birthday-grid">
        {Array.from({ length: 7 }, (_, index) => <span className="artist-birthday-weekday" key={index} aria-hidden="true">
          {formats.weekday.format(new Date(Date.UTC(2024, 0, 7 + index)))}
        </span>)}
        {Array.from({ length: firstWeekday }, (_, index) => <span key={`offset-${index}`} aria-hidden="true"/>)}
        {Array.from({ length: days }, (_, index) => {
          const value = index + 1;
          const count = namesByDay.get(value)?.length || 0;
          const current = year === today.year && month === today.month && value === today.day;
          const label = formatMessage('{date} · 생일 {count}명', { date: formats.day.format(dateForDay(value)), count }, language);
          return <button type="button" className="artist-birthday-day" key={value} aria-pressed={day === value}
            aria-current={current ? 'date' : undefined} aria-label={label}
            onClick={() => setDate(previous => ({ ...previous, day: value }))}>
            <span>{value}</span>{count > 0 && <small aria-hidden="true">{count}</small>}
          </button>;
        })}
      </div>
      <div className="artist-birthday-people">
        <h3 aria-live="polite">{formats.day.format(dateForDay(day))}</h3>
        {people.length ? <ul>{people.map(person => {
          const groups = [...new Set(person.memberships.map(relation => relation.name))];
          const name = language === 'ko' ? person.nameKo || person.name : person.name;
          return <li key={person.id}>
            <button type="button" onClick={() => onPersonOpen(person)}>
              <strong data-no-translate>{name}</strong>
              {groups.length > 0 ? <small data-no-translate>{groups.join(' · ')}</small> : <small>솔로</small>}
            </button>
          </li>;
        })}</ul> : <p>이 날짜에 등록된 생일이 없습니다.</p>}
      </div>
    </div>
  </section>, language);
}
