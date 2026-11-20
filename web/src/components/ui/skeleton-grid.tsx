import { Skeleton } from './skeleton';

export function SkeletonGrid({
  count,
  className,
  heightClass,
}: {
  count: number;
  className: string;
  heightClass: string;
}) {
  return (
    <div className={className}>
      {Array.from({ length: count }, (_, index) => (
        <Skeleton key={index} className={heightClass} />
      ))}
    </div>
  );
}
