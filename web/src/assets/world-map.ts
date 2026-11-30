import countries from 'world-atlas/countries-110m.json';
import { feature } from 'topojson-client';

// Load local country boundaries only when the destination map is requested.
const topology = countries as unknown as Parameters<typeof feature>[0];
const geometry = topology.objects.countries;
if (geometry?.type !== 'GeometryCollection')
  throw new Error('Country boundaries must be a geometry collection');
const collection = feature(topology, geometry);
const ANTARCTICA = '010';
export const worldCountries: string = JSON.stringify({
  ...collection,
  features: collection.features.filter((country) => country.id !== ANTARCTICA),
});
