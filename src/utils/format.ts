import type { TaskStatus } from '@/types';

export function formatArabicDate(value: string, includeTime = false) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat('ar-EG', {
    day: 'numeric',
    month: 'long',
    year: 'numeric',
    ...(includeTime ? { hour: 'numeric', minute: '2-digit' } : {}),
  }).format(date);
}

export function taskStatusLabel(status: TaskStatus) {
  return {
    pending: 'قيد الانتظار',
    completed: 'مكتملة',
    submitted: 'تم الإرسال',
    reviewed: 'تمت المراجعة',
  }[status];
}

export function createId(prefix: string) {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
}

