import { useQuery } from '@tanstack/react-query';

export function useWorldMap(enabled: boolean) {
  return useQuery({
    queryKey: ['world-map'],
    enabled,
    staleTime: Infinity,
    queryFn: async () => {
      const [{ worldCountries }, { registerMap }] = await Promise.all([
        import('@/assets/world-map'),
        import('@/components/charts/map-runtime'),
      ]);
      registerMap('world-110m', worldCountries);
      return true;
    },
  });
}
