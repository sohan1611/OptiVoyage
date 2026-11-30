import { useEffect, useState, type RefObject } from 'react';

const gap = 16;
const highlight = 'data-guided-demo-highlight';

type Position = { target: string; left: number; top: number };

/** Positions a step beside its visible target, below the workspace top bar. */
export function useGuideAnchor(
  selector: string | undefined,
  panel: RefObject<HTMLElement | null>,
) {
  const [position, setPosition] = useState<Position | null>(null);
  useEffect(() => {
    if (!selector) return;
    const target: string = selector;
    let current: HTMLElement | null = null;
    let frame = 0;
    const topbar = document.querySelector('.app-content > header');
    const observer = new ResizeObserver(schedule);
    if (panel.current) observer.observe(panel.current);
    if (topbar) observer.observe(topbar);

    function schedule() {
      if (frame) return;
      frame = window.requestAnimationFrame(measure);
    }

    function measure() {
      frame = 0;
      const next = document.querySelector<HTMLElement>(target);
      const minTop = Math.max(
        gap,
        (topbar?.getBoundingClientRect().bottom ?? 0) + gap,
      );
      if (next !== current) {
        if (current) {
          observer.unobserve(current);
          current.removeAttribute(highlight);
        }
        current = next;
        if (current) {
          observer.observe(current);
          const bounds = current.getBoundingClientRect();
          if (
            bounds.width > 0 &&
            (bounds.top < minTop || bounds.top >= window.innerHeight - gap)
          ) {
            current.scrollIntoView({ block: 'center', behavior: 'instant' });
          }
        }
      }
      const rect = current?.getBoundingClientRect();
      const popup = panel.current?.getBoundingClientRect();
      const width = document.documentElement.clientWidth;
      const height = window.innerHeight;
      if (
        !rect?.width ||
        !rect.height ||
        rect.bottom < minTop ||
        rect.top >= height ||
        !popup?.width ||
        !popup.height
      ) {
        current?.removeAttribute(highlight);
        setPosition(null);
        return;
      }
      current?.setAttribute(highlight, '');
      const maxTop = Math.max(minTop, height - popup.height - gap);
      const maxLeft = Math.max(gap, width - popup.width - gap);
      const maxLeftOfTarget = rect.left - popup.width - gap;
      const fitsRight = rect.right + popup.width + 2 * gap <= width;
      const fitsLeft = maxLeftOfTarget >= gap;
      const left = Math.round(
        Math.max(
          gap,
          Math.min(
            maxLeft,
            fitsRight
              ? rect.right + gap
              : fitsLeft
                ? maxLeftOfTarget
                : rect.right - popup.width,
          ),
        ),
      );
      const preferredTop =
        fitsRight || fitsLeft
          ? rect.top
          : rect.bottom + gap <= maxTop
            ? rect.bottom + gap
            : rect.top - popup.height - gap >= minTop
              ? rect.top - popup.height - gap
              : maxTop;
      const top = Math.round(Math.max(minTop, Math.min(maxTop, preferredTop)));
      setPosition((previous) =>
        previous?.target === target &&
        previous.left === left &&
        previous.top === top
          ? previous
          : { target, left, top },
      );
    }

    const mutations = new MutationObserver(schedule);
    mutations.observe(document.body, {
      childList: true,
      subtree: true,
      attributeFilter: ['aria-busy', 'hidden'],
    });
    window.addEventListener('resize', schedule);
    window.addEventListener('scroll', schedule, {
      passive: true,
      capture: true,
    });
    schedule();
    return () => {
      window.cancelAnimationFrame(frame);
      observer.disconnect();
      mutations.disconnect();
      current?.removeAttribute(highlight);
      window.removeEventListener('resize', schedule);
      window.removeEventListener('scroll', schedule, true);
    };
  }, [selector, panel]);

  return position?.target === selector ? position : null;
}
