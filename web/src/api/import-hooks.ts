import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from './client';
import type { ImportPlan } from './types';

export function useImportSchema() {
  return useQuery({
    queryKey: ['import-schema'],
    queryFn: ({ signal }) => api.importSchema(signal),
    staleTime: Infinity,
  });
}

export function useImportedDatasets() {
  return useQuery({
    queryKey: ['imported-datasets'],
    queryFn: ({ signal }) => api.importedDatasets(signal),
  });
}

export function usePreviewImport() {
  return useMutation({
    mutationFn: (files: readonly File[]) => api.previewImport(files),
  });
}

export function useValidateImport() {
  return useMutation({
    mutationFn: ({
      plan,
      files,
    }: {
      plan: ImportPlan;
      files: readonly File[];
    }) => api.validateImport(plan, files),
  });
}

export function usePublishImport() {
  const queries = useQueryClient();
  return useMutation({
    mutationFn: ({
      plan,
      name,
      files,
    }: {
      plan: ImportPlan;
      name: string;
      files: readonly File[];
    }) => api.publishImport(plan, name, files),
    onSuccess: () =>
      queries.invalidateQueries({ queryKey: ['imported-datasets'] }),
  });
}
