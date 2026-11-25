export const colors = {
  background: '#F4F6FA',
  backgroundDeep: '#08162D',
  backgroundCobalt: '#08162D',
  navySurface: '#102340',
  elevatedNavy: '#172C4A',
  secondaryLight: '#FFFFFF',
  card: '#FFFFFF',
  text: '#17243A',
  textSecondary: '#66758B',
  textOnDark: '#F8FAFC',
  textSecondaryOnDark: '#CDD3DD',
  primary: '#08162D',
  primaryDark: '#08162D',
  primaryPressed: '#102340',
  secondary: '#08162D',
  softCyan: '#E9EEF5',
  accentSoft: '#F4F6FA',
  secondarySoft: '#F4F6FA',
  border: '#DFE5ED',
  darkBorder: '#263C5A',
  subtleBorder: '#E9EEF5',
  // Legacy glass token names remain for component contract compatibility.
  // Their values are now opaque two-tone surfaces; no blur or translucency is applied.
  glassPrimary: '#FFFFFF',
  glassSecondary: '#E9EEF5',
  glassElevated: '#102340',
  glassBorder: '#DFE5ED',
  glassTint: '#102340',
  glassTabBar: '#FFFFFF',
  inputSurface: '#FFFFFF',
  assistantDeep: '#0F0F0F',
  assistantMid: '#102340',
  assistantGlow: '#FFFFFF',
  success: '#19704A',
  successSoft: '#E5F3EA',
  successOnDark: '#72D6A1',
  warning: '#855C08',
  warningSoft: '#FBF1D8',
  warningOnDark: '#F3CA6B',
  danger: '#B42332',
  dangerSoft: '#FCE9E9',
  dangerOnDark: '#FF929C',
  white: '#FFFFFF',
  inkMuted: '#66758B',
  tabInactive: '#66758B',
} as const;

export const spacing = {
  xs: 4,
  sm: 8,
  md: 12,
  lg: 16,
  xl: 24,
  xxl: 32,
  xxxl: 40,
} as const;

export const radii = {
  icon: 999,
  button: 0,
  sm: 8,
  md: 14,
  lg: 20,
  xl: 24,
  pill: 999,
} as const;

export const typography = {
  hero: { fontSize: 32, lineHeight: 44 },
  pageTitle: { fontSize: 28, lineHeight: 38 },
  sectionHeading: { fontSize: 20, lineHeight: 29 },
  cardHeading: { fontSize: 16, lineHeight: 25 },
  body: { fontSize: 16, lineHeight: 26 },
  caption: { fontSize: 13, lineHeight: 20 },
  status: { fontSize: 12, lineHeight: 19 },
  button: { fontSize: 15, lineHeight: 23 },
} as const;

export const fonts = {
  regular: 'IBMPlexSansArabic_400Regular',
  medium: 'IBMPlexSansArabic_500Medium',
  semibold: 'IBMPlexSansArabic_600SemiBold',
  bold: 'IBMPlexSansArabic_700Bold',
} as const;

export const shadows = {
  card: {
    shadowColor: '#08162D',
    shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.07,
    shadowRadius: 12,
    elevation: 2,
  },
} as const;

