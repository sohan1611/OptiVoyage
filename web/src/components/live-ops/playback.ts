import { useEffect, useState } from 'react';

/** Advances once per 1.5 seconds, waiting for requests and pausing for reduced motion. */
export function usePlayback(
  advance: () => void,
  busy: boolean,
  finished: boolean,
) {
  const [playing, setPlaying] = useState(false);
  const [reduced, setReduced] = useState(
    () => window.matchMedia('(prefers-reduced-motion: reduce)').matches,
  );
  useEffect(() => {
    const media = window.matchMedia('(prefers-reduced-motion: reduce)');
    const update = (event: MediaQueryListEvent) => {
      setReduced(event.matches);
      if (event.matches) setPlaying(false);
    };
    media.addEventListener('change', update);
    return () => media.removeEventListener('change', update);
  }, []);
  const active = playing && !reduced && !finished;
  useEffect(() => {
    if (!active || busy) return;
    const timer = setTimeout(advance, 1500);
    return () => clearTimeout(timer);
  }, [active, busy, advance]);
  return {
    playing: active,
    reduced,
    toggle: () => setPlaying((value) => !value),
    pause: () => setPlaying(false),
  };
}
