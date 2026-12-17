import { create } from 'zustand';
import { persist } from 'zustand/middleware';

/** Accessibility mode (B4.4): larger text and high contrast, kept across visits. */
interface A11yState {
  largeText: boolean;
  highContrast: boolean;
  toggleLargeText: () => void;
  toggleHighContrast: () => void;
}

export const applyA11y = (state: Pick<A11yState, 'largeText' | 'highContrast'>) => {
  const root = document.documentElement;
  root.classList.toggle('a11y-large', state.largeText);
  root.classList.toggle('a11y-contrast', state.highContrast);
};

export const useA11yStore = create<A11yState>()(
  persist(
    (set, get) => ({
      largeText: false,
      highContrast: false,
      toggleLargeText: () => {
        set({ largeText: !get().largeText });
        applyA11y(get());
      },
      toggleHighContrast: () => {
        set({ highContrast: !get().highContrast });
        applyA11y(get());
      },
    }),
    { name: 'ortho-his-a11y', onRehydrateStorage: () => (state) => state && applyA11y(state) },
  ),
);
