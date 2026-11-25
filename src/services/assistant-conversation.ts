import type { Patient, UserRole } from '@/types';

export function normalizeArabic(value: string) {
  return value
    .toLocaleLowerCase('ar')
    .replace(/[ًٌٍَُِّْـ]/g, '')
    .replace(/[أإآ]/g, 'ا')
    .replace(/ى/g, 'ي')
    .replace(/ة/g, 'ه')
    .replace(/[^\p{L}\p{N}\s]/gu, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

export function getCasualAssistantReply(
  question: string,
  role: UserRole,
  displayName: string,
): string | null {
  const normalized = normalizeArabic(question);
  const nameParts = displayName.split(/\s+/).filter(Boolean);
  const firstName = role === 'doctor'
    ? nameParts.find((part) => !/^(دكتور|د|الطبيب)$/.test(normalizeArabic(part))) ?? nameParts.at(-1) ?? displayName
    : nameParts[0] ?? displayName;

  if (/اسمك ايه|اسمك|انت مين|مين انت/.test(normalized)) {
    return 'اسمي CareLoop، وموجود هنا عشان أساعدك تستخدم CareLoop وتراجع المعلومات المصرح بها.';
  }
  if (/انا مين|نوع حساب|دكتور ولا مريض|طبيب ولا مريض/.test(normalized)) {
    return role === 'doctor'
      ? `أنت داخل بحساب طبيب باسم ${displayName}.`
      : `أنت داخل بحساب مريض باسم ${displayName}.`;
  }
  if (/^(السلام عليكم|وعليكم السلام|اهلا|اهلين|ازيك|عامل ايه|صباح الخير|مساء الخير|هاي|hello)(?:$|\s)/.test(normalized)) {
    return role === 'doctor'
      ? `أهلًا يا دكتور ${firstName}، أنا بخير وجاهز أساعدك. أخبارك إيه؟`
      : `أهلًا يا ${firstName}، أنا بخير وجاهز أساعدك. عامل إيه؟`;
  }
  if (/^(شكرا|متشكر|تسلم|تمام شكرا)/.test(normalized)) {
    return 'العفو، أنا موجود في أي وقت تحتاجني.';
  }
  return null;
}

export function findMentionedPatients(question: string, patients: Patient[]) {
  const normalizedQuestion = normalizeArabic(question);
  const exactMatches = patients.filter((patient) =>
    normalizedQuestion.includes(normalizeArabic(patient.name)),
  );
  if (exactMatches.length) return exactMatches;

  return patients.filter((patient) => {
    const meaningfulNameParts = normalizeArabic(patient.name)
      .split(' ')
      .filter((part) => part.length > 2);
    return meaningfulNameParts.some((part) => normalizedQuestion.includes(part));
  });
}

export function isPatientContextFollowUp(question: string) {
  return /طلبت منه|قلت له|قلتله|اخر مره|المره اللي فاتت|كان عنده|كان بيعاني|فاكره|فاكرها|سجله|تعليماته|تحاليله|ادويته|العلاج بتاعه/.test(
    normalizeArabic(question),
  );
}
