import { PageMetadata } from '@/components/layout/page-metadata';
import { Link } from '@tanstack/react-router';
import { Button } from '@/components/ui/button';
export default function NotFound() {
  return (
    <div className="flex min-h-[65dvh] items-center justify-center p-6">
      <PageMetadata
        title="Page not found"
        description="Find your way back to the OptiVoyage inventory planning console."
      />
      <div className="max-w-xl text-center">
        <p className="eyebrow mb-4">404 / Off the route</p>
        <h1 className="display text-5xl sm:text-6xl">Uncharted territory.</h1>
        <p className="my-6 leading-relaxed text-subtle">
          This page is outside the current itinerary. Your next inventory
          decision is back in the console.
        </p>
        <Button asChild variant="ink">
          <Link to="/app/command-center">Back to Command Center</Link>
        </Button>
      </div>
    </div>
  );
}
