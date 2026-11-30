import type { Theme } from '@/app/theme-context';
import { cn } from '@/lib/utils';

const sources: Record<Theme, string> = {
  light: '/brand/theme-light.png',
  dark: '/brand/theme-dark.png',
  system: '/brand/theme-system.png',
};

/** Decorative theme artwork; the surrounding control carries the accessible name. */
export function ThemeIcon({
  theme,
  className,
}: {
  theme: Theme;
  className?: string;
}) {
  return (
    <img
      src={sources[theme]}
      alt=""
      aria-hidden="true"
      width={20}
      height={20}
      decoding="async"
      // A hairline shadow keeps the pale moon's edge visible on light surfaces.
      className={cn(
        'size-5 shrink-0 object-contain drop-shadow-[0_0_0.5px_rgb(0_0_0/0.45)]',
        className,
      )}
    />
  );
}
