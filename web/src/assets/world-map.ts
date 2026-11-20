import countries from 'world-atlas/countries-110m.json';
import { feature } from 'topojson-client';

// Keep the country boundaries in the application bundle for offline use.
const topology = countries as unknown as Parameters<typeof feature>[0];
const geometry = topology.objects.countries;
if (geometry?.type !== 'GeometryCollection')
  throw new Error('Country boundaries must be a geometry collection');
export const worldCountries: string = JSON.stringify(
  feature(topology, geometry),
);
