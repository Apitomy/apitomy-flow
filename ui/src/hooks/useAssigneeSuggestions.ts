import { useEffect, useState } from 'react';
import type { AssigneeSuggestion, AssigneeSuggestionProvider } from '../types/spi.ts';
import { loadAssigneeSuggestions } from '../utils/assignees.ts';

/**
 * Loads assignee suggestions once per provider for the whole editor. The previous list stays visible until a
 * new provider's result arrives; results from replaced providers are ignored.
 *
 * @param provider `spi.assigneeSuggestions`
 * @returns the current suggestions (empty while loading, when the load failed, or without a provider)
 */
export function useAssigneeSuggestions(provider: AssigneeSuggestionProvider | undefined): AssigneeSuggestion[] {
  const [suggestions, setSuggestions] = useState<AssigneeSuggestion[]>([]);
  useEffect(() => {
    let active = true;
    void loadAssigneeSuggestions(provider).then(loaded => { if (active) setSuggestions(loaded); });
    return () => { active = false; };
  }, [provider]);
  return suggestions;
}
