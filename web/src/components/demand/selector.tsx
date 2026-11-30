import { EmptyState } from '@/components/ui/empty-state';
import { useId, useState } from 'react';
import type { Destination, Product } from '@/api/types';
import { useDemandStore } from '@/api/demand-store';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { Input } from '@/components/ui/input';
import { QueryState } from './query-state';

export function DemandSelector({
  destinations,
  products,
  productId,
  error,
  retry,
  onProduct,
  layout = 'stack',
}: {
  destinations: Destination[];
  products: Product[] | undefined;
  productId: string | undefined;
  error: Error | null;
  retry: () => void;
  onProduct?: () => void;
  layout?: 'row' | 'stack';
}) {
  const [search, setSearch] = useState('');
  const inputId = useId();
  const destinationId = useDemandStore((s) => s.destinationId);
  const selectDestination = useDemandStore((s) => s.selectDestination);
  const selectProduct = useDemandStore((s) => s.selectProduct);
  const filtered = destinations.filter((d) =>
    d.name.toLowerCase().includes(search.toLowerCase()),
  );
  return (
    <div
      className={
        layout === 'row' ? 'grid min-w-0 gap-4 lg:grid-cols-2' : 'space-y-5'
      }
    >
      <div className="min-w-0 space-y-2">
        <label htmlFor={inputId} className="mb-2 block text-sm font-medium">
          Search destinations
        </label>
        <Input
          id={inputId}
          value={search}
          onChange={(event) => setSearch(event.target.value)}
          placeholder="Goa, Dubai…"
        />
        <div
          role="group"
          aria-label="Destinations"
          className={
            layout === 'row'
              ? 'flex max-h-28 flex-wrap items-start gap-1 overflow-y-auto rounded-md border p-1'
              : 'grid max-h-72 gap-1 overflow-y-auto'
          }
        >
          {filtered.map((destination) => (
            <Button
              key={destination.destination_id}
              variant={
                destinationId === destination.destination_id
                  ? 'secondary'
                  : 'ghost'
              }
              className="justify-start"
              aria-pressed={destinationId === destination.destination_id}
              onClick={() => selectDestination(destination.destination_id)}
            >
              {destination.name}
            </Button>
          ))}
          {!filtered.length && (
            <EmptyState
              title="No data available"
              description="No matching destinations."
            />
          )}
        </div>
      </div>
      <div className="min-w-0">
        <h3 className="mb-2 text-sm font-semibold">Products</h3>
        {error || !products ? (
          <QueryState error={error} retry={retry} label="products" />
        ) : products.length ? (
          <div
            role="group"
            aria-label="Products"
            className="max-h-44 divide-y overflow-y-auto rounded-md border"
          >
            {products.map((product) => (
              <button
                key={product.product_id}
                aria-label={`${product.kind === 'hotel_room' ? 'Hotel' : 'Flight'} ${product.name}`}
                type="button"
                aria-pressed={productId === product.product_id}
                className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none focus-visible:ring-inset aria-pressed:bg-parchment aria-pressed:font-semibold"
                onClick={() => {
                  selectProduct(product.product_id);
                  onProduct?.();
                }}
              >
                <Badge variant="outline" className="shrink-0">
                  {product.kind === 'hotel_room' ? 'Hotel' : 'Flight'}
                </Badge>
                <span className="block">{product.name}</span>
              </button>
            ))}
          </div>
        ) : (
          <EmptyState
            title="No data available"
            description="No products in this destination."
          />
        )}
      </div>
    </div>
  );
}
