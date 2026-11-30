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
          toast:
            '!rounded-md !border-line-2 !bg-card !font-sans !text-card-foreground !shadow-soft',
          title: '!font-semibold',
          description: '!text-subtle',
          actionButton: '!bg-primary !text-primary-foreground',
          cancelButton: '!bg-secondary !text-secondary-foreground',
        },
      }}
      {...props}
    />
  );
}
