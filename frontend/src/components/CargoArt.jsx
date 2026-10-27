// Original illustrations drawn in SVG, so there are no licensing issues.
// To use real photos later, put them in public/cargo/<slug>.jpg and render <img> instead.
const ART = {
  'agri-grains': (<>
    <path d="M32 74 Q26 42 44 30 L76 30 Q94 42 88 74 Z" fill="#d6a74a" />
    <rect x="46" y="23" width="28" height="9" rx="4" fill="#b8862f" />
    <path d="M60 46 v22 M51 52 l9 -7 l9 7 M51 62 l9 -7 l9 7" stroke="#7a5516" strokeWidth="3" fill="none" strokeLinecap="round" />
  </>),
  'coal-minerals': (<>
    <path d="M10 74 L44 36 L64 56 L84 28 L112 74 Z" fill="#374151" />
    <circle cx="40" cy="64" r="5" fill="#6b7280" /><circle cx="72" cy="62" r="4" fill="#6b7280" /><circle cx="90" cy="66" r="5" fill="#4b5563" />
  </>),
  construction: (<>
    {[0, 1, 2].map((r) => [0, 1, 2].map((c) => (
      <rect key={`${r}${c}`} x={22 + c * 26 + (r % 2) * 12} y={22 + r * 17} width="24" height="15" rx="2" fill="#c2410c" stroke="#fed7aa" strokeWidth="1.5" />
    )))}
  </>),
  'steel-metal': (<>
    <rect x="22" y="26" width="76" height="8" fill="#94a3b8" /><rect x="56" y="34" width="8" height="26" fill="#64748b" /><rect x="22" y="60" width="76" height="8" fill="#94a3b8" />
    <rect x="30" y="72" width="60" height="4" rx="2" fill="#cbd5e1" />
  </>),
  machinery: (<>
    <circle cx="60" cy="42" r="22" fill="none" stroke="#475569" strokeWidth="10" strokeDasharray="9 6" />
    <circle cx="60" cy="42" r="15" fill="#64748b" /><circle cx="60" cy="42" r="6" fill="#e2e8f0" />
  </>),
  vehicles: (<>
    <path d="M18 56 L28 38 Q31 32 38 32 L82 32 Q89 32 92 38 L102 56 Z" fill="#2563eb" />
    <rect x="12" y="52" width="96" height="16" rx="5" fill="#1d4ed8" />
    <circle cx="36" cy="70" r="9" fill="#1f2937" /><circle cx="84" cy="70" r="9" fill="#1f2937" />
    <circle cx="36" cy="70" r="3.5" fill="#d1d5db" /><circle cx="84" cy="70" r="3.5" fill="#d1d5db" />
  </>),
  containers: (<>
    <rect x="14" y="30" width="92" height="42" rx="3" fill="#0e7490" />
    {[0, 1, 2, 3, 4, 5, 6, 7].map((i) => <rect key={i} x={22 + i * 11} y="34" width="4" height="34" fill="#155e75" />)}
    <rect x="14" y="30" width="92" height="5" fill="#164e63" />
  </>),
  perishable: (<>
    <rect x="22" y="34" width="76" height="38" rx="5" fill="#bae6fd" stroke="#0284c7" strokeWidth="3" />
    <text x="60" y="63" textAnchor="middle" fontSize="30" fill="#0369a1">❄</text>
  </>),
  chemicals: (<>
    <rect x="34" y="26" width="30" height="46" rx="6" fill="#b45309" />
    <rect x="34" y="38" width="30" height="5" fill="#92400e" /><rect x="34" y="56" width="30" height="5" fill="#92400e" />
    <path d="M86 30 L102 60 L70 60 Z" fill="#facc15" stroke="#1f2937" strokeWidth="3" strokeLinejoin="round" />
    <path d="M86 40 v10" stroke="#1f2937" strokeWidth="3" strokeLinecap="round" /><circle cx="86" cy="55" r="1.8" fill="#1f2937" />
  </>),
  other: (<>
    <path d="M24 34 L60 22 L96 34 L96 66 L60 78 L24 66 Z" fill="#c8a165" stroke="#8a6a35" strokeWidth="2.5" strokeLinejoin="round" />
    <path d="M60 22 V50 M24 34 L60 50 L96 34" stroke="#8a6a35" strokeWidth="2.5" fill="none" />
    <text x="60" y="72" textAnchor="middle" fontSize="16" fontWeight="700" fill="#5b4320">?</text>
  </>),
};

export default function CargoArt({ slug }) {
  return (
    <svg viewBox="0 0 120 90" role="img" aria-hidden="true" className="cargo-svg">
      {ART[slug] || ART.other}
    </svg>
  );
}
