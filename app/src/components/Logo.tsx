// The Elvejr mark: four hours as bars. Three olive bars hang from a shared top
// edge; the short pink one sits low on its own: the cleanest hour drops out.
// Master files are in brand/.
export default function Logo({ size = 30 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 256 256" aria-hidden="true" focusable="false">
      <rect x="17.0" y="61.4" width="44.4" height="133.2" rx="14.8" fill="var(--ink)" />
      <rect x="76.2" y="61.4" width="44.4" height="96.2" rx="14.8" fill="var(--ink)" />
      <rect x="135.4" y="135.4" width="44.4" height="59.2" rx="14.8" fill="var(--accent)" />
      <rect x="194.6" y="61.4" width="44.4" height="111.0" rx="14.8" fill="var(--ink)" />
    </svg>
  );
}
