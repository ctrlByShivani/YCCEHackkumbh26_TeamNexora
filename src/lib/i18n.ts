import type { SupportedLocale, VoiceLanguageCode } from '../types/domain';

export interface LocalizedStrings {
  navHowItWorks: string;
  navFeatures: string;
  navLanguages: string;
  navTechnology: string;
  navEngineering: string;
  navEvaluation: string;
  signIn: string;
  startLearning: string;
  heroTitlePrefix: string;
  heroTitleAccent: string;
  heroTitleSuffix: string;
  heroSubtitle: string;
  seeHowItWorks: string;
  cap1Title: string;
  cap1Desc: string;
  cap2Title: string;
  cap2Desc: string;
  cap3Title: string;
  cap3Desc: string;
  featuresHeading: string;
  featuresSubheading: string;
  howHeading: string;
  subjectsHeading: string;
  subjectsSubheading: string;
  languagesHeading: string;
  languagesSubheading: string;
  techHeading: string;
  techSubheading: string;
  ctaHeading: string;
  ctaSubtitle: string;
  classroomLabel: string;
  micStartHint: string;
}

const EN_STRINGS: LocalizedStrings = {
  navHowItWorks: 'How it works',
  navFeatures: 'Features',
  navLanguages: 'Languages',
  navTechnology: 'Technology',
  navEngineering: 'Telemetry',
  navEvaluation: 'Evaluation',
  signIn: 'Sign in',
  startLearning: 'Start learning',
  heroTitlePrefix: 'Big ideas.',
  heroTitleAccent: 'In your own',
  heroTitleSuffix: 'language.',
  heroSubtitle:
    'Ask, interrupt and understand STEM concepts naturally in Marathi, Hindi and English.',
  seeHowItWorks: 'See how it works',
  cap1Title: 'Real-time voice conversation',
  cap1Desc:
    'Target p50 TTFA <900 ms and p95 <1500 ms (engineering target until measured in Evaluation).',
  cap2Title: 'Code-mixed STEM fluency',
  cap2Desc:
    'Speak Marathi or Hindi mixed naturally with English formulas, equations and technical terms.',
  cap3Title: 'Natural mid-sentence barge-in',
  cap3Desc:
    'Target <300 ms audio cutoff when you interrupt to ask why a step works (engineering target).',
  featuresHeading: 'Built for thinking aloud, not typing prompts.',
  featuresSubheading:
    'Every conversation pairs natural spoken explanations with synchronized formulas, diagrams and code.',
  howHeading: 'Three steps from question to clarity',
  subjectsHeading: 'Explore STEM subjects with live voice & board',
  subjectsSubheading:
    'Preload topic terminology directly into your classroom session and speak naturally.',
  languagesHeading: 'Think in your mother tongue. Keep technical precision.',
  languagesSubheading:
    'Students rarely speak pure textbook translations. Anuvad AI preserves English STEM terms inside Marathi and Hindi dialogue.',
  techHeading: 'Sub-second streaming, transparent telemetry',
  techSubheading:
    'Engineered around full-duplex WebRTC audio, server-side keyterm biasing and zero fabricated benchmarks.',
  ctaHeading: 'Ready to talk through your toughest STEM topic?',
  ctaSubtitle:
    'Open the voice classroom, pick Marathi, Hindi or English, and interrupt whenever a concept needs clarity.',
  classroomLabel: 'Live Voice Classroom',
  micStartHint: 'Microphone activates only when you click Start voice session.',
};

