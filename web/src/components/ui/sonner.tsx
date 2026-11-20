import { Toaster as Sonner, type ToasterProps } from 'sonner';
import { useTheme } from '@/app/theme-context';
export function Toaster(props: ToasterProps) {
  const { resolvedTheme } = useTheme();
  return (
    <Sonner
      theme={resolvedTheme}
      className="toaster"
      toastOptions={{
        classNames: {
          toast: '!border-border !bg-card !text-card-foreground !shadow-float',
          description: '!text-subtle',
          actionButton: '!bg-primary !text-primary-foreground',
          cancelButton: '!bg-secondary !text-secondary-foreground',
        },
      }}
      {...props}
    />
  );
}
