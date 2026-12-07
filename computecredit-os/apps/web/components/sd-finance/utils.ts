import { useCallback, useEffect, useId as useReactId, useLayoutEffect, version } from 'react';
import type { KeyboardEvent, MutableRefObject, ReactElement, Ref, RefCallback } from 'react';

/** Runs useLayoutEffect in the browser and falls back to useEffect during SSR to avoid server warnings. */
export const useIsomorphicLayoutEffect = typeof window !== 'undefined' ? useLayoutEffect : useEffect;

/** Join class names, skipping empty values. */
export function cx(...parts: Array<string | false | null | undefined | 0>): string {
  return parts.filter(Boolean).join(' ');
}

/** A stable id, or the one the caller gave. */
export function useId(given?: string, prefix = 'sd'): string {
  const auto = useReactId().replace(/:/g, '');
  return given ?? `${prefix}-${auto}`;
}

/** Point every given ref (a function or an object) at the same element. */
export function setRefs<T>(el: T | null, refs: ReadonlyArray<Ref<T> | undefined>): void {
  for (const r of refs) {
    if (typeof r === 'function') r(el);
    else if (r) (r as MutableRefObject<T | null>).current = el;
  }
}

/** One callback ref that sets a part's own ref and the ref its caller passed. Stable while the refs are the same. */
export function useMergedRef<T>(...refs: Array<Ref<T> | undefined>): RefCallback<T> {
  return useCallback((el: T | null) => setRefs(el, refs), refs);
}

/** The ref an element was given: on React 19 it is a prop, on React 18 it sits on the element. */
export function elementRef<T>(el: ReactElement): Ref<T> | undefined {
  if (Number(version.split('.')[0]) >= 19) return (el.props as { ref?: Ref<T> }).ref;
  return (el as unknown as { ref?: Ref<T> }).ref;
}

/** Labels that do not say what happens. Dialog buttons are named by result instead. */
const GENERIC = new Set(['ok', 'okay', 'cancel', 'yes', 'no', 'confirm', 'submit', 'close']);
export function isGenericLabel(label: string): boolean {
  return GENERIC.has(label.trim().toLowerCase());
}

/** Round to at most 3 decimals and print as a percentage string for SVG attributes. */
export function pct(share: number): string {
  return `${Math.round(share * 100000) / 1000}%`;
}

export type KitShortcut = 'next' | 'previous' | 'save' | 'edit' | 'find';
const KIT_CODES: Record<string, KitShortcut> = { KeyN: 'next', KeyP: 'previous', KeyS: 'save', KeyE: 'edit', KeyF: 'find' };

/**
 * The shared kit shortcut a key press means (Alt + N next, Alt + P previous, Alt + S save, Alt + E edit, Alt + F find),
 * or null. Call it from the focused panel's own onKeyDown, never from a window listener: the set is active only inside
 * the panel that has focus. Reads the physical key, so Alt + N works where Alt changes the character (macOS).
 */
export function kitShortcut(e: KeyboardEvent | { altKey: boolean; ctrlKey: boolean; metaKey: boolean; shiftKey?: boolean; code?: string; key: string }): KitShortcut | null {
  if (!e.altKey || e.ctrlKey || e.metaKey) return null;
  const byCode = e.code ? KIT_CODES[e.code] : undefined;
  if (byCode) return byCode;
  return KIT_CODES[`Key${e.key.toUpperCase()}`] ?? null;
}
