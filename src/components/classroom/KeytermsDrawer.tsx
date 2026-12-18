import React, { useState } from 'react';
import { Plus, X } from 'lucide-react';
import { STEM_TOPIC_PRESETS } from '../../lib/subjects';
import { useAppStore } from '../../stores/appStore';

interface KeytermsDrawerProps {
  onApplyKeyterms: (terms: string[]) => Promise<void>;
  dark?: boolean;
}

export const KeytermsDrawer: React.FC<KeytermsDrawerProps> = ({
  onApplyKeyterms,
  dark = false,
}) => {
  const selectedTopicId = useAppStore((s) => s.selectedTopicId);
  const keyterms = useAppStore((s) => s.keyterms);
  const selectTopic = useAppStore((s) => s.selectTopic);
  const setKeyterms = useAppStore((s) => s.setKeyterms);

  const [newTerm, setNewTerm] = useState('');
  const [syncMessage, setSyncMessage] = useState<string | null>(null);

  const applyAndNotify = async (terms: string[]) => {
    setKeyterms(terms);
    try {
      await onApplyKeyterms(terms);
      setSyncMessage(`Synced ${terms.length}/50 keyterms to Saaras v4`);
    } catch {
      setSyncMessage(`Saved ${terms.length}/50 locally (will apply on room connect)`);
    }
  };

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleaned = newTerm.trim();
    if (!cleaned || keyterms.length >= 50) return;
    setNewTerm('');
    await applyAndNotify([...keyterms, cleaned]);
  };

  return (
    <div
      className={`rounded-2xl border p-4 space-y-4 ${
        dark ? 'border-[#695D52] bg-[#261B15] text-[#FFFCF5]' : 'border-[#DED7C9] bg-[#FFFCF5] text-[#302218]'
      }`}
    >
      <div>
        <label htmlFor="topic-preset" className="block text-xs font-bold uppercase tracking-wider text-[#B43E16]">
          STEM Topic Preset
        </label>
        <select
          id="topic-preset"
          value={selectedTopicId}
          onChange={async (e) => {
            selectTopic(e.target.value);
            const updated = useAppStore.getState().keyterms;
            await applyAndNotify(updated);
          }}
          className={`mt-1.5 min-h-11 w-full rounded-xl border px-3 text-sm ${
            dark
              ? 'border-[#695D52] bg-[#1E1510] text-[#FFFCF5]'
              : 'border-[#DED7C9] bg-[#F5F2E9] text-[#302218]'
          }`}
        >
          {STEM_TOPIC_PRESETS.map((preset) => (
            <option key={preset.id} value={preset.id}>
              {preset.title}
            </option>
          ))}
        </select>
      </div>

      <div>
        <div className="flex items-center justify-between text-xs">
          <span className="font-bold uppercase tracking-wider">Dynamic Keyterms ({keyterms.length}/50)</span>
          {syncMessage && <span className="text-[#19794B] font-semibold">{syncMessage}</span>}
        </div>

        <form onSubmit={handleAdd} className="mt-2 flex gap-2">
          <input
            type="text"
            value={newTerm}
            maxLength={64}
            onChange={(e) => setNewTerm(e.target.value)}
            placeholder="Add STEM term (e.g. Hamiltonian)"
            aria-label="Add custom STEM keyterm"
            className={`min-h-11 flex-1 rounded-xl border px-3 text-sm ${
              dark
                ? 'border-[#695D52] bg-[#1E1510] text-[#FFFCF5]'
                : 'border-[#DED7C9] bg-[#F5F2E9] text-[#302218]'
            }`}
          />
          <button
            type="submit"
            disabled={!newTerm.trim() || keyterms.length >= 50}
            className="min-h-11 inline-flex items-center gap-1 rounded-xl bg-[#B43E16] px-3.5 text-sm font-semibold text-[#FFFCF5] disabled:opacity-50 cursor-pointer"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            <span>Add</span>
          </button>
        </form>

        <div className="mt-3 flex flex-wrap gap-1.5">
          {keyterms.map((term) => (
            <span
              key={term}
              className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-xs font-medium ${
                dark
                  ? 'border-[#695D52] bg-[#1E1510] text-[#FFFCF5]'
                  : 'border-[#DED7C9] bg-[#F5F2E9] text-[#302218]'
              }`}
            >
              <span>{term}</span>
              <button
                type="button"
                aria-label={`Remove keyterm ${term}`}
                onClick={() => applyAndNotify(keyterms.filter((t) => t !== term))}
                className="rounded-full p-0.5 hover:bg-[#B43E16]/20 cursor-pointer"
              >
                <X className="h-3 w-3" aria-hidden="true" />
              </button>
            </span>
          ))}
        </div>
      </div>
    </div>
  );
};
