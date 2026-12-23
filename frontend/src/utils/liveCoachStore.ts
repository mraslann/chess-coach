/**
 * Lightweight external store for live board/study/drill coach context.
 * Prevents move-by-move board navigation from triggering full App.tsx re-renders:
 * boards publish updates here in O(1), and only FloatingCoachDrawer subscribes.
 */

import { useSyncExternalStore } from "react";
import type {
  LiveDrillCoachContext,
  LiveGameCoachContext,
} from "../components/coach/FloatingCoachDrawer";
import type { LiveStudyCoachContext } from "../components/study/InteractiveStudyBoard";

interface LiveCoachState {
  game: LiveGameCoachContext | null;
  tabStudy: LiveStudyCoachContext | null;
  modalStudy: LiveStudyCoachContext | null;
  lab: LiveStudyCoachContext | null;
  drill: LiveDrillCoachContext | null;
}

let state: LiveCoachState = {
  game: null,
  tabStudy: null,
  modalStudy: null,
  lab: null,
  drill: null,
};

const listeners = new Set<() => void>();

function emit(): void {
  for (const listener of listeners) {
    listener();
  }
}

export function setLiveGameCoach(next: LiveGameCoachContext | null): void {
  if (state.game === next) return;
  state = { ...state, game: next };
  emit();
}

export function setLiveTabStudyCoach(next: LiveStudyCoachContext | null): void {
  if (state.tabStudy === next) return;
  state = { ...state, tabStudy: next };
  emit();
}

export function setLiveModalStudyCoach(
  next: LiveStudyCoachContext | null
): void {
  if (state.modalStudy === next) return;
  state = { ...state, modalStudy: next };
  emit();
}

export function setLiveLabCoach(next: LiveStudyCoachContext | null): void {
  if (state.lab === next) return;
  state = { ...state, lab: next };
  emit();
}

export function setLiveDrillCoach(next: LiveDrillCoachContext | null): void {
  if (state.drill === next) return;
  state = { ...state, drill: next };
  emit();
}

export function resetAllLiveCoachContexts(): void {
  state = {
    game: null,
    tabStudy: null,
    modalStudy: null,
    lab: null,
    drill: null,
  };
  emit();
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function getSnapshot(): LiveCoachState {
  return state;
}

export function useLiveCoachSnapshot(): LiveCoachState {
  return useSyncExternalStore(subscribe, getSnapshot, getSnapshot);
}
