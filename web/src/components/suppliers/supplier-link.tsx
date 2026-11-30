import { Link } from '@tanstack/react-router';

export function SupplierLink({
  id,
  name,
}: {
  id?: string | null;
  name?: string | null;
}) {
  if (!id) return name ?? 'Unknown';
  return (
    <Link
      to="/app/suppliers"
      search={{ supplier: id }}
      onClick={(event) => event.stopPropagation()}
      className="text-info underline underline-offset-4"
    >
      {name ?? id}
    </Link>
  );
}
