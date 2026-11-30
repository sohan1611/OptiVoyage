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
      className={cn('size-5 shrink-0 rounded-[5px]', className)}
    />
  );
}