const MR_STRINGS: LocalizedStrings = {
  ...EN_STRINGS,
  navHowItWorks: 'कार्यपद्धती',
  navFeatures: 'वैशिष्ट्ये',
  navLanguages: 'भाषा',
  navTechnology: 'तंत्रज्ञान',
  navEngineering: 'टेलीमेट्री',
  navEvaluation: 'मूल्यमापन',
  signIn: 'साइन इन',
  startLearning: 'शिकायला सुरुवात करा',
  heroTitlePrefix: 'मोठ्या कल्पना.',
  heroTitleAccent: 'तुमच्या स्वतःच्या',
  heroTitleSuffix: 'भाषेत.',
  heroSubtitle:
    'मराठी, हिन्दी आणि इंग्रजी तांत्रिक शब्दांसह विज्ञान आणि गणितातील संकल्पना बोलून आणि प्रश्न विचारून समजून घ्या.',
  seeHowItWorks: 'कसे काम करते ते पहा',
  cap1Title: 'रिअल-टाइम संभाषण',
  cap1Desc: 'लक्ष्य p50 TTFA <900 ms आणि p95 <1500 ms (मापन होईपर्यंत अभियांत्रिकी लक्ष्य).',
  cap2Title: 'कोड-मिक्स्ड STEM समज',
  cap2Desc: 'मराठी किंवा हिंदी वाक्यांत इंग्रजी सूत्रे व तांत्रिक शब्द नैसर्गिकरीत्या वापरा.',
  cap3Title: 'मध्यभागी नैसर्गिक प्रश्न',
  cap3Desc: 'शिक्षक बोलत असताना अडवून शंका विचारा — लक्ष्य <300 ms ऑडिओ कटऑफ.',
  featuresHeading: 'टाईप न करता बोलून समजून घेण्यासाठी.',
  howHeading: 'प्रश्नापासून स्पष्टतेपर्यंत तीन टप्पे',
  subjectsHeading: 'STEM विषयांसाठी थेट व्हॉईस क्लासरूम',
  languagesHeading: 'मातृभाषेत विचार करा. अचूक संकल्पना शिका.',
  ctaHeading: 'कठीण STEM संकल्पना सोप्या शब्दांत समजून घ्यायला तयार आहात का?',
  classroomLabel: 'थेट व्हॉईस क्लासरूम',
  micStartHint: 'तुम्ही बटण दाबल्यावरच मायक्रोफोन सुरू होईल.',
};

const HI_STRINGS: LocalizedStrings = {
  ...EN_STRINGS,
  navHowItWorks: 'यह कैसे काम करता है',
  navFeatures: 'विशेषताएँ',
  navLanguages: 'भाषाएँ',
  navTechnology: 'तकनीक',
  navEngineering: 'टेलीमेट्री',
  navEvaluation: 'मूल्यांकन',
  signIn: 'साइन इन',
  startLearning: 'सीखना शुरू करें',
  heroTitlePrefix: 'बड़े विचार.',
  heroTitleAccent: 'आपकी अपनी',
  heroTitleSuffix: 'भाषा में.',
  heroSubtitle:
    'मराठी, हिन्दी और अंग्रेज़ी तकनीकी शब्दों के साथ STEM अवधारणाएँ बोलकर, टोककर और समझकर सीखें।',
  seeHowItWorks: 'देखें कैसे काम करता है',
  cap1Title: 'रीयल-टाइम वॉइस संवाद',
  cap1Desc: 'लक्ष्य p50 TTFA <900 ms और p95 <1500 ms (मापन से पहले इंजीनियरिंग लक्ष्य).',
  cap2Title: 'कोड-मिक्स्ड STEM समझ',
  cap2Desc: 'मराठी या हिन्दी में बोलते समय अंग्रेज़ी फॉर्मूले और तकनीकी शब्द सहज रखें।',
  cap3Title: 'बीच में सहज सवाल पूछें',
  cap3Desc: 'ट्यूटर को बीच में रोककर शंका पूछें — लक्ष्य <300 ms ऑडियो कटऑफ।',
  featuresHeading: 'टाइप करने के बजाय बोलकर सीखने के लिए निर्मित.',
  howHeading: 'सवाल से स्पष्ट समझ तक तीन कदम',
  subjectsHeading: 'STEM विषयों के लिए लाइव वॉइस क्लासरूम',
  languagesHeading: 'मातृभाषा में सोचें। सटीक विज्ञान सीखें।',
  ctaHeading: 'क्या आप किसी कठिन STEM विषय पर बात करने के लिए तैयार हैं?',
  classroomLabel: 'लाइव वॉइस क्लासरूम',
  micStartHint: 'माइक्रोफोन केवल आपके शुरू करने पर ही चालू होगा।',
};

const DICTIONARY: Record<SupportedLocale, LocalizedStrings> = {
  en: EN_STRINGS,
  mr: MR_STRINGS,
  hi: HI_STRINGS,
};

export function getLocaleStrings(locale: SupportedLocale): LocalizedStrings {
  return DICTIONARY[locale] ?? EN_STRINGS;
}

export function localeToVoiceLanguage(locale: SupportedLocale): VoiceLanguageCode {
  if (locale === 'mr') return 'mr-IN';
  if (locale === 'hi') return 'hi-IN';
  return 'en-IN';
}
