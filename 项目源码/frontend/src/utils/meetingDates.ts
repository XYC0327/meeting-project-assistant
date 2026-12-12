// Shared by the history filter, meeting editor and transcript confirmation.
const currentYear = Number(new Intl.DateTimeFormat('en', { timeZone: 'Asia/Shanghai', year: 'numeric' }).format(new Date()))
export const firstMeetingYear = currentYear - 10
export const lastMeetingYear = currentYear + 5
export const meetingDateRange = `${firstMeetingYear}–${lastMeetingYear} 年`
export function isMeetingDateDisabled(date: Date): boolean {
  return !Number.isFinite(date.getTime()) || date.getFullYear() < firstMeetingYear || date.getFullYear() > lastMeetingYear
}
