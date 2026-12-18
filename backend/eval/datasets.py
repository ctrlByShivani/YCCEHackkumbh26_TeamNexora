from __future__ import annotations

from dataclasses import dataclass

DATASET_PROVENANCE = {
    "suite_id": "anuvad_stem_20_v1",
    "reference_corpora": [
        {
            "name": "AI4Bharat Vistaar",
            "source": "https://github.com/AI4Bharat/vistaar",
            "splits": "Marathi (mr) & Hindi (hi) ASR eval benchmarks",
            "license": "MIT (tooling) / CC-BY-4.0 & CC0 (underlying FLEURS/Kathbath subsets)",
        },
        {
            "name": "AI4Bharat IndicVoices",
            "source": "https://huggingface.co/datasets/ai4bharat/IndicVoices",
            "splits": "Gated natural conversational Marathi & Hindi splits",
            "license": "CC-BY-4.0 (requires HuggingFace gated access acceptance)",
        },
    ],
    "substitution_note": (
        "Public IndicVoices/Vistaar splits are conversational and rarely concentrate dense "
        "undergraduate English STEM vocabulary. This 20-utterance stress suite uses original "
        "Marathi/Hindi code-mixed STEM prompts containing 25 exact English technical terms, "
        "mixed with 10 dB SNR classroom babble noise; live audio synthesis/recognition runs "
        "against Sarvam APIs when SARVAM_API_KEY is configured."
    ),
}

TWENTY_FIVE_STEM_KEYTERMS: list[str] = [
    "Newton's second law",
    "free-body diagram",
    "normal reaction",
    "coefficient of friction",
    "momentum",
    "inertia",
    "Kirchhoff's voltage law",
    "mesh analysis",
    "potential difference",
    "impedance",
    "eigenvalue",
    "eigenvector",
    "determinant",
    "characteristic polynomial",
    "diagonalization",
    "Dijkstra",
    "priority queue",
    "min-heap",
    "edge relaxation",
    "Bellman-Ford",
    "Big-O",
    "binary search",
    "amortized",
    "Le Chatelier's principle",
    "enthalpy",
]


@dataclass(frozen=True)
class StemStressUtterance:
    id: str
    language: str
    transcript_reference: str
    embedded_terms: tuple[str, ...]


STEM_STRESS_UTTERANCES: tuple[StemStressUtterance, ...] = (
    StemStressUtterance(
        id="mr-phy-01",
        language="mr-IN",
        transcript_reference="सर, Newton's second law वापरून free-body diagram कसा काढायचा?",
        embedded_terms=("Newton's second law", "free-body diagram"),
    ),
    StemStressUtterance(
        id="hi-phy-02",
        language="hi-IN",
        transcript_reference="Sir, inclined plane par normal reaction aur coefficient of friction kaise balance hote hain?",
        embedded_terms=("normal reaction", "coefficient of friction"),
    ),
    StemStressUtterance(
        id="mr-phy-03",
        language="mr-IN",
        transcript_reference="Variable mass system मध्ये momentum आणि inertia कसे मोजतात?",
        embedded_terms=("momentum", "inertia"),
    ),
    StemStressUtterance(
        id="hi-phy-04",
        language="hi-IN",
        transcript_reference="Loop equation mein Kirchhoff's voltage law lagate waqt sign convention kya hoga?",
        embedded_terms=("Kirchhoff's voltage law",),
    ),
    StemStressUtterance(
        id="mr-phy-05",
        language="mr-IN",
        transcript_reference="Multi-loop circuit साठी mesh analysis मध्ये potential difference सकारात्मक कधी घेतात?",
        embedded_terms=("mesh analysis", "potential difference"),
    ),
    StemStressUtterance(
        id="hi-phy-06",
        language="hi-IN",
        transcript_reference="AC circuit mein resistance aur reactance milakar total impedance kaise banta hai?",
        embedded_terms=("impedance",),
    ),
    StemStressUtterance(
        id="mr-math-07",
        language="mr-IN",
        transcript_reference="Matrix चा eigenvalue आणि eigenvector geometric दृष्ट्या काय दाखवतो?",
        embedded_terms=("eigenvalue", "eigenvector"),
    ),
    StemStressUtterance(
        id="hi-math-08",
        language="hi-IN",
        transcript_reference="Determinant zero aane par characteristic polynomial ke roots kaise behave karte hain?",
        embedded_terms=("determinant", "characteristic polynomial"),
    ),
    StemStressUtterance(
        id="mr-math-09",
        language="mr-IN",
        transcript_reference="Symmetric matrix चे diagonalization नेहमी शक्य असते का?",
        embedded_terms=("diagonalization",),
    ),
    StemStressUtterance(
        id="hi-cs-10",
        language="hi-IN",
        transcript_reference="Shortest path ke liye Dijkstra algorithm mein priority queue kyun zaroori hai?",
        embedded_terms=("Dijkstra", "priority queue"),
    ),
    StemStressUtterance(
        id="mr-cs-11",
        language="mr-IN",
        transcript_reference="Min-heap वापरल्यास edge relaxation चा वेग कसा वाढतो?",
        embedded_terms=("min-heap", "edge relaxation"),
    ),
    StemStressUtterance(
        id="hi-cs-12",
        language="hi-IN",
        transcript_reference="Negative edge weight hone par Dijkstra ki jagah Bellman-Ford kyun use karte hain?",
        embedded_terms=("Dijkstra", "Bellman-Ford"),
    ),
    StemStressUtterance(
        id="mr-cs-13",
        language="mr-IN",
        transcript_reference="Sorted array वर binary search ची Big-O complexity logarithmic का असते?",
        embedded_terms=("binary search", "Big-O"),
    ),
    StemStressUtterance(
        id="hi-cs-14",
        language="hi-IN",
        transcript_reference="Dynamic array resize karne ki amortized time complexity constant kaise rehti hai?",
        embedded_terms=("amortized",),
    ),
    StemStressUtterance(
        id="mr-chem-15",
        language="mr-IN",
        transcript_reference="Pressure वाढवल्यावर Le Chatelier's principle नुसार equilibrium कुठे shift होतो?",
        embedded_terms=("Le Chatelier's principle",),
    ),
    StemStressUtterance(
        id="hi-chem-16",
        language="hi-IN",
        transcript_reference="Endothermic reaction mein temperature badhane par enthalpy aur equilibrium par kya asar padta hai?",
        embedded_terms=("enthalpy",),
    ),
    StemStressUtterance(
        id="mr-phy-17",
        language="mr-IN",
        transcript_reference="Collision नंतर total momentum conserved राहतो का जर external force नसेल?",
        embedded_terms=("momentum",),
    ),
    StemStressUtterance(
        id="hi-math-18",
        language="hi-IN",
        transcript_reference="Agar matrix ka determinant zero ho toh kya zero ek eigenvalue hoga?",
        embedded_terms=("determinant", "eigenvalue"),
    ),
    StemStressUtterance(
        id="mr-cs-19",
        language="mr-IN",
        transcript_reference="Bellman-Ford आणि Dijkstra यांच्या Big-O time complexity मध्ये काय फरक आहे?",
        embedded_terms=("Bellman-Ford", "Dijkstra", "Big-O"),
    ),
    StemStressUtterance(
        id="hi-phy-20",
        language="hi-IN",
        transcript_reference="Kirchhoff's voltage law aur impedance matching audio circuit mein kaise kaam karte hain?",
        embedded_terms=("Kirchhoff's voltage law", "impedance"),
    ),
)
