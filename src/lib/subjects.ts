import type { StemSubjectId, StemTopicPreset } from '../types/domain';

export interface SubjectInfo {
  id: StemSubjectId;
  name: string;
  marathiName: string;
  hindiName: string;
  accentHex: string;
  tagline: string;
  defaultTopicId: string;
}

export const STEM_SUBJECTS: SubjectInfo[] = [
  {
    id: 'mathematics',
    name: 'Mathematics',
    marathiName: 'गणित',
    hindiName: 'गणित',
    accentHex: '#F36B32',
    tagline: 'Eigenvalues, calculus derivatives, and linear algebra intuition.',
    defaultTopicId: 'eigenvalues',
  },
  {
    id: 'physics',
    name: 'Physics',
    marathiName: 'भौतिकशास्त्र',
    hindiName: 'भौतिक विज्ञान',
    accentHex: '#19794B',
    tagline: 'Newtonian mechanics, vectors, and Kirchhoff circuit loops.',
    defaultTopicId: 'newtons-laws',
  },
  {
    id: 'computer-science',
    name: 'Computer Science',
    marathiName: 'संगणकशास्त्र',
    hindiName: 'कंप्यूटर विज्ञान',
    accentHex: '#3999D1',
    tagline: 'Dijkstra shortest paths, Big-O complexity, and recursion.',
    defaultTopicId: 'dijkstra',
  },
  {
    id: 'chemistry',
    name: 'Chemistry',
    marathiName: 'रसायनशास्त्र',
    hindiName: 'रसायन विज्ञान',
    accentHex: '#F8CF35',
    tagline: 'Chemical equilibrium, Le Chatelier shifts, and stoichiometry.',
    defaultTopicId: 'equilibrium',
  },
];

export const STEM_TOPIC_PRESETS: StemTopicPreset[] = [
  {
    id: 'newtons-laws',
    subject: 'physics',
    title: "Newton's Second Law & Free-Body Diagrams",
    sampleQuestionMr: 'सर, Newton cha second law ani friction force kasa balance hotat?',
    sampleQuestionHi: 'Sir, inclined plane par normal reaction aur friction component kaise nikalte hain?',
    keyterms: [
      "Newton's second law",
      'free-body diagram',
      'acceleration',
      'normal reaction',
      'coefficient of friction',
      'inertia',
      'momentum',
      'equilibrium',
    ],
    starterPrompt: "Let's explore Newton's laws and free-body forces together.",
  },
  {
    id: 'kirchhoff',
    subject: 'physics',
    title: "Kirchhoff's Voltage & Current Laws",
    sampleQuestionMr: 'Kirchhoff loop law madhe sign convention kasa ghetat?',
    sampleQuestionHi: 'KVL equation likhte waqt potential drop positive kab hota hai?',
    keyterms: [
      "Kirchhoff's voltage law",
      "Kirchhoff's current law",
      'node',
      'mesh analysis',
      'potential difference',
      'impedance',
      'ohm',
      'EMF',
    ],
    starterPrompt: "Let's analyze a multi-loop circuit using Kirchhoff's laws.",
  },
  {
    id: 'eigenvalues',
    subject: 'mathematics',
    title: 'Eigenvalues & Eigenvectors',
    sampleQuestionMr: 'Eigenvalues ani eigenvectors geometric drushtya kay dakavtat?',
    sampleQuestionHi: 'Characteristic equation det(A - lambda I) = 0 ka geometric meaning kya hai?',
    keyterms: [
      'eigenvalue',
      'eigenvector',
      'determinant',
      'characteristic polynomial',
      'linear transformation',
      'diagonalization',
      'identity matrix',
      'trace',
    ],
    starterPrompt: 'Let us visualize how eigenvectors stretch without rotating.',
  },
  {
    id: 'dijkstra',
    subject: 'computer-science',
    title: "Dijkstra's Shortest Path Algorithm",
    sampleQuestionMr: 'Dijkstra algorithm negative edge weights var ka fail hoto?',
    sampleQuestionHi: 'Dijkstra mein priority queue aur relaxation step kaise kaam karta hai?',
    keyterms: [
      'Dijkstra',
      'priority queue',
      'min-heap',
      'edge relaxation',
      'greedy algorithm',
      'adjacency list',
      'time complexity',
      'Bellman-Ford',
    ],
    starterPrompt: "Let's walk through Dijkstra's relaxation step with a weighted graph.",
  },
  {
    id: 'big-o',
    subject: 'computer-science',
    title: 'Big-O Asymptotic Complexity',
    sampleQuestionMr: 'Binary search chi O(log n) complexity kashi yete?',
    sampleQuestionHi: 'Merge sort aur quick sort ke worst-case Big-O mein kya farak hai?',
    keyterms: [
      'Big-O',
      'O(log n)',
      'O(n log n)',
      'asymptotic',
      'binary search',
      'recurrence relation',
      'space complexity',
      'amortized',
    ],
    starterPrompt: 'Let us compare logarithmic and quadratic growth curves.',
  },
  {
    id: 'equilibrium',
    subject: 'chemistry',
    title: "Chemical Equilibrium & Le Chatelier's Principle",
    sampleQuestionMr: 'Pressure vadhavlyavar Le Chatelier principle nusar equilibrium kuthe shift hoto?',
    sampleQuestionHi: 'Kc aur Kp ke beech relation delta n_g par kaise depend karta hai?',
    keyterms: [
      "Le Chatelier's principle",
      'equilibrium constant',
      'enthalpy',
      'endothermic',
      'exothermic',
      'molarity',
      'Gibbs free energy',
      'stoichiometry',
    ],
    starterPrompt: 'Let us trace forward and reverse reaction rates at equilibrium.',
  },
];

export function getTopicPreset(topicId?: string | null): StemTopicPreset {
  return STEM_TOPIC_PRESETS.find((t) => t.id === topicId) ?? STEM_TOPIC_PRESETS[0]!;
}
